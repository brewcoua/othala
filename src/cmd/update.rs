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

use std::process::ExitCode;

use anyhow::Result;

use super::selfupdate::Outcome;
use super::steps::{Steps, open_log};
use crate::cli::ThemeCmd;
use crate::context::Ctx;
use crate::error::WithHint;
use crate::link::{self, StowDir};
use crate::repo::{self, Checkout};
use crate::selfupdate::{self as su, GitLab};
use crate::sys::{Cmd, Loc, Root};
use crate::txn::Op;
use crate::txn::ops::git::Clone;
use crate::txn::ops::pkg::{SystemUpgrade, Tool};
use crate::{compat, module, paths, pkg, shell};

const STEPS: usize = 9;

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

    steps.next("system upgrade");
    steps.must("run othala update again", upgrade(ctx))?;

    steps.next("declared packages");
    steps.must("run othala sync pkg, then othala update", super::sync::packages(ctx, Vec::new(), &[]))?;

    steps.next("hardware");
    check(&steps, "run othala hardware, then othala update", super::hardware::hardware(ctx))?;

    steps.next("links");
    check(&steps, "run othala link, then othala update", super::link::link(ctx, Vec::new()))?;

    steps.next("theme");
    check(&steps, "run othala theme reapply", super::theme::run(ctx, Some(ThemeCmd::Reapply)))?;

    steps.next("system files");
    check(&steps, "run othala system", super::system::system(ctx))?;

    // Last, and its status is the command's: an update that leaves the
    // machine in a state doctor calls a problem has not succeeded, whatever
    // the steps above reported.
    steps.next("doctor");
    super::doctor::doctor(ctx, false)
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

/// `-Syu` through the AUR helper, or pacman.
fn upgrade(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("pkg").entered();
    let sys = &ctx.sys;
    if !sys.run.has("pacman") {
        tracing::warn!("pacman is missing; skipping the system upgrade (config repo SPECS.md §9)");
        return Ok(());
    }
    let tool = if let Some(name) = pkg::helper(sys) {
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

    #[test]
    fn nothing_moves_without_an_old_checkout() {
        let s = Sandbox::new();
        migrate(&s.ctx("othala update")).unwrap();
        assert!(s.commands().is_empty());
    }
}
