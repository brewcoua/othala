//! `othala preset …`.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;
use serde_json::json;

use super::theme::{apply, write_index};
use crate::cli::PresetCmd;
use crate::context::Ctx;
use crate::names::PresetName;
use crate::theme::apply::Wallpaper;
use crate::theme::preset;
use crate::txn::ops::fs::{Remove, WriteFile};

pub fn run(ctx: &Ctx, cmd: Option<PresetCmd>) -> Result<ExitCode> {
    let _span = tracing::info_span!("preset").entered();
    match cmd.unwrap_or(PresetCmd::List { json: false }) {
        PresetCmd::List { json } => list(ctx, json),
        PresetCmd::Save { name } => save(ctx, &name),
        PresetCmd::Use { name } => {
            let mut p = preset::read(&ctx.sys, &name)?;
            for w in p.prune() {
                tracing::warn!("{w}");
            }
            apply(ctx, p.theme, Wallpaper::Preset { path: p.wallpaper, screens: p.screens }, Some(p.overrides))
        }
        PresetCmd::Rm { name } => rm(ctx, &name),
    }
}

fn save(ctx: &Ctx, name: &PresetName) -> Result<ExitCode> {
    let _lock = ctx.mutating()?;
    let loc = preset::loc(name)?;
    let replaced = ctx.sys.fs.exists(&loc)?;
    let mut txn = ctx.txn("preset");
    txn.push(WriteFile::new(loc, preset::capture(&ctx.sys)?.render(), 0o644));
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("{} preset {name}", if replaced { "replaced" } else { "saved" });
    }
    write_index(ctx)
}

fn rm(ctx: &Ctx, name: &PresetName) -> Result<ExitCode> {
    let _lock = ctx.mutating()?;
    // Read first, so a name that is not a preset fails here.
    preset::read(&ctx.sys, name)?;
    let mut txn = ctx.txn("preset");
    txn.push(Remove { loc: preset::loc(name)?, prune_up_to: None });
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("removed preset {name}");
    }
    write_index(ctx)
}

fn list(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let mut rows = Vec::new();
    for name in preset::names(&ctx.sys)? {
        rows.push((preset::read(&ctx.sys, &name)?, name));
    }
    let mut out = std::io::stdout().lock();
    if json {
        let doc: Vec<_> = rows
            .iter()
            .map(|(p, name)| {
                json!({
                    "preset": name,
                    "theme": p.theme,
                    "wallpaper": p.wallpaper,
                    "screens": p.screens,
                    "overrides": p.overrides,
                })
            })
            .collect();
        writeln!(out, "{}", serde_json::to_string_pretty(&doc)?)?;
        return Ok(ExitCode::SUCCESS);
    }
    for (p, name) in rows {
        let wallpaper = p.wallpaper.as_deref().and_then(|w| w.file_name()).map_or("-".into(), |f| f.to_string_lossy());
        writeln!(out, "{name:<16} {:<12} {wallpaper}", p.theme.as_str())?;
    }
    Ok(ExitCode::SUCCESS)
}
