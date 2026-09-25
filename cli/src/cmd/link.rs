//! `othala link`, `othala unlink` and `othala diff`.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;

use crate::context::Ctx;
use crate::error::hinted;
use crate::link::{self, Change, Plan, StowDir};
use crate::names::PackageName;
use crate::ui::style::{Mark, paint};

fn names(pkgs: &[PackageName]) -> String {
    pkgs.iter().map(PackageName::as_str).collect::<Vec<_>>().join(" ")
}

/// Say what will be backed up before it is, as the bash pre-pass did.
fn warn_conflicts(ctx: &Ctx, plan: &Plan) {
    for c in &plan.changes {
        if let Change::Conflict { link, backup, .. } = c {
            let shown = ctx.sys.show(link);
            tracing::warn!("conflict: {shown} exists and is not ours, backing it up to {}", ctx.sys.show(backup));
        }
    }
}

fn stamp() -> String {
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

/// The drift, on stdout: one line per change, or JSON.
pub fn diff(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let _span = tracing::info_span!("diff").entered();
    let dir = StowDir::main();
    let pkgs = dir.packages(&ctx.sys)?;
    let plan = link::plan::link(&ctx.sys, &dir, &pkgs, &stamp())?;
    let sys = &ctx.sys;
    let abs = |l| sys.fs.abs(l).display().to_string();
    let mut out = std::io::stdout().lock();
    if json {
        let rows: Vec<_> = plan
            .pending()
            .map(|c| {
                let mut row = serde_json::json!({ "area": "link", "change": c.kind(), "path": abs(c.link()) });
                match c {
                    Change::Create { target, .. } | Change::InPlace { target, .. } => {
                        row["target"] = target.display().to_string().into();
                    }
                    Change::Relink { target, was, .. } => {
                        row["target"] = target.display().to_string().into();
                        row["was"] = was.display().to_string().into();
                    }
                    Change::Conflict { target, backup, .. } => {
                        row["target"] = target.display().to_string().into();
                        row["backup"] = abs(backup).into();
                    }
                    Change::Stale { was, .. } | Change::Unlink { was, .. } => {
                        row["was"] = was.display().to_string().into();
                    }
                }
                row
            })
            .collect();
        writeln!(out, "{}", serde_json::to_string_pretty(&rows)?)?;
        return Ok(ExitCode::SUCCESS);
    }
    let caps = crate::ui::Caps::detect_stdout(ctx.caps);
    let mut n = 0;
    for c in plan.pending() {
        n += 1;
        let path = sys.show(c.link());
        let (sign, mark, rest) = match c {
            Change::Create { target, .. } | Change::InPlace { target, .. } => {
                ("+", Mark::Ok, format!("→ {}", target.display()))
            }
            Change::Relink { target, was, .. } => {
                ("~", Mark::Warn, format!("→ {} (now → {})", target.display(), was.display()))
            }
            Change::Conflict { target, backup, .. } => {
                ("!", Mark::Error, format!("→ {} (in the way; backed up to {})", target.display(), sys.show(backup)))
            }
            Change::Stale { was, .. } | Change::Unlink { was, .. } => {
                ("-", Mark::Warn, format!("(dangling link to {})", was.display()))
            }
        };
        writeln!(out, "{} link {path} {rest}", paint(caps, mark.style(), sign))?;
    }
    if n == 0 {
        tracing::info!("no drift: every link is in place");
    }
    Ok(ExitCode::SUCCESS)
}
