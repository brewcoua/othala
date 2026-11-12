//! `othala bootstrap`: from an installed binary to a working desktop
//! (docs/cli.md#bootstrap-installer-and-releases).
//!
//! Composition only. Every step is a command that exists on its own, so a
//! bootstrap that stops halfway can be finished by hand, and any step can be
//! run again later. Progress is kept in `$XDG_STATE_HOME/othala/bootstrap.json`
//! so that running bootstrap again resumes where the last run stopped. It
//! belongs to the othala that wrote it: a different binary has different
//! steps, so it starts over.
//!
//! The order matters:
//!
//! * the base packages and the checkout come first, because every later
//!   step reads the checkout or calls a program;
//! * assets before presets, because a preset that matches its colours to its
//!   wallpaper cannot resolve without the image;
//! * the hardware step after the packages, because it installs through the
//!   databases that step refreshed, and before the first reboot, which is
//!   what reads the initramfs and the boot menu it regenerates;
//! * links before the preset, because the fragments it writes are only
//!   read through configs that are already linked;
//! * the system files after the shell backend, because the greeter they
//!   configure launches the session the backend has to be ready for;
//! * the default applications after the shell backend, whose viewer they
//!   name first;
//! * chsh last, so a failure never leaves an account with an unusable shell.

use std::path::{Path, PathBuf};
use std::process::ExitCode;

use anyhow::{Result, bail};
use serde::{Deserialize, Serialize};

use super::steps::{Steps, open_log};
use crate::cli::{AssetsCmd, BootstrapStep as Step, ShellCmd, SyncTarget, ThemeCmd};
use crate::context::Ctx;
use crate::error::hinted;
use crate::names::{BackendName, PresetName};
use crate::repo::Checkout;
use crate::sys::fs::ambient_stat;
use crate::sys::{Cmd, Loc, Root};
use crate::theme::apply::Wallpaper;
use crate::theme::local_toml::LocalToml;
use crate::txn::ops::exec::{Argv, Exec};
use crate::txn::ops::fs::WriteFile;
use crate::txn::ops::git::Clone;
use crate::txn::ops::pkg::{PackageInstall, Tool};
use crate::txn::ops::system::{Chsh, EnableUnit, user_unit_exists};
use crate::{compat, module, paths, pkg, platform, repo, shell, theme};

/// Every step, in order.
pub const ORDER: [Step; 15] = [
    Step::Base,
    Step::Helper,
    Step::Checkout,
    Step::Packages,
    Step::Hardware,
    Step::Assets,
    Step::Links,
    Step::Plugins,
    Step::Index,
    Step::Theme,
    Step::Shell,
    Step::System,
    Step::Services,
    Step::Defaults,
    Step::LoginShell,
];

/// Enabled, not started: a socket unit only has to be listening, and
/// starting a user service from a TTY mid-bootstrap asks it to find a
/// Wayland session that does not exist yet.
const USER_UNITS: [&str; 5] =
    ["foot-server.socket", "pipewire.socket", "pipewire-pulse.socket", "wireplumber.service", "gpg-agent.socket"];

/// The default applications for these types, in `mimeapps.list`. Each is a
/// list, and xdg-open and GIO take the first whose desktop file exists: the
/// shell backend's viewers come first, and are only linked while it is the
/// backend.
const IMAGE_TYPES: [&str; 10] = ["png", "jpeg", "gif", "webp", "bmp", "tiff", "svg+xml", "avif", "heif", "jxl"];
const IMAGE_FALLBACK: &str = "swayimg.desktop";
const VIDEO_TYPES: [&str; 8] = ["mp4", "webm", "x-matroska", "quicktime", "x-msvideo", "mpeg", "ogg", "3gpp"];
const VIDEO_APPS: &str = "mpv.desktop;";
const DEFAULTS_SECTION: &str = "[Default Applications]";

const BASE_PACKAGES: [&str; 2] = ["base-devel", "git"];
const PARU: &str = "https://aur.archlinux.org/paru.git";

/// What the options ask for.
pub struct Options {
    pub preset: Option<PresetName>,
    pub shell: Option<BackendName>,
    pub from: Option<Step>,
    pub only: Option<Step>,
}

/// `bootstrap.json`: the steps the last run finished, and what ran them.
#[derive(Debug, Default, Serialize, Deserialize)]
struct Progress {
    /// Missing in a file written before this field existed, which reads as
    /// `""` and so counts as another version: starting over is right there
    /// too.
    #[serde(default)]
    version: String,
    done: Vec<Step>,
}

fn progress_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "bootstrap.json")?)
}

fn read_progress(ctx: &Ctx) -> Result<Progress> {
    let loc = progress_loc()?;
    match ctx.sys.fs.read_capped(&loc, 64 * 1024)? {
        Some(b) => Ok(serde_json::from_slice(&b).unwrap_or_else(|e| {
            tracing::warn!("ignoring {}: {e}", ctx.sys.show(&loc));
            Progress::default()
        })),
        None => Ok(Progress::default()),
    }
}

fn write_progress(ctx: &Ctx, p: &Progress) -> Result<()> {
    if ctx.dry_run {
        return Ok(());
    }
    ctx.sys.fs.write_atomic(&progress_loc()?, &serde_json::to_vec_pretty(p)?, 0o600)
}

/// Whether what the last run recorded says nothing about this one, because
/// another othala wrote it. Any difference counts, not only an upgrade: a
/// downgrade has the same mismatched steps, and a string compare needs no
/// ordering. `--from` and `--only` are left alone, so running one step by
/// hand still runs one step.
fn stale(p: &Progress, opts: &Options) -> bool {
    p.version != compat::VERSION && !p.done.is_empty() && opts.from.is_none() && opts.only.is_none()
}

/// The steps to run: `--only`, `--from`, the rest of an unfinished run, or
/// all of them.
pub fn selected(done: &[Step], from: Option<Step>, only: Option<Step>) -> Vec<Step> {
    if let Some(s) = only {
        return vec![s];
    }
    let start = match from {
        Some(s) => s,
        None if done.len() < ORDER.len() => ORDER.iter().copied().find(|s| !done.contains(s)).unwrap_or(Step::Base),
        None => Step::Base,
    };
    ORDER.iter().copied().skip_while(|s| *s != start).collect()
}

pub fn bootstrap(ctx: &Ctx, opts: &Options) -> Result<ExitCode> {
    let _span = tracing::info_span!("bootstrap").entered();
    let sys = &ctx.sys;
    if !platform::is_arch(sys) {
        return Err(hinted(
            format!("othala bootstrap provisions Arch (this is {})", platform::os_id(sys)),
            "see docs/00-arch-install.md",
        ));
    }
    if !sys.run.has("sudo") {
        return Err(hinted("sudo is required to install packages", "install sudo, and add yourself to wheel"));
    }
    let _lock = ctx.mutating()?;
    let mut progress = read_progress(ctx)?;
    if stale(&progress, opts) {
        let was = if progress.version.is_empty() { "an older othala" } else { progress.version.as_str() };
        tracing::info!("{was} recorded the last bootstrap, this is {}; running every step again", compat::VERSION);
        progress.done.clear();
    }
    compat::VERSION.clone_into(&mut progress.version);
    let todo = selected(&progress.done, opts.from, opts.only);
    if opts.only.is_none() && opts.from.is_none() && todo.len() < ORDER.len() {
        tracing::info!("resuming the last bootstrap at {}", todo[0].name());
    }
    if ctx.prompt.is_interactive() && !ctx.prompt.assume_yes() {
        let names: Vec<&str> = todo.iter().map(|s| s.name()).collect();
        tracing::info!("steps: {}", names.join(", "));
        if !ctx.prompt.confirm("run these steps?", true)? {
            bail!("bootstrap cancelled");
        }
    }
    let log = open_log(ctx, "bootstrap")?;
    let mut steps = Steps::new(todo.len(), log);
    for step in todo {
        steps.next(step.name());
        let resume = format!("fix it, then run othala bootstrap (or othala bootstrap --from {})", step.name());
        steps.must(&resume, run_step(ctx, opts, step))?;
        if !progress.done.contains(&step) {
            progress.done.push(step);
        }
        write_progress(ctx, &progress)?;
    }
    tracing::info!("bootstrap complete; othala doctor checks the result");
    Ok(ExitCode::SUCCESS)
}

fn run_step(ctx: &Ctx, opts: &Options, step: Step) -> Result<()> {
    match step {
        Step::Base => base(ctx),
        Step::Helper => helper(ctx),
        Step::Checkout => checkout(ctx),
        Step::Packages => super::sync::packages(ctx, Vec::new(), &[]),
        Step::Hardware => ok(super::hardware::hardware(ctx)),
        Step::Assets => ok(super::assets::run(ctx, Some(AssetsCmd::Fetch { ids: Vec::new() }))),
        Step::Links => {
            enable_default(ctx)?;
            ok(super::link::link(ctx, Vec::new()))
        }
        Step::Plugins => ok(super::sync::run(ctx, SyncTarget::Plugins, Vec::new())),
        Step::Index => ok(super::theme::run(ctx, Some(ThemeCmd::Index))),
        Step::Theme => {
            let name = choose_preset(ctx, opts.preset.clone())?;
            // Not `preset use`, which would clear the overrides a re-run should keep.
            ok(super::theme::apply(ctx, name, Wallpaper::Own, None, false))
        }
        Step::Shell => {
            let name = choose_backend(ctx, opts.shell.clone())?;
            ok(super::shell::run(ctx, Some(ShellCmd::Use { name })))
        }
        Step::System => ok(super::system::system(ctx)),
        Step::Services => services(ctx),
        Step::Defaults => defaults(ctx),
        Step::LoginShell => {
            login_shell(ctx);
            Ok(())
        }
    }
}

/// A machine with no `[modules]` table gets the default written out, every
/// module whose layer runs here, so the choice is explicit from now on.
fn enable_default(ctx: &Ctx) -> Result<()> {
    let sys = &ctx.sys;
    if LocalToml::read(sys)?.doc.contains_key("modules") {
        return Ok(());
    }
    let all = module::all(sys)?;
    let here: Vec<_> = all.iter().filter(|m| m.layer.runs_here(sys)).map(|m| m.name.clone()).collect();
    let mut txn = ctx.txn("modules");
    txn.push(super::update::write_enabled(sys, &module::closure(&all, &here)?)?);
    txn.run()?;
    Ok(())
}

fn ok(r: Result<ExitCode>) -> Result<()> {
    if r? == ExitCode::SUCCESS { Ok(()) } else { bail!("the step did not succeed") }
}

/// git and base-devel: makepkg and every AUR build need them.
fn base(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("pkg").entered();
    let noconfirm = pkg::noconfirm(ctx.prompt.assume_yes());
    let mut txn = ctx.txn("pkg");
    txn.push(PackageInstall {
        tool: Tool::Pacman,
        packages: BASE_PACKAGES.iter().map(|p| (*p).to_owned()).collect(),
        noconfirm,
    });
    txn.run()?;
    Ok(())
}

/// paru, built from source, unless a working AUR helper is already here.
/// From source rather than from paru-bin: the binary package is linked
/// against the libalpm that existed when it was built, so a pacman upgrade
/// that bumps that soname leaves it unable to run. `makepkg -s` installs
/// paru's `cargo` makedepend itself, so nothing has to be here first.
///
/// A helper that is installed and cannot run counts as absent, which makes
/// this step the rebuild as well as the install.
fn helper(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("pkg").entered();
    let sys = &ctx.sys;
    if let Some(h) = pkg::helper(sys) {
        tracing::info!("{h} is already installed");
        return Ok(());
    }
    if let Some(h) = pkg::helper_broken(sys) {
        tracing::warn!("{h} is installed but will not run; rebuilding paru from source");
    }
    let dir = Loc::new(Root::Cache, "build/paru")?;
    if !ctx.dry_run && sys.fs.lstat(&dir)?.is_some() {
        sys.fs.remove_tree(&dir)?;
    }
    if let Some(parent) = dir.parent()
        && !ctx.dry_run
    {
        sys.fs.create_dir_all(&parent, 0o700)?;
    }
    let path = sys.fs.abs(&dir);
    // A rustup with no default toolchain leaves a cargo shim that fails,
    // and makepkg's own error for that names neither rustup nor the fix.
    if sys.run.has("rustup") && !sys.run.run(&Cmd::new("cargo").arg("--version")).is_ok_and(|o| o.ok()) {
        tracing::warn!("cargo does not run; rustup default stable, then othala bootstrap --only helper");
    }
    let mut txn = ctx.txn("pkg");
    txn.push(Exec::visible(
        "paru",
        Argv::new("git", ["-c", "core.hooksPath=/dev/null", "clone", "--quiet", "--depth", "1", "--", PARU])
            .arg(path.to_string_lossy()),
    ));
    txn.push(Exec::interactive("paru", Argv::new("makepkg", ["-si"]).cwd(&path)));
    txn.run()?;
    if !ctx.dry_run && pkg::helper(sys).is_none() {
        tracing::warn!("paru could not be installed; othala sync will skip the AUR packages");
    }
    Ok(())
}

/// Clone the checkouts, or bring existing ones up to date.
fn checkout(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("repo").entered();
    let sys = &ctx.sys;
    let missing: Vec<Checkout> =
        Checkout::all(&sys.paths).into_iter().filter(|c| !repo::is_checkout(sys, *c)).collect();
    if missing.is_empty() {
        if let Err(e) = super::repo::pull(ctx) {
            tracing::warn!("could not update the checkouts ({e:#}); bootstrapping them as they are");
        }
    } else {
        let mut txn = ctx.txn("repo");
        for c in &missing {
            let (var, default) = c.url();
            txn.push(Clone { checkout: *c, url: paths::var(var).unwrap_or_else(|| default.to_owned()) });
        }
        txn.run()?;
        if !ctx.dry_run {
            // Cloned over https so this works before any key exists.
            for c in &missing {
                let ssh = c.url().1.replacen("https://gitlab.com/", "git@gitlab.com:", 1);
                tracing::info!(
                    "to push the {} checkout from this machine: git -C {} remote set-url origin {ssh}",
                    c.label(),
                    sys.paths.tilde(c.path(&sys.paths))
                );
            }
        }
    }
    if ctx.dry_run && !Checkout::all(&sys.paths).iter().all(|c| repo::is_checkout(sys, *c)) {
        return Ok(());
    }
    crate::compat::require(sys)
}

/// The preset to apply, in order: what was asked for (or `OTHALA_PRESET`), what this machine
/// already had, a choice when someone is there to make it, then nocturne,
/// then any preset at all. A machine with no local.toml is the normal
/// first-boot case and must not stop here.
fn choose_preset(ctx: &Ctx, asked: Option<PresetName>) -> Result<PresetName> {
    let sys = &ctx.sys;
    if let Some(n) = asked {
        return Ok(n);
    }
    if let Some(n) = LocalToml::read(sys)?.preset() {
        return Ok(PresetName::try_from(n)?);
    }
    let names = theme::shipped_names(sys)?;
    let Some(first) = names.first() else {
        bail!("no presets in {}", sys.paths.tilde(&sys.paths.root.join("presets")));
    };
    let fallback = names.iter().position(|n| n.as_str() == "nocturne").unwrap_or(0);
    if ctx.prompt.is_interactive() && !ctx.prompt.assume_yes() {
        let options = names.iter().map(|n| n.as_str().to_owned()).collect();
        return Ok(PresetName::try_from(ctx.prompt.select("which preset?", options, fallback)?)?);
    }
    let name = names.get(fallback).unwrap_or(first).clone();
    tracing::warn!("local.toml names no preset; applying {} (othala preset use <name> changes it)", name.as_str());
    Ok(name)
}

/// The shell backend: asked for (or `OTHALA_SHELL_BACKEND`), the active
/// one, the only one there is, or a choice.
fn choose_backend(ctx: &Ctx, asked: Option<BackendName>) -> Result<BackendName> {
    let sys = &ctx.sys;
    let name = if let Some(n) = asked {
        n
    } else if let Some(n) = shell::active(sys)? {
        n
    } else {
        let mut names = shell::names(sys)?;
        if names.len() == 1 {
            names.remove(0)
        } else if names.is_empty() {
            bail!("no shell backends in {}", sys.paths.tilde(&sys.paths.shell_root));
        } else if ctx.prompt.is_interactive() && !ctx.prompt.assume_yes() {
            let options = names.iter().map(|n| n.as_str().to_owned()).collect();
            BackendName::try_from(ctx.prompt.select("which shell backend?", options, 0)?)?
        } else {
            return Err(hinted("several shell backends and none chosen", "pass --shell <name>"));
        }
    };
    if shell::try_read(sys, &name)?.is_none() {
        return Err(hinted(format!("unknown shell backend: {}", name.as_str()), "see othala shell list"));
    }
    Ok(name)
}

/// The user units the desktop needs, those this machine has.
fn services(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("services").entered();
    let sys = &ctx.sys;
    if !sys.run.has("systemctl") {
        tracing::warn!("no systemctl; skipping user services");
        return Ok(());
    }
    let mut txn = ctx.txn("services");
    for unit in USER_UNITS {
        if user_unit_exists(sys, unit)? {
            txn.push(EnableUnit::user(unit));
        } else {
            tracing::warn!("no user unit {unit} on this machine; skipping it");
        }
    }
    txn.run()?;
    Ok(())
}

/// Pictures and video open in the desktop's viewers. Only the keys for
/// those types are written; the rest of `mimeapps.list` is the user's.
fn defaults(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("defaults").entered();
    let sys = &ctx.sys;
    let loc = Loc::under(Root::Home, &sys.paths.home, &sys.paths.config_home.join("mimeapps.list"))?;
    let old = sys.fs.read_string(&loc)?.unwrap_or_default();
    let viewers = match shell::active(sys)? {
        Some(name) => shell::try_read(sys, &name)?.map(|p| p.image_apps).unwrap_or_default(),
        None => Vec::new(),
    };
    let mut txn = ctx.txn("defaults");
    txn.push(WriteFile::new(loc, with_defaults(&old, &viewers), 0o644));
    txn.run()?;
    Ok(())
}

/// `mimeapps` with ours first in its `[Default Applications]`, replacing any
/// earlier choice for the same types. `viewers` are tried before the
/// fallback for pictures.
fn with_defaults(mimeapps: &str, viewers: &[String]) -> String {
    let image_apps: String =
        viewers.iter().map(String::as_str).chain([IMAGE_FALLBACK]).flat_map(|a| [a, ";"]).collect();
    let ours: Vec<String> = IMAGE_TYPES
        .iter()
        .map(|t| format!("image/{t}={image_apps}"))
        .chain(VIDEO_TYPES.iter().map(|t| format!("video/{t}={VIDEO_APPS}")))
        .collect();
    let key = |line: &str| line.split_once('=').map(|(k, _)| k.trim().to_owned());
    let keys: Vec<String> = ours.iter().filter_map(|l| key(l)).collect();
    let mut out = Vec::new();
    let mut found = false;
    let mut inside = false;
    for line in mimeapps.lines() {
        let t = line.trim();
        if t.starts_with('[') {
            inside = t == DEFAULTS_SECTION;
        } else if inside && key(t).is_some_and(|k| keys.contains(&k)) {
            continue;
        }
        out.push(line.to_owned());
        if inside && t == DEFAULTS_SECTION {
            found = true;
            out.extend(ours.iter().cloned());
        }
    }
    if !found {
        if out.last().is_some_and(|l| !l.trim().is_empty()) {
            out.push(String::new());
        }
        out.push(DEFAULTS_SECTION.to_owned());
        out.extend(ours);
    }
    out.join("\n") + "\n"
}

/// zsh as the login shell, and chsh only when it changes something: it asks
/// for a password, and a bootstrap that asks for one it does not need
/// trains the wrong reflex.
fn login_shell(ctx: &Ctx) {
    let _span = tracing::info_span!("shell").entered();
    let sys = &ctx.sys;
    let Some(zsh) = find_zsh() else {
        tracing::warn!("zsh is not installed; leaving the login shell alone");
        return;
    };
    if platform::login_shell(sys).as_deref() == Some(zsh.as_path()) {
        tracing::info!("the login shell is already {}", zsh.display());
        return;
    }
    if !platform::is_listed_shell(sys, &zsh) {
        tracing::warn!("{} is not listed in /etc/shells; chsh would refuse it", zsh.display());
        return;
    }
    if !sys.run.has("chsh") {
        tracing::warn!("chsh is missing; set the login shell by hand");
        return;
    }
    let mut txn = ctx.txn("shell");
    txn.push(Chsh { shell: zsh });
    if let Err(e) = txn.run() {
        tracing::warn!("chsh failed ({e:#}); set the login shell by hand");
    }
}

fn find_zsh() -> Option<PathBuf> {
    ["/usr/bin/zsh", "/bin/zsh"].into_iter().map(PathBuf::from).find(|p| ambient_stat(Path::new(p)).found().is_some())
}

#[cfg(test)]
mod tests;
