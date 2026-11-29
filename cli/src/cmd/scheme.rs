//! `othala scheme …`.

use std::io::Write;
use std::process::ExitCode;

use anyhow::{Context, Result};
use serde_json::json;

use super::theme::{apply, write_index};
use crate::cli::SchemeCmd;
use crate::context::Ctx;
use crate::error::{hinted, user};
use crate::names::SchemeName;
use crate::sys::Loc;
use crate::theme::apply::Wallpaper;
use crate::theme::local_toml::LocalToml;
use crate::theme::model::Scheme;
use crate::theme::{self, preset, scheme};
use crate::txn::ops::fs::{Remove, WriteFile};

pub fn run(ctx: &Ctx, cmd: Option<SchemeCmd>) -> Result<ExitCode> {
    let _span = tracing::info_span!("scheme").entered();
    match cmd.unwrap_or(SchemeCmd::List { json: false }) {
        SchemeCmd::List { json } => list(ctx, json),
        SchemeCmd::Copy { src, new } => copy(ctx, &src, &new),
        SchemeCmd::Set { name, pairs } => set(ctx, &name, &pairs),
        SchemeCmd::Rm { name } => rm(ctx, &name),
    }
}

/// The scheme in force, as the state file records it.
fn active(ctx: &Ctx) -> Option<SchemeName> {
    theme::read_state(&ctx.sys).map(|s| s.scheme)
}

fn exists(ctx: &Ctx, name: &SchemeName) -> Result<bool> {
    Ok(ctx.sys.fs.exists(&theme::shipped_scheme_loc(name)?)? || ctx.sys.fs.exists(&theme::user_scheme_loc(name)?)?)
}

/// One of the user's schemes. A shipped one is read-only, and says so.
fn read_user(ctx: &Ctx, name: &SchemeName) -> Result<(Loc, Scheme)> {
    let loc = theme::user_scheme_loc(name)?;
    if !ctx.sys.fs.exists(&loc)? {
        if ctx.sys.fs.exists(&theme::shipped_scheme_loc(name)?)? {
            return Err(hinted(
                format!("{name} is a shipped scheme; it cannot be changed"),
                format!("copy it first: othala scheme copy {name} <new>"),
            ));
        }
        return Err(hinted(format!("no scheme named {name}"), "try: othala scheme list"));
    }
    let s = theme::read_scheme(&ctx.sys, &loc)?;
    Ok((loc, s))
}

fn render(s: &Scheme) -> Result<String> {
    Ok(serde_json::to_string_pretty(s)? + "\n")
}

fn copy(ctx: &Ctx, src: &SchemeName, new: &SchemeName) -> Result<ExitCode> {
    if exists(ctx, new)? {
        return Err(user(format!("a scheme named {new} exists; copy to another name")));
    }
    let loc = theme::scheme_loc(&ctx.sys, src)?;
    if !ctx.sys.fs.exists(&loc)? {
        return Err(hinted(format!("no scheme named {src}"), "try: othala scheme list"));
    }
    let mut s = theme::read_scheme(&ctx.sys, &loc)?;
    s.name = Some(new.to_string());
    let _lock = ctx.mutating()?;
    let mut txn = ctx.txn("scheme");
    txn.push(WriteFile::new(theme::user_scheme_loc(new)?, render(&s)?, 0o644));
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("copied scheme {src} to {new}");
    }
    write_index(ctx)
}

fn set(ctx: &Ctx, name: &SchemeName, pairs: &[String]) -> Result<ExitCode> {
    let (loc, mut s) = read_user(ctx, name)?;
    scheme::set(&mut s, pairs)?;
    // The result has to resolve: a role pointing at a key since removed is caught here.
    scheme::colors(&s).with_context(|| format!("scheme {name} would not resolve"))?;
    let _lock = ctx.mutating()?;
    let mut txn = ctx.txn("scheme");
    txn.push(WriteFile::new(loc, render(&s)?, 0o644));
    txn.run()?;
    if active(ctx).as_ref() == Some(name) {
        // Applying rebuilds the catalogue, the scheme being newer than it.
        let preset = theme::default_preset(&ctx.sys, &LocalToml::read(&ctx.sys)?)?;
        return apply(ctx, preset, Wallpaper::Carry, None, false);
    }
    write_index(ctx)
}

fn rm(ctx: &Ctx, name: &SchemeName) -> Result<ExitCode> {
    let (loc, _) = read_user(ctx, name)?;
    if active(ctx).as_ref() == Some(name) {
        return Err(hinted(format!("{name} is the scheme in use"), "switch first: othala theme set scheme <other>"));
    }
    // Shipped presets name shipped schemes only, so the user's are the ones to check.
    let mut users = Vec::new();
    for preset in preset::names(&ctx.sys)? {
        if preset::read(&ctx.sys, &preset)?.overrides.get("scheme").and_then(|v| v.as_str()) == Some(name.as_str()) {
            users.push(preset.to_string());
        }
    }
    if !users.is_empty() {
        return Err(hinted(
            format!("{name} is used by preset {}", users.join(", ")),
            "remove those first: othala preset rm <name>",
        ));
    }
    let _lock = ctx.mutating()?;
    let mut txn = ctx.txn("scheme");
    txn.push(Remove { loc, prune_up_to: None });
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("removed scheme {name}");
    }
    write_index(ctx)
}

/// Shipped schemes and the user's together; `*` marks the one in use.
fn list(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let active = active(ctx);
    let mut rows = Vec::new();
    for (name, user) in theme::scheme_names(&ctx.sys)? {
        let s = theme::read_scheme(&ctx.sys, &theme::scheme_loc(&ctx.sys, &name)?)?;
        rows.push((active.as_ref() == Some(&name), user, name, s));
    }
    let mut out = std::io::stdout().lock();
    if json {
        let doc: Vec<_> = rows
            .iter()
            .map(|(active, user, name, s)| {
                json!({
                    "scheme": name,
                    "name": s.name,
                    "variant": s.variant(),
                    "description": s.description,
                    "active": active,
                    "user": user,
                })
            })
            .collect();
        writeln!(out, "{}", serde_json::to_string_pretty(&doc)?)?;
        return Ok(ExitCode::SUCCESS);
    }
    for (active, user, name, s) in rows {
        let marker = if active { "* " } else { "  " };
        writeln!(out, "{marker}{name:<20} {:<8} {}", if user { "user" } else { "shipped" }, s.variant())?;
    }
    Ok(ExitCode::SUCCESS)
}
