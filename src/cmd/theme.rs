//! `othala theme …` and `othala emit`.

use std::io::Write;
use std::path::PathBuf;
use std::process::ExitCode;

use anyhow::{Context, Result};
use serde_json::{Map, Value};

use crate::cli::ThemeCmd;
use crate::context::Ctx;
use crate::emit;
use crate::error::{hinted, user};
use crate::names::{EmitterName, PresetName};
use crate::theme::apply::{self, Request, Wallpaper};
use crate::theme::local_toml::LocalToml;
use crate::theme::model::State;
use crate::theme::{self, check, index, overrides};
use crate::txn::op::Op;
use crate::txn::ops::reload::Reload;

pub fn run(ctx: &Ctx, cmd: Option<ThemeCmd>) -> Result<ExitCode> {
    let _span = tracing::info_span!("theme").entered();
    match cmd.unwrap_or(ThemeCmd::Show { json: false }) {
        ThemeCmd::Show { json } => show(ctx, json),
        ThemeCmd::Reapply => apply(ctx, default(ctx)?, Wallpaper::Carry, None, false),
        ThemeCmd::Wallpaper { own: true, .. } => apply(ctx, default(ctx)?, Wallpaper::Own, None, false),
        ThemeCmd::Wallpaper { path, screen, .. } => wallpaper(ctx, path.context("a wallpaper path, or --own")?, screen),
        ThemeCmd::Set { pairs } => {
            let mut o = current_overrides(ctx)?;
            overrides::set(&mut o, &pairs)?;
            apply(ctx, default(ctx)?, Wallpaper::Carry, Some(o), false)
        }
        ThemeCmd::Unset { keys, all } => {
            let mut o = Map::new();
            if !all {
                o = current_overrides(ctx)?;
                overrides::unset(&mut o, &keys)?;
            }
            apply(ctx, default(ctx)?, Wallpaper::Carry, Some(o), false)
        }
        ThemeCmd::Index => write_index(ctx),
        ThemeCmd::Check => check(ctx),
    }
}

fn default(ctx: &Ctx) -> Result<PresetName> {
    theme::default_preset(&ctx.sys, &LocalToml::read(&ctx.sys)?)
}

fn current_overrides(ctx: &Ctx) -> Result<Map<String, Value>> {
    match LocalToml::read(&ctx.sys)?.overrides() {
        Value::Object(m) => Ok(m),
        _ => Ok(Map::new()),
    }
}

fn wallpaper(ctx: &Ctx, path: PathBuf, screen: Option<String>) -> Result<ExitCode> {
    // Relative to where the command was run, as the bash took it.
    let path = if path.is_absolute() { path } else { std::path::absolute(&path)? };
    apply(ctx, default(ctx)?, Wallpaper::Force { path, screen }, None, false)
}

pub fn apply(
    ctx: &Ctx,
    name: PresetName,
    wallpaper: Wallpaper,
    overrides: Option<Map<String, Value>>,
    pin: bool,
) -> Result<ExitCode> {
    let _lock = ctx.mutating()?;
    let req = Request { preset: name, wallpaper, overrides, pin };
    let plan = apply::plan(&ctx.sys, &req)?;
    let name = req.preset;
    for w in &plan.warnings {
        tracing::warn!("{w}");
    }
    let mut txn = ctx.txn("theme");
    txn.extend(plan.ops);
    txn.run()?;
    if ctx.dry_run {
        tracing::info!("would apply preset {name}");
    } else {
        tracing::info!("preset {name} applied");
    }
    Ok(ExitCode::SUCCESS)
}

pub fn write_index(ctx: &Ctx) -> Result<ExitCode> {
    let _lock = ctx.mutating()?;
    let overrides = LocalToml::read(&ctx.sys)?.overrides();
    let loc = theme::index_loc()?;
    let idx = index::build(&ctx.sys, &overrides).with_context(|| format!("could not build {}", ctx.sys.show(&loc)))?;
    let mut txn = ctx.txn("theme");
    txn.extend(idx.cache.into_iter().map(Op::from));
    txn.push(idx.file);
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("wrote {}", ctx.sys.show(&loc));
    }
    Ok(ExitCode::SUCCESS)
}

fn show(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let loc = theme::state_loc()?;
    let Some(text) = sys.fs.read_string(&loc)? else {
        return Err(user("no preset is active; run othala preset use <name>"));
    };
    let mut out = std::io::stdout().lock();
    if json {
        out.write_all(text.as_bytes())?;
        return Ok(ExitCode::SUCCESS);
    }
    let s: State =
        serde_json::from_str(&text).with_context(|| format!("{} is not a theme state", sys.fs.abs(&loc).display()))?;
    let matched = if s.match_wallpaper { " matched to wallpaper" } else { "" };
    let wallpaper = s.wallpaper.path.as_deref().or(s.wallpaper.id.as_deref()).unwrap_or("none");
    let sh = &s.shape;
    let colours: Vec<String> =
        s.colors.iter().filter(|(k, _)| !k.starts_with("ansi")).map(|(k, v)| format!("{k}={v}")).collect();
    writeln!(out, "preset:    {} ({})", s.name, s.preset)?;
    writeln!(out, "scheme:    {} [{}]{matched}", s.scheme, s.variant)?;
    writeln!(out, "wallpaper: {wallpaper}")?;
    writeln!(
        out,
        "shape:     radius {} gap {} border {} blur {} opacity {}",
        sh.radius, sh.gap, sh.border, sh.blur, sh.opacity
    )?;
    writeln!(out, "fonts:     {} / {} {}", s.fonts.ui, s.fonts.mono, s.fonts.size)?;
    writeln!(out, "applied:   {}", s.applied_at)?;
    writeln!(out, "colours:   {}", colours.join(" "))?;
    Ok(ExitCode::SUCCESS)
}

fn check(ctx: &Ctx) -> Result<ExitCode> {
    let problems = check::check(&ctx.sys)?;
    for p in &problems {
        tracing::error!("{p}");
    }
    if !problems.is_empty() {
        return Err(user(format!("{} problem(s) in presets, schemes or the wallpaper manifest", problems.len())));
    }
    tracing::info!("schemes, presets and the wallpaper manifest are consistent");
    Ok(ExitCode::SUCCESS)
}

/// `othala emit <app>`: one emitter against the current look. With
/// `--stdout`, print what it would write instead; with `--stdin` as well,
/// render the state on stdin rather than the current one.
pub fn emit(ctx: &Ctx, app: &EmitterName, stdout: bool, stdin: bool) -> Result<ExitCode> {
    let _span = tracing::info_span!("emit").entered();
    let sys = &ctx.sys;
    let state: State = if stdin {
        serde_json::from_str(&std::io::read_to_string(std::io::stdin())?).context("stdin is not a theme state")?
    } else {
        let loc = theme::state_loc()?;
        let text = sys.fs.read_string(&loc)?.ok_or_else(|| {
            hinted("no preset is active, so there is nothing to render", "run othala preset use <name>")
        })?;
        serde_json::from_str(&text).with_context(|| format!("{} is not a theme state", sys.fs.abs(&loc).display()))?
    };
    let e = emit::find(sys, app)?;
    let rendered = emit::render(sys, &e, &state)?;
    if stdout {
        let mut out = std::io::stdout().lock();
        let many = rendered.files.len() > 1;
        for (i, f) in rendered.files.iter().enumerate() {
            if many {
                let sep = if i == 0 { "" } else { "\n" };
                writeln!(out, "{sep}==> {} <==", sys.fs.abs(&f.loc).display())?;
            }
            out.write_all(&f.content)?;
        }
        return Ok(ExitCode::SUCCESS);
    }
    let _lock = ctx.mutating()?;
    let mut txn = ctx.txn("emit");
    txn.extend(rendered.files.into_iter().map(Op::from));
    txn.extend(rendered.hooks.into_iter().map(|h| Op::from(Reload::new(h))));
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("emitted {app}");
    }
    Ok(ExitCode::SUCCESS)
}
