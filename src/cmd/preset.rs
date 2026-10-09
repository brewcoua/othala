//! `othala preset …`.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;
use serde_json::{Map, Value, json};

use super::theme::{apply, write_index};
use crate::cli::PresetCmd;
use crate::context::Ctx;
use crate::error::user;
use crate::names::PresetName;
use crate::theme::apply::Wallpaper;
use crate::theme::{self, preset};
use crate::txn::ops::fs::{Remove, WriteFile};

pub fn run(ctx: &Ctx, cmd: Option<PresetCmd>) -> Result<ExitCode> {
    let _span = tracing::info_span!("preset").entered();
    match cmd.unwrap_or(PresetCmd::List { json: false }) {
        PresetCmd::List { json } => list(ctx, json),
        PresetCmd::Save { name } => save(ctx, &name),
        PresetCmd::Use { name } => use_preset(ctx, name),
        PresetCmd::Rm { name } => rm(ctx, &name),
    }
}

fn is_shipped(ctx: &Ctx, name: &PresetName) -> Result<bool> {
    ctx.sys.fs.exists(&theme::shipped_loc(name)?)
}

/// A shipped preset starts over from its own look: no overrides, its own
/// wallpaper. One of the user's brings back what it saved.
fn use_preset(ctx: &Ctx, name: PresetName) -> Result<ExitCode> {
    if is_shipped(ctx, &name)? {
        return apply(ctx, name, Wallpaper::Own, Some(Map::new()), true);
    }
    let mut p = preset::read(&ctx.sys, &name)?;
    for w in p.prune() {
        tracing::warn!("{w}");
    }
    apply(ctx, p.base, Wallpaper::Preset { path: p.wallpaper, screens: p.screens }, Some(p.overrides), true)
}

fn save(ctx: &Ctx, name: &PresetName) -> Result<ExitCode> {
    if is_shipped(ctx, name)? {
        return Err(user(format!("{name} is a shipped preset; save under another name")));
    }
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
    if is_shipped(ctx, name)? {
        return Err(user(format!("{name} is a shipped preset; it cannot be removed")));
    }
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

/// Shipped presets, then the user's. `*` marks the base preset in force and
/// a user preset whose look is the current one.
fn list(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let active = theme::active(sys);
    let current = preset::capture(sys).ok();
    let mut shipped = Vec::new();
    for name in theme::shipped_names(sys)? {
        let v = theme::read_shipped(sys, &name)?.unwrap_or(Value::Null);
        shipped.push((active.as_deref() == Some(name.as_str()), name, v));
    }
    let mut own = Vec::new();
    for name in preset::names(&ctx.sys)? {
        let p = preset::read(&ctx.sys, &name)?;
        own.push((current.as_ref() == Some(&p), name, p));
    }
    let mut out = std::io::stdout().lock();
    if json {
        let doc: Vec<Value> = shipped
            .iter()
            .map(|(active, name, v)| {
                json!({
                    "preset": name,
                    "shipped": true,
                    "active": active,
                    "name": v.get("name"),
                    "scheme": v.get("scheme"),
                    "wallpaper": v.get("wallpaper"),
                    "match_wallpaper": v.get("match_wallpaper").and_then(Value::as_bool).unwrap_or(false),
                })
            })
            .chain(own.iter().map(|(active, name, p)| {
                json!({
                    "preset": name,
                    "shipped": false,
                    "active": active,
                    "base": p.base,
                    "wallpaper": p.wallpaper,
                    "screens": p.screens,
                    "overrides": p.overrides,
                })
            }))
            .collect();
        writeln!(out, "{}", serde_json::to_string_pretty(&doc)?)?;
        return Ok(ExitCode::SUCCESS);
    }
    let marker = |active: bool| if active { "* " } else { "  " };
    for (active, name, v) in shipped {
        let field = |k: &str| v.get(k).and_then(Value::as_str).unwrap_or("-").to_owned();
        let wallpaper = if v.get("match_wallpaper").and_then(Value::as_bool) == Some(true) {
            format!("{} (matched)", field("wallpaper"))
        } else {
            field("wallpaper")
        };
        writeln!(out, "{}{name:<16} {:<8} {:<16} {wallpaper}", marker(active), "shipped", field("scheme"))?;
    }
    for (active, name, p) in own {
        let wallpaper = p.wallpaper.as_deref().and_then(|w| w.file_name()).map_or("-".into(), |f| f.to_string_lossy());
        writeln!(out, "{}{name:<16} {:<8} {:<16} {wallpaper}", marker(active), "user", format!("on {}", p.base))?;
    }
    Ok(ExitCode::SUCCESS)
}
