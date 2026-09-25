//! `othala link` and `othala unlink`.

use std::process::ExitCode;

use anyhow::Result;

use crate::context::Ctx;
use crate::error::hinted;
use crate::link::{self, Change, Plan, StowDir};
use crate::names::PackageName;

fn names(pkgs: &[PackageName]) -> String {
    pkgs.iter().map(PackageName::as_str).collect::<Vec<_>>().join(" ")
}

/// Say what will be backed up before it is, as the bash pre-pass did.
fn warn_conflicts(ctx: &Ctx, plan: &Plan) {
    for c in &plan.changes {
        if let Change::Conflict { link, backup, .. } = c {
            let shown = ctx.sys.show(link);
            let verb = if ctx.dry_run { "would back it up" } else { "backing it up" };
            tracing::warn!("conflict: {shown} exists and is not ours, {verb} to {}", ctx.sys.show(backup));
        }
    }
}

pub(super) fn stamp() -> String {
    jiff::Zoned::now().strftime("%Y%m%d-%H%M%S").to_string()
}

pub fn link(ctx: &Ctx, pkgs: Vec<PackageName>) -> Result<ExitCode> {
    let _span = tracing::info_span!("link").entered();
    let _lock = ctx.mutating()?;
    let dir = StowDir::main();
    let pkgs = if pkgs.is_empty() {
        dir.packages(&ctx.sys)?
    } else {
        dir.require(&ctx.sys, &pkgs)?;
        pkgs
    };
    if pkgs.is_empty() {
        anyhow::bail!("no stow packages found in {}", ctx.sys.show(&dir.loc));
    }
    let plan = link::plan::link(&ctx.sys, &dir, &pkgs, &stamp())?;
    warn_conflicts(ctx, &plan);
    let mut txn = ctx.txn("link");
    txn.extend(plan.ops());
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("linked: {}", names(&pkgs));
    }
    Ok(ExitCode::SUCCESS)
}

pub fn unlink(ctx: &Ctx, pkgs: Vec<PackageName>, all: bool) -> Result<ExitCode> {
    let _span = tracing::info_span!("link").entered();
    let dir = StowDir::main();
    let pkgs = if all { dir.packages(&ctx.sys)? } else { pkgs };
    if pkgs.is_empty() {
        return Err(hinted(
            "unlink needs package names, or --all to remove every link",
            "run othala unlink <package>… or othala unlink --all",
        ));
    }
    dir.require(&ctx.sys, &pkgs)?;
    let _lock = ctx.mutating()?;
    let plan = link::plan::unlink(&ctx.sys, &dir, &pkgs)?;
    let mut txn = ctx.txn("unlink");
    txn.extend(plan.ops());
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("unlinked: {}", names(&pkgs));
    }
    Ok(ExitCode::SUCCESS)
}
