//! `othala system` and `othala snapshot`.

use std::ffi::OsString;
use std::process::ExitCode;

use anyhow::Result;

use crate::context::Ctx;
use crate::error::user;
use crate::system::{self, UNITS};
use crate::txn::ops::system::EnableUnit;

pub fn system(ctx: &Ctx) -> Result<ExitCode> {
    let _span = tracing::info_span!("system").entered();
    let sys = &ctx.sys;
    let files = system::plan(sys, &super::link::stamp())?;
    if files.is_empty() {
        tracing::info!("no system files in {}", sys.show(&system::root()));
        return Ok(ExitCode::SUCCESS);
    }
    let _lock = ctx.mutating()?;
    let mut changed = 0;
    for f in &files {
        if f.current {
            tracing::info!("/{} is current", f.rel);
        } else if f.differs {
            let verb = if ctx.dry_run { "would back it up" } else { "backing it up" };
            tracing::warn!("/{} differs from the repository, {verb} to {}", f.rel, sys.show(&f.op.backup));
            changed += 1;
        }
    }
    if changed > 0
        && !ctx.dry_run
        && !ctx.prompt.confirm(&format!("replace {changed} changed file(s) in /etc, keeping backups?"), true)?
    {
        return Err(user("nothing installed; the changed files are left as they are"));
    }
    let count = files.len();
    let mut txn = ctx.txn("system");
    txn.extend(files.into_iter().map(|f| f.op.into()));
    txn.run()?;
    tracing::info!("{count} system file(s) checked");

    units(ctx);
    Ok(ExitCode::SUCCESS)
}

/// Each unit is its own transaction: one that cannot be enabled must not
/// take the others back with it.
fn units(ctx: &Ctx) {
    let sys = &ctx.sys;
    if !sys.run.has("systemctl") {
        tracing::warn!("no systemctl; enable the system units by hand");
        return;
    }
    for (unit, missing) in UNITS {
        if !system::unit_installed(sys, unit) {
            tracing::warn!("{unit} is not installed; {missing}");
            continue;
        }
        let mut txn = ctx.txn("system");
        txn.push(EnableUnit::system(unit));
        if let Err(e) = txn.run() {
            tracing::debug!("{e:#}");
            tracing::warn!("could not enable {unit}; enable it before rebooting");
        }
    }
}

/// The wrapped command's status is othala's: 0–255 as it is, anything else
/// (it cannot be, from a process) as a failure.
pub fn snapshot(ctx: &Ctx, cmd: &[OsString]) -> Result<ExitCode> {
    let _span = tracing::info_span!("snapshot").entered();
    let status = crate::snapshot::run(&ctx.sys, ctx.dry_run, cmd)?;
    Ok(ExitCode::from(u8::try_from(status).unwrap_or(1)))
}
