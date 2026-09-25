//! `othala sync`: packages and plugins.

use std::process::ExitCode;

use anyhow::Result;

use crate::cli::SyncTarget;
use crate::context::Ctx;
use crate::error::UsageError;
use crate::names::SetName;
use crate::pkg;

pub fn run(ctx: &Ctx, target: SyncTarget, sets: Vec<SetName>) -> Result<ExitCode> {
    let _span = tracing::info_span!("sync").entered();
    if !sets.is_empty() && target != SyncTarget::Pkg {
        return Err(UsageError("usage: othala sync pkg [<set>…]; only pkg takes sets".into()).into());
    }
    let _lock = ctx.mutating()?;
    if target != SyncTarget::Plugins {
        packages(ctx, sets)?;
    }
    if target != SyncTarget::Pkg {
        plugins(ctx)?;
    }
    Ok(ExitCode::SUCCESS)
}

/// Install what `sets` declare, or the default sets. Used by `shell use` too.
pub fn packages(ctx: &Ctx, sets: Vec<SetName>) -> Result<()> {
    let sys = &ctx.sys;
    let sets = if sets.is_empty() { pkg::default_sets(sys)? } else { sets };
    let plan = pkg::plan(sys, &sets, pkg::noconfirm(ctx.prompt.assume_yes()))?;
    for line in &plan.info {
        tracing::info!("{line}");
    }
    for w in &plan.warnings {
        tracing::warn!("{w}");
    }
    let mut txn = ctx.txn("packages");
    txn.extend(plan.ops.into_iter().map(Into::into));
    txn.run()?;
    Ok(())
}

fn plugins(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("plugins").entered();
    let sys = &ctx.sys;
    let (ops, warnings) = pkg::plugins(sys)?;
    for w in &warnings {
        tracing::warn!("{w}");
    }
    let mut txn = ctx.txn("plugins");
    txn.extend(ops);
    txn.run()?;

    // After tpm is there: in a dry run it may not be yet.
    match pkg::tmux_plugins(sys) {
        Ok(None) => {}
        Ok(Some(op)) => {
            let mut txn = ctx.txn("plugins");
            txn.push(op);
            txn.run()?;
        }
        Err(_) if ctx.dry_run => tracing::info!("would install the tmux plugins tmux.conf declares"),
        Err(w) => tracing::warn!("{w}"),
    }
    Ok(())
}
