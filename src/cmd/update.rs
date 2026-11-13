//! `othala update`: the maintenance loop as one command.
//!
//! Composition only: every step is a command that exists on its own, so an
//! update that stops halfway is finished by running the rest by hand. The
//! order matters in four places:
//!
//! * the binary updates first, then hands over to the new one, so every
//!   later step runs the code the release shipped;
//! * the pull comes next, because everything after it acts on what it
//!   brought. The first update after the checkout split also moves the
//!   machine from the old single checkout to the two new ones there;
//! * a release recipe is reinstalled by the sync that follows the upgrade,
//!   which installs the latest version it finds and prunes the old one; the
//!   step after it brings `npm` and `git` recipes up to date, which sync
//!   leaves alone once they are installed;
//! * the upgrade comes before sync, so a newly declared package installs
//!   against current databases rather than a stale `-Sy`;
//! * link comes before the theme, because a theme's fragments are only read
//!   through configs that are already linked;
//! * hardware comes after sync, for the same reason sync comes after the
//!   upgrade: a vendor's packages install against current databases. It also
//!   picks up a GPU that was swapped since the last run.
//!
//! There is no `othala snapshot` around any of it: snap-pac wraps the pacman
//! transaction in a pre/post pair, and every other step writes into `$HOME`,
//! which is on `@home` and deliberately not snapshotted.

use std::collections::BTreeSet;
use std::process::ExitCode;

use anyhow::Result;

use super::selfupdate::Outcome;
use super::steps::{Steps, open_log};
use crate::cli::ThemeCmd;
use crate::context::Ctx;
use crate::error::WithHint;
use crate::link::{self, Change, StowDir, normalize, resolve};
use crate::module::{Module, Recipe};
use crate::names::{ModuleName, PackageName};
use crate::platform::{self, Distro};
use crate::recipe::npm_prefix;
use crate::release::home_loc;
use crate::repo::{self, Checkout};
use crate::selfupdate::{self as su, GitLab};
use crate::sys::{Cmd, Loc, Root};
use crate::theme::local_toml::{self, LocalToml};
use crate::txn::Op;
use crate::txn::ops::fs::WriteFile;
use crate::txn::ops::git::Clone;
use crate::txn::ops::pkg::{SystemUpgrade, Tool};
use crate::txn::ops::recipe::{NpmUpdate, PullIn};
use crate::{compat, module, paths, pkg, shell};

const STEPS: usize = 10;

/// Set on the binary `update` hands over to, so it does not update itself
/// again.
const RESUMED: &str = "OTHALA_UPDATE_RESUMED";

pub fn update(ctx: &Ctx) -> Result<ExitCode> {
    let _span = tracing::info_span!("update").entered();
    let _lock = ctx.mutating()?;
    let log = open_log(ctx, "update")?;
    let mut steps = Steps::new(STEPS, log);
    let resumed = paths::flag(RESUMED);

    steps.next("othala");
    if resumed {
        tracing::info!("othala {} took over the update", su::current());
    } else if self_update(ctx) == Some(Outcome::Updated) {
        // Hand over to the new binary. The lock goes with this process;
        // exec keeps the descriptor, so it is held throughout.
        let exe = su::installed(&ctx.sys)?;
        let cmd = Cmd::new(exe.to_string_lossy()).args(std::env::args_os().skip(1)).env(RESUMED, "1");
        tracing::info!("handing over to the new othala");
        return Err(ctx.sys.run.exec(&cmd).context("running the new othala")).hint("run othala update again");
    }

    steps.next("repo");
    steps.must("run othala update again", migrate(ctx))?;
    if let Err(e) = super::repo::pull(ctx) {
        tracing::warn!("could not update the checkout ({e:#}); updating from it as it is");
    }
    steps.must("run othala self update, or othala repo pull", crate::compat::require(&ctx.sys))?;
    steps.must("run othala update again", migrate_modules(ctx))?;
    steps.must("run othala update again", migrate_renamed(ctx))?;

    steps.next("system upgrade");
    steps.must("run othala update again", upgrade(ctx))?;

    steps.next("declared packages");
    steps.must("run othala sync pkg, then othala update", super::sync::packages(ctx, Vec::new(), &[]))?;

    steps.next("recipe updates");
    steps.must("run othala update again", update_recipes(ctx))?;

    steps.next("hardware");
    check(&steps, "run othala hardware, then othala update", super::hardware::hardware(ctx))?;

    steps.next("links");
    check(&steps, "run othala link, then othala update", super::link::link(ctx, Vec::new()))?;

    steps.next("theme");
    // A machine without the theme module has no preset to reapply; its
    // modules run on their fallback colours.
    if theme_enabled(ctx)? {
        check(&steps, "run othala theme reapply", super::theme::run(ctx, Some(ThemeCmd::Reapply)))?;
    } else {
        tracing::info!("the theme module is not enabled; nothing to reapply");
    }

    steps.next("system files");
    check(&steps, "run othala system", super::system::system(ctx))?;

    // Last, and its status is the command's: an update that leaves the
    // machine in a state doctor calls a problem has not succeeded, whatever
    // the steps above reported.
    steps.next("doctor");
    super::doctor::doctor(ctx, false)
}

fn theme_enabled(ctx: &Ctx) -> Result<bool> {
    let all = module::all(&ctx.sys)?;
    Ok(module::enabled(&ctx.sys, &all)?.iter().any(|n| n.as_str() == "theme"))
}

/// The data used to live in one checkout, `<data>/repo`; it is now the config
/// and shell checkouts. Clone those, then move every link that pointed into
/// the old one to the new ones in one transaction. Runs while `<data>/repo`
/// exists, so an update that failed halfway is finished by the next one; the
/// links it finds already in place make the second run a no-op.
///
/// The old checkout is left for the user to delete: it may hold commits that
/// were never pushed, and removing a git checkout is not something a
/// transaction can take back.
fn migrate(ctx: &Ctx) -> Result<()> {
    let sys = &ctx.sys;
    let old = Loc::new(Root::Data, "repo")?;
    let old_abs = sys.fs.abs(&old);
    if !sys.fs.exists(&old)? || old_abs == sys.paths.root || old_abs == sys.paths.shell_root {
        return Ok(());
    }
    tracing::info!("moving from {} to the config and shell checkouts", sys.show(&old));
    let missing: Vec<Checkout> =
        Checkout::all(&sys.paths).into_iter().filter(|c| !repo::is_checkout(sys, *c)).collect();
    if !missing.is_empty() {
        let mut txn = ctx.txn("repo");
        for c in &missing {
            let (var, default) = c.url();
            txn.push(Clone { checkout: *c, url: paths::var(var).unwrap_or_else(|| default.to_owned()) });
        }
        txn.run()?;
        if ctx.dry_run {
            tracing::info!("would then move the links from {} to them", sys.show(&old));
            return Ok(());
        }
    }
    compat::require(sys)?;

    let mut ops: Vec<Op> = Vec::new();
    let mut unlink = |dir: StowDir| -> Result<()> {
        if sys.fs.exists(&dir.loc)? {
            ops.extend(link::plan::unlink(sys, &dir, &dir.packages(sys)?)?.ops());
        }
        Ok(())
    };
    unlink(StowDir::at(old.join("stow")?))?;
    let active = shell::active(sys)?;
    if let Some(name) = &active {
        unlink(StowDir::at(old.join(&format!("shells/{name}/stow"))?))?;
    }

    let stamp = super::link::stamp();
    let main = StowDir::modules(sys, &module::enabled(sys, &module::all(sys)?)?)?;
    ops.extend(link::plan::link(sys, &main, &main.packages(sys)?, &stamp)?.ops());
    if let Some(name) = &active {
        if let Some(profile) = shell::try_read(sys, name)? {
            for (dir, pkgs) in shell::links(sys, name, &profile)? {
                dir.require(sys, &pkgs)?;
                ops.extend(link::plan::link(sys, &dir, &pkgs, &stamp)?.ops());
            }
            ops.push(shell::fragment(name, &profile, &shell::Vars::from_sys(sys)?)?.into());
        } else {
            tracing::warn!("the active shell backend {name} is not in the shell checkout; its links are not moved");
        }
    }
    let mut txn = ctx.txn("link");
    txn.extend(ops);
    txn.run()?;
    tracing::info!("the old checkout is still at {}; delete it once othala doctor passes", sys.show(&old));
    Ok(())
}

/// `local.toml` with `[modules] enabled` set to `names`, as a transaction op.
/// Everything else in the file stays as it was.
pub(super) fn write_enabled(sys: &crate::sys::Sys, names: &[ModuleName]) -> Result<Op> {
    let text = module::set_enabled(&LocalToml::read(sys)?, names)?;
    Ok(WriteFile::new(local_toml::loc()?, text, 0o644).into())
}

/// The stow package a module was before modules: `hyprland` was `hypr`.
fn old_package(name: &ModuleName) -> &str {
    if name.as_str() == "hyprland" { "hypr" } else { name.as_str() }
}

/// Whether a link under `$HOME` for a file of the module's `home/` points
/// into it, or into the module's old stow package `old/<pkg>` (dangling once
/// the pull removed that directory).
fn linked(sys: &crate::sys::Sys, m: &Module, old: &std::path::Path) -> Result<bool> {
    let dir = StowDir::modules(sys, std::slice::from_ref(&m.name))?;
    let pkg = PackageName::try_from(m.name.as_str())?;
    if !dir.has(sys, &pkg)? {
        return Ok(false);
    }
    let home = normalize(&sys.fs.abs(&m.home()?));
    let stow = old.join(old_package(&m.name));
    for rel in dir.tree(sys, &pkg)?.files {
        let link = Loc::new(Root::Home, &rel)?;
        if let Some(contents) = sys.fs.read_link(&link)? {
            let to = resolve(&normalize(&sys.fs.abs(&link)), &contents);
            if to.starts_with(&home) || to.starts_with(&stow) {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

/// The first update on modules: a machine with no `[modules]` table gets
/// `enabled` written as the modules it has links for, the modules with no
/// `home/` that run here, and what they require, so nothing it uses is
/// dropped. The pull has just replaced `stow/<pkg>/`
/// with `modules/*/*/home/`, so the old links are dangling: link relinks the
/// ones that have a counterpart, and the strays are removed. One transaction;
/// the table it writes makes the next run a no-op. A machine with no links
/// into the checkout keeps the default (every module that runs here).
fn migrate_modules(ctx: &Ctx) -> Result<()> {
    let sys = &ctx.sys;
    if LocalToml::read(sys)?.doc.contains_key("modules") {
        return Ok(());
    }
    let all = module::all(sys)?;
    let old = normalize(&sys.paths.root.join("stow"));
    let mut used = Vec::new();
    for m in &all {
        if linked(sys, m, &old)? {
            used.push(m.name.clone());
        }
    }
    if used.is_empty() {
        return Ok(());
    }
    // A module with no home/ leaves no link to find, and was in use before
    // modules all the same (its packages, its emitters): keep it.
    for m in &all {
        if m.runs_here(sys) && sys.fs.lstat(&m.home()?)?.is_none() {
            used.push(m.name.clone());
        }
    }
    let mut names = module::closure(&all, &used)?;
    names.sort();
    tracing::info!(
        "enabling the modules this machine is linked to: {}",
        names.iter().map(ModuleName::as_str).collect::<Vec<_>>().join(" ")
    );

    let dir = StowDir::modules(sys, &names)?;
    let pkgs = dir.packages(sys)?;
    let plan = link::plan::link(sys, &dir, &pkgs, &super::link::stamp())?;
    let mut ops = vec![write_enabled(sys, &names)?];
    ops.extend(plan.ops());

    // Links into the old stow/ whose file has no module counterpart.
    let planned: Vec<&Loc> = plan.changes.iter().map(Change::link).collect();
    for pkg in &pkgs {
        for d in dir.tree(sys, pkg)?.dirs {
            let here = Loc::new(Root::Home, &d)?;
            for name in sys.fs.list(&here)? {
                let link = here.join(&name)?;
                let Some(contents) = sys.fs.read_link(&link)? else { continue };
                let to = resolve(&normalize(&sys.fs.abs(&link)), &contents);
                let gone = sys.fs.locate(&to).is_some_and(|l| sys.fs.lstat(&l).ok().flatten().is_none());
                if to.starts_with(&old) && gone && !planned.contains(&&link) {
                    ops.push(Change::Stale { link, was: contents, prune: None }.op());
                }
            }
        }
    }
    let mut txn = ctx.txn("link");
    txn.extend(ops);
    txn.run()?;
    Ok(())
}

/// A `[modules] enabled` that names a module the pull renamed gets the
/// successors written in its place. The links step that follows relinks: the
/// old module's links dangle and are removed, the new modules' are made.
fn migrate_renamed(ctx: &Ctx) -> Result<()> {
    let sys = &ctx.sys;
    let Some(listed) = module::listed(&LocalToml::read(sys)?)? else { return Ok(()) };
    let mapped = module::renamed(&module::all(sys)?, &listed);
    if mapped == listed {
        return Ok(());
    }
    for (old, new) in module::RENAMED {
        if listed.iter().any(|n| n.as_str() == *old) {
            tracing::info!("renamed {old} to {}", new.join(", "));
        }
    }
    let mut txn = ctx.txn("modules");
    txn.push(write_enabled(sys, &mapped)?);
    txn.run()?;
    Ok(())
}

/// A step that reports failure through its exit status as well as errors.
fn check(steps: &Steps, resume: &str, r: Result<ExitCode>) -> Result<()> {
    let code = steps.must(resume, r)?;
    if code == ExitCode::SUCCESS {
        Ok(())
    } else {
        steps.must(resume, Err(anyhow::anyhow!("the step did not succeed")))
    }
}

/// Update the binary if it is ours to update. Any failure is a warning:
/// the rest of the update is still worth doing with the binary as it is.
fn self_update(ctx: &Ctx) -> Option<Outcome> {
    let r = (|| {
        let exe = crate::sys::proc::current_exe()?;
        su::check_owner(&ctx.sys, &exe)?;
        let rel = GitLab::from_env()?;
        super::selfupdate::update(ctx, &rel, &exe, None)
    })();
    match r {
        Ok(o) => Some(o),
        Err(e) => {
            tracing::warn!("not updating othala itself: {}", crate::error::render(&e));
            None
        }
    }
}

/// `npm update` and a fast-forward `git pull` for the enabled modules' `npm`
/// and `git` recipes that apply here.
fn update_recipes(ctx: &Ctx) -> Result<()> {
    let sys = &ctx.sys;
    let Some(distro) = platform::distro(sys) else { return Ok(()) };
    let all = module::all(sys)?;
    let mut ops: Vec<Op> = Vec::new();
    // Modules that link into the same clone each name it; it is pulled once.
    let mut pulled = BTreeSet::new();
    for n in module::enabled(sys, &all)? {
        for r in module::find(&all, &n)?.manifest.install.iter().filter(|r| r.applies(distro)) {
            match r {
                Recipe::Npm { packages, prefix, .. } => {
                    ops.push(NpmUpdate { packages: packages.clone(), prefix: npm_prefix(prefix.as_deref())? }.into());
                }
                Recipe::Git { dest, .. } => {
                    let dest = home_loc("dest", dest)?;
                    if pulled.insert(dest.clone()) {
                        ops.push(PullIn { dest }.into());
                    }
                }
                _ => {}
            }
        }
    }
    let mut txn = ctx.txn("recipe");
    txn.extend(ops);
    txn.run()?;
    Ok(())
}

/// `-Syu` through the AUR helper or pacman on Arch, `dnf upgrade` on Fedora.
fn upgrade(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("pkg").entered();
    let sys = &ctx.sys;
    let tool = if platform::distro(sys) == Some(Distro::Fedora) {
        Tool::Dnf
    } else if !sys.run.has("pacman") {
        tracing::warn!("pacman is missing; skipping the system upgrade (config repo SPECS.md §9)");
        return Ok(());
    } else if let Some(name) = pkg::helper(sys) {
        Tool::Helper { name }
    } else {
        tracing::warn!("no AUR helper found; AUR packages will not be upgraded");
        Tool::Pacman
    };
    let mut txn = ctx.txn("pkg");
    txn.push(SystemUpgrade { tool, noconfirm: pkg::noconfirm(ctx.prompt.assume_yes()) });
    txn.run()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Sandbox;

    fn cloned(s: &Sandbox) {
        s.put(&s.repo().join(".git/HEAD"), "ref: refs/heads/master\n");
        s.put(&s.shell().join(".git/HEAD"), "ref: refs/heads/master\n");
    }

    #[test]
    fn links_move_from_the_old_checkout_to_the_new_ones() {
        let s = Sandbox::new();
        cloned(&s);
        let old = s.sys.paths.data.join("repo");
        s.put(&old.join("stow/zsh/.zshenv"), "old\n");
        s.put(&old.join("shells/astral/stow/astral/.config/qs/shell.qml"), "old\n");
        s.put(&s.repo().join("modules/tools/zsh/home/.zshenv"), "new\n");
        s.put(&s.repo().join("modules/tools/zsh/module.json"), r#"{"label":"zsh","description":"d"}"#);
        s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"zsh\"]\n");
        s.put(&s.shell().join("shells/astral/stow/astral/.config/qs/shell.qml"), "new\n");
        s.put(&s.shell().join("shells/astral/profile.json"), r#"{"name": "astral", "stow": ["astral"]}"#);
        s.put(&s.sys.paths.state.join("shell"), "astral\n");
        let home = s.home();
        s.put(&home.join(".config/qs/.keep"), "");
        s.symlink(".local/share/othala/repo/stow/zsh/.zshenv", &home.join(".zshenv"));
        s.symlink(
            "../../.local/share/othala/repo/shells/astral/stow/astral/.config/qs/shell.qml",
            &home.join(".config/qs/shell.qml"),
        );

        migrate(&s.ctx("othala update")).unwrap();
        assert_eq!(s.read(&home.join(".zshenv")).unwrap(), "new\n");
        assert_eq!(s.read(&home.join(".config/qs/shell.qml")).unwrap(), "new\n");
        assert!(old.join("stow/zsh/.zshenv").exists(), "the old checkout is left alone");
        let backup = Loc::new(Root::State, "backup").unwrap();
        let kept =
            s.sys.fs.walk(&backup).map_or(0, |w| w.iter().filter(|(_, m)| m.kind != crate::sys::Kind::Dir).count());
        assert_eq!(
            kept,
            0,
            "moved links are not backed up: {:?}",
            s.sys.fs.walk(&backup).map(|w| w.iter().map(|(l, _)| l.rel_str().to_owned()).collect::<Vec<_>>())
        );
        assert!(s.commands().iter().all(|c| !c.contains("clone")));

        // A second run finds everything in place.
        migrate(&s.ctx("othala update")).unwrap();
    }

    #[test]
    fn missing_checkouts_are_cloned_from_their_own_urls() {
        let s = Sandbox::new();
        s.put(&s.sys.paths.data.join("repo/stow/zsh/.zshenv"), "old\n");
        s.remove(s.repo());
        s.remove(s.shell());
        let _ = migrate(&s.ctx("othala update"));
        let cmds = s.commands().join("\n");
        assert!(cmds.contains("clone --quiet -- https://gitlab.com/futharkd/othala/config.git"), "{cmds}");
        assert!(cmds.contains("clone --quiet -- https://gitlab.com/futharkd/othala/shell.git"), "{cmds}");
    }

    fn old_layout(s: &Sandbox) {
        let m = |layer: &str, name: &str, req: &str, file: &str| {
            let d = s.repo().join(format!("modules/{layer}/{name}"));
            s.put(&d.join("module.json"), &format!(r#"{{"label":"{name}","description":"d","requires":[{req}]}}"#));
            if !file.is_empty() {
                s.put(&d.join("home").join(file), &format!("{name}\n"));
            }
        };
        m("tools", "zsh", "", ".zshenv");
        m("tools", "nvim", "", ".config/nvim/init.lua");
        m("tools", "theme", "", ".config/theme/x");
        m("desktop", "hyprland", r#""theme""#, ".config/hypr/hyprland.conf");
        let home = s.home();
        s.put(&home.join(".config/hypr/.keep"), "");
        // The pull removed stow/, so these dangle.
        s.symlink("../repo/stow/zsh/.zshenv", &home.join(".zshenv"));
        s.symlink("../../../repo/stow/hypr/.config/hypr/hyprland.conf", &home.join(".config/hypr/hyprland.conf"));
        s.symlink("../../../repo/stow/hypr/.config/hypr/gone.conf", &home.join(".config/hypr/gone.conf"));
    }

    #[test]
    fn the_theme_step_needs_the_theme_module() {
        let s = Sandbox::new();
        old_layout(&s);
        let local = s.sys.paths.config.join("local.toml");
        let ctx = s.ctx("othala update");
        s.put(&local, "[modules]\nenabled = [\"zsh\"]\n");
        assert!(!theme_enabled(&ctx).unwrap());
        s.put(&local, "[modules]\nenabled = [\"nvim\", \"theme\"]\n");
        assert!(theme_enabled(&ctx).unwrap());
    }

    #[test]
    fn a_machine_linked_from_stow_enables_what_it_has_linked() {
        let s = Sandbox::new();
        old_layout(&s);
        let local = s.sys.paths.config.join("local.toml");
        s.put(&local, "# mine\n[update]\nrequire_signed = false\n");
        let home = s.home();

        migrate_modules(&s.ctx("othala update")).unwrap();
        let text = s.read(&local).unwrap();
        assert!(text.starts_with("# mine\n"), "{text}");
        assert!(text.contains(r#"enabled = ["hyprland", "theme", "zsh"]"#), "{text}");
        assert_eq!(s.read(&home.join(".zshenv")).unwrap(), "zsh\n");
        assert_eq!(s.read(&home.join(".config/hypr/hyprland.conf")).unwrap(), "hyprland\n");
        assert_eq!(s.read(&home.join(".config/theme/x")).unwrap(), "theme\n");
        assert!(home.join(".config/nvim").symlink_metadata().is_err(), "nvim was never linked");
        assert!(home.join(".config/hypr/gone.conf").symlink_metadata().is_err(), "the stray is removed");
        let target = s.sys.fs.read_link(&Loc::new(Root::Home, ".zshenv").unwrap()).unwrap().unwrap();
        assert!(target.to_string_lossy().contains("modules/tools/zsh/home"), "{target:?}");

        // Nothing is left to do the second time.
        migrate_modules(&s.ctx("othala update")).unwrap();
        assert_eq!(s.read(&local).unwrap(), text);
    }

    #[test]
    fn a_module_with_no_home_is_kept() {
        let s = Sandbox::new();
        old_layout(&s);
        s.put(&s.repo().join("modules/tools/yazi/module.json"), r#"{"label":"y","description":"d"}"#);
        s.put(&s.repo().join("modules/system/base/module.json"), r#"{"label":"b","description":"d"}"#);
        s.put(&s.etc().join("os-release"), "ID=arch\n");
        migrate_modules(&s.ctx("othala update")).unwrap();
        let text = s.read(&s.sys.paths.config.join("local.toml")).unwrap();
        assert!(text.contains(r#"enabled = ["base", "hyprland", "theme", "yazi", "zsh"]"#), "{text}");
    }

    #[test]
    fn an_explicit_modules_table_is_left_alone() {
        let s = Sandbox::new();
        old_layout(&s);
        let local = s.sys.paths.config.join("local.toml");
        s.put(&local, "[modules]\nenabled = [\"nvim\"]\n");
        migrate_modules(&s.ctx("othala update")).unwrap();
        assert_eq!(s.read(&local).unwrap(), "[modules]\nenabled = [\"nvim\"]\n");
        assert!(s.home().join(".zshenv").symlink_metadata().unwrap().file_type().is_symlink());
        assert!(!s.home().join(".zshenv").exists(), "still dangling: not touched");
    }

    #[test]
    fn a_machine_with_no_links_keeps_the_default() {
        let s = Sandbox::new();
        s.put(&s.repo().join("modules/tools/zsh/module.json"), r#"{"label":"z","description":"d"}"#);
        migrate_modules(&s.ctx("othala update")).unwrap();
        assert!(s.read(&s.sys.paths.config.join("local.toml")).is_none());
    }

    #[test]
    fn a_renamed_module_is_rewritten_and_relinked() {
        let s = Sandbox::new();
        let m = |name: &str, file: &str| {
            let d = s.repo().join(format!("modules/tools/{name}"));
            s.put(&d.join("module.json"), &format!(r#"{{"label":"{name}","description":"d"}}"#));
            s.put(&d.join("home").join(file), &format!("{name}\n"));
        };
        m("agents-common", ".config/agents/AGENTS.md");
        m("opencode", ".config/opencode/opencode.json");
        m("zsh", ".zshenv");
        let local = s.sys.paths.config.join("local.toml");
        s.put(&local, "# mine\n[modules]\nenabled = [\"agents\", \"zsh\"]\n");
        let home = s.home();
        s.put(&home.join(".config/agents/.keep"), "");
        s.symlink(
            "../../.local/share/othala/config/modules/tools/agents/home/.config/agents/AGENTS.md",
            &home.join(".config/agents/AGENTS.md"),
        );

        migrate_renamed(&s.ctx("othala update")).unwrap();
        let text = s.read(&local).unwrap();
        assert!(text.starts_with("# mine\n"), "{text}");
        assert!(text.contains(r#"enabled = ["agents-common", "opencode", "zsh"]"#), "{text}");

        super::super::link::link(&s.ctx("othala update"), Vec::new()).unwrap();
        assert_eq!(s.read(&home.join(".config/agents/AGENTS.md")).unwrap(), "agents-common\n");
        assert_eq!(s.read(&home.join(".config/opencode/opencode.json")).unwrap(), "opencode\n");
        let t = s.sys.fs.read_link(&Loc::new(Root::Home, ".config/agents/AGENTS.md").unwrap()).unwrap().unwrap();
        assert!(t.to_string_lossy().contains("modules/tools/agents-common/home"), "{t:?}");

        // Nothing is left to do the second time.
        migrate_renamed(&s.ctx("othala update")).unwrap();
        assert_eq!(s.read(&local).unwrap(), text);
    }

    #[test]
    fn nothing_moves_without_an_old_checkout() {
        let s = Sandbox::new();
        migrate(&s.ctx("othala update")).unwrap();
        assert!(s.commands().is_empty());
    }

    #[test]
    fn npm_and_git_recipes_are_brought_up_to_date() {
        if paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        let s = Sandbox::new();
        s.put(&s.etc().join("os-release"), "ID=arch\n");
        s.put(
            &s.repo().join("modules/tools/a/module.json"),
            r#"{"label":"A","description":"d","install":[
                {"kind":"npm","packages":["pyright"]},
                {"kind":"npm","packages":["tool"],"prefix":"~/.local/share/pi"},
                {"kind":"git","url":"https://h/z.git","dest":"~/.local/share/z"}]}"#,
        );
        // A second module linking into the same clone pulls it once.
        s.put(
            &s.repo().join("modules/tools/b/module.json"),
            r#"{"label":"B","description":"d","install":[{"kind":"git","url":"https://h/z.git","dest":"~/.local/share/z"}]}"#,
        );
        s.put(&s.home().join(".local/lib/node_modules/pyright/package.json"), "{}");
        s.put(&s.home().join(".local/share/pi/lib/node_modules/tool/package.json"), "{}");
        s.put(&s.home().join(".local/share/z/.git/HEAD"), "ref: x\n");
        update_recipes(&s.ctx("othala update")).unwrap();
        let home = s.home().display();
        assert_eq!(
            s.commands(),
            [
                format!("npm update --global --prefix {home}/.local pyright"),
                format!("npm update --global --prefix {home}/.local/share/pi tool"),
                format!("git -c core.hooksPath=/dev/null -C {home}/.local/share/z pull --ff-only --quiet"),
            ]
        );
    }
}
