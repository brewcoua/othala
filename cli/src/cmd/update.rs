//! `othala update`: the maintenance loop as one command.
//!
//! Composition only: every step is a command that exists on its own, so an
//! update that stops halfway is finished by running the rest by hand. The
//! order matters in four places:
//!
//! * the binary updates first, then hands over to the new one, so every
//!   later step runs the code the release shipped;
//! * the pull comes next, because everything after it acts on what it
//!   brought;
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
use crate::paths;
use crate::pkg;
use crate::selfupdate::{self as su, GitLab};
use crate::sys::Cmd;
use crate::txn::ops::pkg::{SystemUpgrade, Tool};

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
    if let Err(e) = super::repo::pull(ctx) {
        tracing::warn!("could not update the checkout ({e:#}); updating from it as it is");
    }
    steps.must("run othala self update, or othala repo pull", crate::compat::require(&ctx.sys))?;

    steps.next("system upgrade");
    steps.must("run othala update again", upgrade(ctx))?;

    steps.next("declared packages");
    steps.must("run othala sync pkg, then othala update", super::sync::packages(ctx, Vec::new()))?;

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
        tracing::warn!("pacman is missing; skipping the system upgrade (SPECS.md §9)");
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
