//! `othala link` and `othala unlink`.

use std::process::ExitCode;

use anyhow::Result;

use crate::context::Ctx;
use crate::error::hinted;
use crate::link::{self, Change, Plan, StowDir};
use crate::module;
use crate::names::{ModuleName, PackageName};

fn names(pkgs: &[PackageName]) -> String {
    pkgs.iter().map(PackageName::as_str).collect::<Vec<_>>().join(" ")
}

/// Say what will be backed up before it is, as the bash pre-pass did.
pub(super) fn warn_conflicts(ctx: &Ctx, plan: &Plan) {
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

/// `names`, or the enabled modules when none are given.
fn modules_or_enabled(ctx: &Ctx, names: Vec<ModuleName>) -> Result<Vec<ModuleName>> {
    if names.is_empty() { module::enabled(&ctx.sys, &module::all(&ctx.sys)?) } else { Ok(names) }
}

pub fn link(ctx: &Ctx, mods: Vec<ModuleName>) -> Result<ExitCode> {
    let _span = tracing::info_span!("link").entered();
    let _lock = ctx.mutating()?;
    let dir = StowDir::modules(&ctx.sys, &modules_or_enabled(ctx, mods)?)?;
    let pkgs = dir.packages(&ctx.sys)?;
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

pub fn unlink(ctx: &Ctx, mods: Vec<ModuleName>, all: bool) -> Result<ExitCode> {
    let _span = tracing::info_span!("link").entered();
    if mods.is_empty() && !all {
        return Err(hinted(
            "unlink needs module names, or --all to remove every link",
            "run othala unlink <module>… or othala unlink --all",
        ));
    }
    let dir = StowDir::modules(&ctx.sys, &modules_or_enabled(ctx, mods)?)?;
    let pkgs = dir.packages(&ctx.sys)?;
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
