//! The theme engine (config repo SPECS.md §3): resolve a preset into
//! `~/.local/state/othala/theme.json`, render every emitter against it, and
//! reload what is running.
//!
//! Resolution order (config repo SPECS.md §3.4):
//!
//! ```text
//! presets/defaults.json, under presets/<name>/preset.json
//!   → schemes/<scheme>.json (~/.config/othala/schemes/ first), optionally overlaid with matugen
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
use crate::names::{PresetName, SchemeName};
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

/// Where fetched wallpapers live: the directory System Settings lists packages from.
pub fn wallpaper_dir() -> Result<Loc> {
    Ok(Loc::new(Root::Home, ".local/share/wallpapers")?)
}

/// Where plain `<id>.<ext>` wallpapers were kept before they became packages.
pub fn legacy_wallpaper_dir() -> Result<Loc> {
    Ok(Loc::new(Root::Data, "wallpapers")?)
}

/// A wallpaper's KDE package directory, `<id>/` under [`wallpaper_dir`].
pub fn wallpaper_package(id: &str) -> Result<Loc> {
    Ok(wallpaper_dir()?.join(id)?)
}

pub fn shipped_loc(name: &PresetName) -> Result<Loc> {
    Ok(Loc::new(Root::Repo, &format!("presets/{name}/preset.json"))?)
}

pub fn defaults_loc() -> Result<Loc> {
    Ok(Loc::new(Root::Repo, "presets/defaults.json")?)
}

pub fn shipped_scheme_loc(name: &SchemeName) -> Result<Loc> {
    Ok(Loc::new(Root::Repo, &format!("schemes/{name}.json"))?)
}

pub fn user_scheme_dir() -> Result<Loc> {
    Ok(Loc::new(Root::Config, "schemes")?)
}

pub fn user_scheme_loc(name: &SchemeName) -> Result<Loc> {
    Ok(Loc::new(Root::Config, &format!("schemes/{name}.json"))?)
}

/// Where a scheme is read from: the user's own when there is one, else the
/// repository's (which is also where a missing one is looked for).
pub fn scheme_loc(sys: &Sys, name: &SchemeName) -> Result<Loc> {
    let user = user_scheme_loc(name)?;
    if sys.fs.exists(&user)? { Ok(user) } else { shipped_scheme_loc(name) }
}

/// Every shipped preset in the repository, sorted: the directories under
/// `presets/` holding a `preset.json`. A directory whose name is not a valid
/// preset name is not a preset.
pub fn shipped_names(sys: &Sys) -> Result<Vec<PresetName>> {
    let dir = Loc::new(Root::Repo, "presets")?;
    let mut out = Vec::new();
    for n in sys.fs.list(&dir)? {
        let Ok(name) = PresetName::try_from(n.as_str()) else {
            tracing::debug!("skipping presets/{n}: not a preset name");
            continue;
        };
        if sys.fs.exists(&shipped_loc(&name)?)? {
            out.push(name);
        }
    }
    Ok(out)
}

fn scheme_names_in(sys: &Sys, dir: &Loc) -> Result<Vec<SchemeName>> {
    Ok(sys
        .fs
        .list(dir)?
        .into_iter()
        .filter_map(|n| n.strip_suffix(".json").and_then(|s| SchemeName::try_from(s).ok()))
        .collect())
}

/// Every scheme in the repository, sorted.
pub fn shipped_scheme_names(sys: &Sys) -> Result<Vec<SchemeName>> {
    scheme_names_in(sys, &Loc::new(Root::Repo, "schemes")?)
}

/// Every scheme the user has made, sorted.
pub fn user_scheme_names(sys: &Sys) -> Result<Vec<SchemeName>> {
    scheme_names_in(sys, &user_scheme_dir()?)
}

/// Every scheme, shipped and the user's, sorted, with whether it is the
/// user's. A user file that reuses a shipped name stands in for it.
pub fn scheme_names(sys: &Sys) -> Result<Vec<(SchemeName, bool)>> {
    let mut all: std::collections::BTreeMap<SchemeName, bool> =
        shipped_scheme_names(sys)?.into_iter().map(|n| (n, false)).collect();
    all.extend(user_scheme_names(sys)?.into_iter().map(|n| (n, true)));
    Ok(all.into_iter().collect())
}

/// A JSON file from the repository. `None` when absent.
pub fn read_json(sys: &Sys, loc: &Loc) -> Result<Option<Value>> {
    let Some(text) = sys.fs.read_string(loc)? else { return Ok(None) };
    let v = serde_json::from_str(&text).with_context(|| format!("{} is not valid JSON", sys.fs.abs(loc).display()))?;
    Ok(Some(v))
}

/// A shipped preset file with `presets/defaults.json`, when there is one,
/// under it (config repo SPECS.md §3.1). `None` when the preset is absent.
pub fn read_shipped(sys: &Sys, name: &PresetName) -> Result<Option<Value>> {
    let Some(mut preset) = read_json(sys, &shipped_loc(name)?)? else { return Ok(None) };
    if let Some(mut merged) = read_json(sys, &defaults_loc()?)? {
        if !merged.is_object() {
            anyhow::bail!("presets/defaults.json is not a JSON object (config repo SPECS.md §3.1)");
        }
        resolve::deep_merge(&mut merged, &preset);
        preset = merged;
    }
    Ok(Some(preset))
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

/// Where a wallpaper lives once assets have been fetched: the image in its package.
pub fn wallpaper_file(sys: &Sys, id: &str) -> Result<Option<Loc>> {
    package_image(sys, &wallpaper_package(id)?)
}

/// The first file in a package's `contents/images/` (`<W>x<H>.<ext>`).
pub fn package_image(sys: &Sys, package: &Loc) -> Result<Option<Loc>> {
    let dir = package.join("contents/images")?;
    for n in sys.fs.list(&dir)? {
        let loc = dir.join(&n)?;
        if sys.fs.stat(&loc)?.is_some_and(|m| m.kind == Kind::File) {
            return Ok(Some(loc));
        }
    }
    Ok(None)
}

/// The state file as written, loosely: a damaged one must not stop a preset
/// from being applied over it.
pub fn read_state_value(sys: &Sys) -> Option<Value> {
    read_json(sys, &state_loc().ok()?).ok().flatten()
}

/// The state file as a [`State`]; `None` when absent or not one.
pub fn read_state(sys: &Sys) -> Option<State> {
    read_state_value(sys).and_then(|v| serde_json::from_value(v).ok())
}

/// The active base preset's name.
pub fn active(sys: &Sys) -> Option<String> {
    read_state_value(sys)?.get("preset")?.as_str().map(str::to_owned)
}

/// The preset to act on when none is named: the active one, else the
/// machine's default from local.toml.
pub fn default_preset(sys: &Sys, local: &LocalToml) -> Result<PresetName> {
    let name = active(sys)
        .or_else(|| local.preset())
        .ok_or_else(|| hinted("no preset is active and local.toml names none", "run othala preset use <name>"))?;
    Ok(PresetName::try_from(name)?)
}

/// A wallpaper set with `othala theme wallpaper` is not part of the preset, so
/// a reapply carries it over, or it would snap back.
pub fn wallpaper_override(sys: &Sys) -> Option<PathBuf> {
    let v = read_state_value(sys)?;
    let w = v.get("wallpaper")?;
    if w.get("override")?.as_bool() != Some(true) {
        return None;
    }
    w.get("path")?.as_str().filter(|p| !p.is_empty()).map(|p| PathBuf::from(current_path(sys, p)))
}

/// A wallpaper path from an older state file: one under [`legacy_wallpaper_dir`] that has since
/// moved into its package reads as the package's image. Any other path is returned as is.
pub fn current_path(sys: &Sys, path: &str) -> String {
    let moved = || -> Option<String> {
        let legacy = legacy_wallpaper_dir().ok()?;
        let name = std::path::Path::new(path).strip_prefix(sys.fs.abs(&legacy)).ok()?;
        if sys.fs.exists(&legacy.join(name.to_str()?).ok()?).ok()? {
            return None;
        }
        let id = name.file_stem()?.to_str()?;
        let image = wallpaper_file(sys, id).ok()??;
        Some(sys.fs.abs(&image).display().to_string())
    };
    moved().unwrap_or_else(|| path.to_owned())
}

#[cfg(test)]
mod tests;
