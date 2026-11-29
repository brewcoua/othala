//! `othala assets …`: wallpapers and fonts.

use std::process::ExitCode;

use anyhow::Result;

use crate::assets;
use crate::cli::AssetsCmd;
use crate::context::Ctx;
use crate::error::user;
use crate::names::WallpaperId;
use crate::theme;
use crate::txn::ops::fs::Remove;
use crate::txn::ops::net::Local;

pub fn run(ctx: &Ctx, cmd: Option<AssetsCmd>) -> Result<ExitCode> {
    let _span = tracing::info_span!("assets").entered();
    match cmd.unwrap_or(AssetsCmd::Verify { ids: Vec::new() }) {
        AssetsCmd::Fetch { ids } => fetch(ctx, &ids),
        AssetsCmd::Verify { ids } => verify(ctx, &ids),
        AssetsCmd::Prune => prune(ctx),
    }
}

fn names(ids: &[WallpaperId]) -> Vec<String> {
    ids.iter().map(|i| i.as_str().to_owned()).collect()
}

fn fetch(ctx: &Ctx, ids: &[WallpaperId]) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let manifest = theme::read_manifest(sys)?;
    let ids = assets::ids(&manifest, &names(ids))?;
    let _lock = ctx.mutating()?;
    let assets::FetchPlan { ops, present, fetched, moved } = assets::plan_fetch(sys, &manifest, &ids)?;
    let mut txn = ctx.txn("assets");
    txn.extend(ops);
    txn.run()?;
    if ctx.dry_run {
        tracing::info!("wallpapers: {present} already installed, {moved} would be moved, {fetched} would be fetched");
    } else {
        // The move leaves the old directory empty once every file in it is a package.
        let old = theme::legacy_wallpaper_dir()?;
        if moved > 0 && sys.fs.list(&old)?.is_empty() {
            sys.fs.remove_dir(&old)?;
        }
        tracing::info!("wallpapers: {present} already installed, {moved} moved, {fetched} fetched");
    }
    assets::check_fonts(sys)?;
    Ok(ExitCode::SUCCESS)
}

fn verify(ctx: &Ctx, ids: &[WallpaperId]) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let manifest = theme::read_manifest(sys)?;
    let (mut ok, mut missing, mut corrupt) = (0, 0, 0);
    for id in assets::ids(&manifest, &names(ids))? {
        match assets::state(sys, &id, &manifest[id.as_str()])? {
            Local::Ok => ok += 1,
            Local::Missing => {
                tracing::warn!("{id}: not installed; run othala assets fetch");
                missing += 1;
            }
            Local::Corrupt => {
                tracing::error!("{id}: does not match its recorded checksum");
                corrupt += 1;
            }
        }
    }
    tracing::info!("wallpapers: {ok} verified, {missing} missing, {corrupt} corrupt");
    let fonts = assets::check_fonts(sys)?;
    Ok(if fonts && missing + corrupt == 0 { ExitCode::SUCCESS } else { ExitCode::FAILURE })
}

/// Pruning deletes a wallpaper that may exist nowhere else: the manifest
/// only promises a URL for files it lists. So this asks, every time, and
/// refuses rather than guessing when there is nobody to ask (docs/cli.md#assets).
fn prune(ctx: &Ctx) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let manifest = theme::read_manifest(sys)?;
    let doomed = assets::orphans(sys, &manifest)?;
    if doomed.is_empty() {
        tracing::info!("nothing to prune");
        return Ok(ExitCode::SUCCESS);
    }
    let count = doomed.len();
    tracing::warn!("{count} file(s) belong to no wallpaper in assets/wallpapers.json:");
    for loc in &doomed {
        eprintln!("  {}", sys.fs.abs(loc).display());
    }
    if !ctx.dry_run && !ctx.prompt.confirm_destructive(&format!("delete these {count} file(s)"))? {
        return Err(user("nothing deleted"));
    }
    let _lock = ctx.mutating()?;
    let mut txn = ctx.txn("assets");
    txn.extend(doomed.into_iter().map(|loc| Remove { loc, prune_up_to: None }.into()));
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("deleted {count} file(s)");
    }
    Ok(ExitCode::SUCCESS)
}
