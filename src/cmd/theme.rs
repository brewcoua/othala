//! `othala theme …` and `othala emit`.

use std::io::Write;
use std::path::PathBuf;
use std::process::ExitCode;

use anyhow::{Context, Result};
use serde_json::{Map, Value, json};

use crate::cli::ThemeCmd;
use crate::context::Ctx;
use crate::emit;
use crate::error::{hinted, user};
use crate::names::{EmitterName, ThemeName};
use crate::theme::apply::{self, Request, Wallpaper};
use crate::theme::local_toml::LocalToml;
use crate::theme::model::State;
use crate::theme::{self, check, index, overrides};
use crate::txn::op::Op;
use crate::txn::ops::reload::Reload;

pub fn run(ctx: &Ctx, cmd: Option<ThemeCmd>) -> Result<ExitCode> {
    let _span = tracing::info_span!("theme").entered();
    match cmd.unwrap_or(ThemeCmd::Show { json: false }) {
        ThemeCmd::List { json } => list(ctx, json),
        ThemeCmd::Show { json } => show(ctx, json),
        ThemeCmd::Use { name } => apply(ctx, name, Wallpaper::Own, None),
        ThemeCmd::Reapply => apply(ctx, default(ctx)?, Wallpaper::Carry, None),
        ThemeCmd::Wallpaper { path, screen } => wallpaper(ctx, path, screen),
        ThemeCmd::Set { pairs } => {
            let mut o = current_overrides(ctx)?;
            overrides::set(&mut o, &pairs)?;
            apply(ctx, default(ctx)?, Wallpaper::Carry, Some(o))
        }
        ThemeCmd::Unset { keys, all } => {
            let mut o = Map::new();
            if !all {
                o = current_overrides(ctx)?;
                overrides::unset(&mut o, &keys)?;
            }
            apply(ctx, default(ctx)?, Wallpaper::Carry, Some(o))
        }
        ThemeCmd::Index => write_index(ctx),
        ThemeCmd::Check => check(ctx),
    }
}

fn default(ctx: &Ctx) -> Result<ThemeName> {
    theme::default_theme(&ctx.sys, &LocalToml::read(&ctx.sys)?)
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
    apply(ctx, default(ctx)?, Wallpaper::Force { path, screen }, None)
}

pub fn apply(
    ctx: &Ctx,
    name: ThemeName,
    wallpaper: Wallpaper,
    overrides: Option<Map<String, Value>>,
) -> Result<ExitCode> {
    let _lock = ctx.mutating()?;
    let req = Request { theme: name, wallpaper, overrides };
    let plan = apply::plan(&ctx.sys, &req)?;
    let name = req.theme;
    for w in &plan.warnings {
        tracing::warn!("{w}");
    }
    let mut txn = ctx.txn("theme");
    txn.extend(plan.ops);
    txn.run()?;
    if ctx.dry_run {
        tracing::info!("would apply theme {name}");
    } else {
        tracing::info!("theme {name} applied");
    }
    Ok(ExitCode::SUCCESS)
}

pub fn write_index(ctx: &Ctx) -> Result<ExitCode> {
    let _lock = ctx.mutating()?;
    let overrides = LocalToml::read(&ctx.sys)?.overrides();
    let idx = index::build(&ctx.sys, &overrides)
        .with_context(|| format!("could not build {}", ctx.sys.show(&theme::index_loc())))?;
    let mut txn = ctx.txn("theme");
    txn.extend(idx.cache.into_iter().map(Op::from));
    txn.push(idx.file);
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("wrote {}", ctx.sys.show(&theme::index_loc()));
    }
    Ok(ExitCode::SUCCESS)
}

fn list(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let active = theme::active(sys);
    let mut rows = Vec::new();
    for name in theme::names(sys)? {
        let v = theme::read_json(sys, &theme::theme_loc(&name))?.unwrap_or(Value::Null);
        rows.push((name, v));
    }
    let mut out = std::io::stdout().lock();
    if json {
        let doc: Vec<Value> = rows
            .iter()
            .map(|(name, v)| {
                json!({
                    "theme": name,
                    "name": v.get("name"),
                    "scheme": v.get("scheme"),
                    "wallpaper": v.get("wallpaper"),
                    "match_wallpaper": v.get("match_wallpaper").and_then(Value::as_bool).unwrap_or(false),
                    "active": active.as_deref() == Some(name.as_str()),
                })
            })
            .collect();
        writeln!(out, "{}", serde_json::to_string_pretty(&doc)?)?;
        return Ok(ExitCode::SUCCESS);
    }
    for (name, v) in rows {
        let marker = if active.as_deref() == Some(name.as_str()) { "* " } else { "  " };
        let field = |k: &str| jq_str(v.get(k));
        let wallpaper = if v.get("match_wallpaper").is_some_and(truthy) {
            format!("{} (matched)", jq_interp(v.get("wallpaper")))
        } else {
            field("wallpaper")
        };
        writeln!(out, "{marker}{name:<12} {:<16} {:<16} {wallpaper}", field("name"), field("scheme"))?;
    }
    Ok(ExitCode::SUCCESS)
}

/// jq's truthiness: everything but `null` and `false`.
fn truthy(v: &Value) -> bool {
    !matches!(v, Value::Null | Value::Bool(false))
}

/// `jq -r '.k // "-"'`.
fn jq_str(v: Option<&Value>) -> String {
    match v.filter(|v| truthy(v)) {
        None => "-".into(),
        Some(v) => jq_interp(Some(v)),
    }
}

/// How jq writes a value inside a string or with `-r`.
fn jq_interp(v: Option<&Value>) -> String {
    match v {
        None | Some(Value::Null) => "null".into(),
        Some(Value::String(s)) => s.clone(),
        Some(v) => v.to_string(),
    }
}

fn show(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let loc = theme::state_loc();
    let Some(text) = sys.fs.read_string(&loc)? else {
        return Err(user("no theme is active; run othala theme use <name>"));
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
    writeln!(out, "theme:      {} ({})", s.name, s.theme)?;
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
        return Err(user(format!("{} problem(s) in themes, schemes or the wallpaper manifest", problems.len())));
    }
    tracing::info!("schemes, themes and the wallpaper manifest are consistent");
    Ok(ExitCode::SUCCESS)
}

/// `othala emit <app>`: one emitter against the active theme. With
/// `--stdout`, print what it would write instead; with `--stdin` as well,
/// render the state on stdin rather than the active one.
pub fn emit(ctx: &Ctx, app: &EmitterName, stdout: bool, stdin: bool) -> Result<ExitCode> {
    let _span = tracing::info_span!("emit").entered();
    let sys = &ctx.sys;
    let state: State = if stdin {
        serde_json::from_str(&std::io::read_to_string(std::io::stdin())?).context("stdin is not a theme state")?
    } else {
        let loc = theme::state_loc();
        let text = sys.fs.read_string(&loc)?.ok_or_else(|| {
            hinted("no theme is active, so there is nothing to render", "run othala theme use <name>")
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
