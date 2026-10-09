//! The theme engine (config repo SPECS.md §3): resolve a theme into
//! `~/.local/state/othala/theme.json`, render every emitter against it, and
//! reload what is running.
//!
//! Resolution order (config repo SPECS.md §3.4):
//!
//! ```text
//! themes/defaults.json, under themes/<name>/theme.json
//!   → schemes/<scheme>.json, optionally overlaid with matugen
//!     → [overrides] in ~/.config/othala/local.toml
//!       → ~/.local/state/othala/theme.json
//! ```

pub mod apply;
pub mod check;
pub mod index;
pub mod local_toml;
pub mod matugen;
pub mod model;
pub mod overrides;
pub mod palette;
pub mod preset;
pub mod resolve;
pub mod scheme;
pub mod screens;
pub mod stretch;
pub mod thumbs;

use std::path::PathBuf;

use anyhow::{Context, Result};
use serde_json::Value;

use self::local_toml::LocalToml;
use self::model::{Manifest, Scheme, State};
use crate::error::hinted;
use crate::names::{SchemeName, ThemeName};
use crate::sys::{Kind, Loc, Root, Sys};

pub fn state_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "theme.json")?)
}

pub fn index_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "themes.json")?)
}

pub fn manifest_loc() -> Result<Loc> {
    Ok(Loc::new(Root::Repo, "assets/wallpapers.json")?)
}

pub fn fonts_loc() -> Result<Loc> {
    Ok(Loc::new(Root::Repo, "assets/fonts.json")?)
}

/// Where fetched wallpapers live.
pub fn wallpaper_dir() -> Result<Loc> {
    Ok(Loc::new(Root::Data, "wallpapers")?)
}

pub fn theme_loc(name: &ThemeName) -> Result<Loc> {
    Ok(Loc::new(Root::Repo, &format!("themes/{name}/theme.json"))?)
}

pub fn defaults_loc() -> Result<Loc> {
    Ok(Loc::new(Root::Repo, "themes/defaults.json")?)
}

pub fn scheme_loc(name: &SchemeName) -> Result<Loc> {
    Ok(Loc::new(Root::Repo, &format!("schemes/{name}.json"))?)
}

/// Every theme in the repository, sorted: the directories under `themes/`
/// holding a `theme.json`. A directory whose name is not a valid theme name
/// is not a theme.
pub fn names(sys: &Sys) -> Result<Vec<ThemeName>> {
    let dir = Loc::new(Root::Repo, "themes")?;
    let mut out = Vec::new();
    for n in sys.fs.list(&dir)? {
        let Ok(name) = ThemeName::try_from(n.as_str()) else {
            tracing::debug!("skipping themes/{n}: not a theme name");
            continue;
        };
        if sys.fs.exists(&theme_loc(&name)?)? {
            out.push(name);
        }
    }
    Ok(out)
}

/// Every scheme in the repository, sorted, as `(name, file)`.
pub fn scheme_names(sys: &Sys) -> Result<Vec<SchemeName>> {
    let dir = Loc::new(Root::Repo, "schemes")?;
    Ok(sys
        .fs
        .list(&dir)?
        .into_iter()
        .filter_map(|n| n.strip_suffix(".json").and_then(|s| SchemeName::try_from(s).ok()))
        .collect())
}

/// A JSON file from the repository. `None` when absent.
pub fn read_json(sys: &Sys, loc: &Loc) -> Result<Option<Value>> {
    let Some(text) = sys.fs.read_string(loc)? else { return Ok(None) };
    let v = serde_json::from_str(&text).with_context(|| format!("{} is not valid JSON", sys.fs.abs(loc).display()))?;
    Ok(Some(v))
}

/// A theme file with `themes/defaults.json`, when there is one, under it
/// (config repo SPECS.md §3.1). `None` when the theme is absent.
pub fn read_theme(sys: &Sys, name: &ThemeName) -> Result<Option<Value>> {
    let Some(mut theme) = read_json(sys, &theme_loc(name)?)? else { return Ok(None) };
    if let Some(mut merged) = read_json(sys, &defaults_loc()?)? {
        if !merged.is_object() {
            anyhow::bail!("themes/defaults.json is not a JSON object (config repo SPECS.md §3.1)");
        }
        resolve::deep_merge(&mut merged, &theme);
        theme = merged;
    }
    Ok(Some(theme))
}

pub fn read_scheme(sys: &Sys, loc: &Loc) -> Result<Scheme> {
    let v = read_json(sys, loc)?.with_context(|| format!("{} is missing", sys.fs.abs(loc).display()))?;
    serde_json::from_value(v).with_context(|| format!("{} is not a scheme", sys.fs.abs(loc).display()))
}

pub fn read_manifest(sys: &Sys) -> Result<Manifest> {
    let loc = manifest_loc()?;
    let v = read_json(sys, &loc)?.with_context(|| format!("{} is missing", sys.fs.abs(&loc).display()))?;
    serde_json::from_value(v).with_context(|| format!("{} is not a wallpaper manifest", sys.fs.abs(&loc).display()))
}

/// Where a wallpaper lives once assets have been fetched: the first
/// `<id>.*` under the data directory's `wallpapers/` that is a file.
pub fn wallpaper_file(sys: &Sys, id: &str) -> Result<Option<Loc>> {
    let dir = wallpaper_dir()?;
    let prefix = format!("{id}.");
    for n in sys.fs.list(&dir)? {
        if !n.starts_with(&prefix) {
            continue;
        }
        let loc = dir.join(&n)?;
        if sys.fs.stat(&loc)?.is_some_and(|m| m.kind == Kind::File) {
            return Ok(Some(loc));
        }
    }
    Ok(None)
}

/// The state file as written, loosely: a damaged one must not stop a theme
/// from being applied over it.
pub fn read_state_value(sys: &Sys) -> Option<Value> {
    read_json(sys, &state_loc().ok()?).ok().flatten()
}

/// The state file as a [`State`]; `None` when absent or not one.
pub fn read_state(sys: &Sys) -> Option<State> {
    read_state_value(sys).and_then(|v| serde_json::from_value(v).ok())
}

/// The active theme's name.
pub fn active(sys: &Sys) -> Option<String> {
    read_state_value(sys)?.get("theme")?.as_str().map(str::to_owned)
}

/// The theme to act on when none is named: the active one, else the
/// machine's default from local.toml.
pub fn default_theme(sys: &Sys, local: &LocalToml) -> Result<ThemeName> {
    let name = active(sys)
        .or_else(|| local.theme())
        .ok_or_else(|| hinted("no theme is active and local.toml names none", "run othala theme use <name>"))?;
    Ok(ThemeName::try_from(name)?)
}

/// A wallpaper set with `othala theme wallpaper` is not part of the theme, so
/// a reapply carries it over, or it would snap back.
pub fn wallpaper_override(sys: &Sys) -> Option<PathBuf> {
    let v = read_state_value(sys)?;
    let w = v.get("wallpaper")?;
    if w.get("override")?.as_bool() != Some(true) {
        return None;
    }
    w.get("path")?.as_str().filter(|p| !p.is_empty()).map(PathBuf::from)
}

#[cfg(test)]
mod tests;
