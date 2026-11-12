//! `othala bootstrap`: from an installed binary to a machine ready for `othala setup`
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
//! * the hardware step after the packages, because it installs through the
//!   databases that step refreshed, and before the first reboot, which is
//!   what reads the initramfs and the boot menu it regenerates.
//!
//! What a machine needs once it has modules (their packages, links, theme,
//! the desktop's services) is `othala setup`, which this ends by naming.

use std::process::ExitCode;

use anyhow::{Result, bail};
use serde::de::DeserializeOwned;
use serde::{Deserialize, Serialize};

use super::steps::{Steps, open_log};
use crate::cli::BootstrapStep as Step;
use crate::context::Ctx;
use crate::error::hinted;
use crate::repo::Checkout;
use crate::sys::{Cmd, Loc, Root};
use crate::txn::ops::exec::{Argv, Exec};
use crate::txn::ops::git::Clone;
use crate::txn::ops::pkg::{PackageInstall, Tool};
use crate::{compat, paths, pkg, platform, repo};

/// Every step, in order.
pub const ORDER: [Step; 5] = [Step::Base, Step::Helper, Step::Checkout, Step::Hardware, Step::System];

const BASE_PACKAGES: [&str; 2] = ["base-devel", "git"];
const PARU: &str = "https://aur.archlinux.org/paru.git";

/// What the options ask for.
pub struct Options {
    pub from: Option<Step>,
    pub only: Option<Step>,
}

/// `bootstrap.json` or `setup.json`: the steps the last run finished, and
/// what ran them.
#[derive(Debug, Serialize, Deserialize)]
pub(super) struct Progress<S> {
    /// Missing in a file written before this field existed, which reads as
    /// `""` and so counts as another version: starting over is right there
    /// too.
    #[serde(default)]
    pub version: String,
    pub done: Vec<S>,
}

impl<S> Default for Progress<S> {
    fn default() -> Self {
        Self { version: String::new(), done: Vec::new() }
    }
}

pub(super) fn read_progress<S: DeserializeOwned>(ctx: &Ctx, file: &str) -> Result<Progress<S>> {
    let loc = Loc::new(Root::State, file)?;
    match ctx.sys.fs.read_capped(&loc, 64 * 1024)? {
        Some(b) => Ok(serde_json::from_slice(&b).unwrap_or_else(|e| {
            tracing::warn!("ignoring {}: {e}", ctx.sys.show(&loc));
            Progress::default()
        })),
        None => Ok(Progress::default()),
    }
}

pub(super) fn write_progress<S: Serialize>(ctx: &Ctx, file: &str, p: &Progress<S>) -> Result<()> {
    if ctx.dry_run {
        return Ok(());
    }
    ctx.sys.fs.write_atomic(&Loc::new(Root::State, file)?, &serde_json::to_vec_pretty(p)?, 0o600)
}

/// Whether what the last run recorded says nothing about this one, because
/// another othala wrote it. Any difference counts, not only an upgrade: a
/// downgrade has the same mismatched steps, and a string compare needs no
/// ordering. `--from` and `--only` (`pinned`) are left alone, so running one
/// step by hand still runs one step.
pub(super) fn stale<S>(p: &Progress<S>, pinned: bool) -> bool {
    p.version != compat::VERSION && !p.done.is_empty() && !pinned
}

/// The steps to run: `--only`, `--from`, the rest of an unfinished run, or
/// all of them.
pub(super) fn selected<S: Copy + PartialEq>(order: &[S], done: &[S], from: Option<S>, only: Option<S>) -> Vec<S> {
    if let Some(s) = only {
        return vec![s];
    }
    let start = match from {
        Some(s) => s,
        None if done.len() < order.len() => order.iter().copied().find(|s| !done.contains(s)).unwrap_or(order[0]),
        None => order[0],
    };
    order.iter().copied().skip_while(|s| *s != start).collect()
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
    let mut progress: Progress<Step> = read_progress(ctx, FILE)?;
    if stale(&progress, opts.from.is_some() || opts.only.is_some()) {
        let was = if progress.version.is_empty() { "an older othala" } else { progress.version.as_str() };
        tracing::info!("{was} recorded the last bootstrap, this is {}; running every step again", compat::VERSION);
        progress.done.clear();
    }
    compat::VERSION.clone_into(&mut progress.version);
    let todo = selected(&ORDER, &progress.done, opts.from, opts.only);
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
        steps.must(&resume, run_step(ctx, step))?;
        if !progress.done.contains(&step) {
            progress.done.push(step);
        }
        write_progress(ctx, FILE, &progress)?;
    }
    tracing::info!("bootstrap complete");
    tracing::info!("next: othala setup");
    Ok(ExitCode::SUCCESS)
}

const FILE: &str = "bootstrap.json";

fn run_step(ctx: &Ctx, step: Step) -> Result<()> {
    match step {
        Step::Base => base(ctx),
        Step::Helper => helper(ctx),
        Step::Checkout => checkout(ctx),
        Step::Hardware => ok(super::hardware::hardware(ctx)),
        Step::System => ok(super::system::system(ctx)),
    }
}

pub(super) fn ok(r: Result<ExitCode>) -> Result<()> {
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
pub(super) fn checkout(ctx: &Ctx) -> Result<()> {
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

#[cfg(test)]
mod tests;
