//! `othala sync`: packages and plugins.

use std::process::ExitCode;

use anyhow::Result;

use crate::cli::SyncTarget;
use crate::context::Ctx;
use crate::error::UsageError;
use crate::module;
use crate::names::ModuleName;
use crate::pkg::{self, Package};
use crate::shell;

pub fn run(ctx: &Ctx, target: SyncTarget, modules: Vec<ModuleName>) -> Result<ExitCode> {
    let _span = tracing::info_span!("sync").entered();
    if !modules.is_empty() && target != SyncTarget::Pkg {
        return Err(UsageError("usage: othala sync pkg [<module>…]; only pkg takes modules".into()).into());
    }
    let _lock = ctx.mutating()?;
    if target != SyncTarget::Plugins {
        packages(ctx, modules, &[])?;
    }
    if target != SyncTarget::Pkg {
        plugins(ctx)?;
    }
    Ok(ExitCode::SUCCESS)
}

/// Install what `modules` (with what they require) and `inline` declare.
/// Given neither, every enabled module and the active shell backend's own
/// packages: `othala shell use` installs a backend's, and installing every
/// backend's would defeat having backends. Used by `shell use` too.
pub fn packages(ctx: &Ctx, modules: Vec<ModuleName>, inline: &[Package]) -> Result<()> {
    let sys = &ctx.sys;
    let all = module::all(sys)?;
    let active;
    let (modules, inline) = if modules.is_empty() && inline.is_empty() {
        let mut own = Vec::new();
        if let Some(name) = shell::active(sys)?
            && let Some(p) = shell::try_read(sys, &name)?
        {
            own = p.packages;
        }
        active = own;
        (module::enabled(sys, &all)?, active.as_slice())
    } else {
        (modules, inline)
    };
    let plan = pkg::plan(sys, &all, &modules, inline, pkg::noconfirm(ctx.prompt.assume_yes()))?;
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
