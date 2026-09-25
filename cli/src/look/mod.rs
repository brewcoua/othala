//! The look engine (SPECS.md §3): resolve a look into
//! `~/.local/state/othala/look.json`, render every emitter against it, and
//! reload what is running.
//!
//! Resolution order (SPECS.md §3.4):
//!
//! ```text
//! looks/<name>/look.json
//!   → schemes/<scheme>.json, optionally overlaid with matugen
//!     → [overrides] in ~/.config/othala/local.toml
//!       → ~/.local/state/othala/look.json
//! ```

pub mod apply;
pub mod check;
pub mod index;
pub mod local_toml;
pub mod matugen;
pub mod model;
pub mod overrides;
pub mod resolve;
pub mod scheme;
pub mod thumbs;

use std::path::PathBuf;

use anyhow::{Context, Result};
use serde_json::Value;

use self::local_toml::LocalToml;
use self::model::{Manifest, Scheme};
use crate::error::hinted;
use crate::names::{LookName, SchemeName};
use crate::sys::{Kind, Loc, Root, Sys};

/// A constant relative path, valid by construction.
fn fixed(root: Root, rel: &str) -> Loc {
    Loc::new(root, rel).unwrap_or_else(|e| unreachable!("{rel}: {e}"))
}

pub fn state_loc() -> Loc {
    fixed(Root::State, "look.json")
}

pub fn index_loc() -> Loc {
    fixed(Root::State, "looks.json")
}

pub fn manifest_loc() -> Loc {
    fixed(Root::Repo, "assets/wallpapers.json")
}

pub fn look_loc(name: &LookName) -> Loc {
    fixed(Root::Repo, &format!("looks/{name}/look.json"))
}

pub fn scheme_loc(name: &SchemeName) -> Loc {
    fixed(Root::Repo, &format!("schemes/{name}.json"))
}

/// Every look in the repository, sorted: the directories under `looks/`
/// holding a `look.json`. A directory whose name is not a valid look name
/// is not a look.
pub fn names(sys: &Sys) -> Result<Vec<LookName>> {
    let dir = fixed(Root::Repo, "looks");
    let mut out = Vec::new();
    for n in sys.fs.list(&dir)? {
        let Ok(name) = LookName::try_from(n.as_str()) else {
            tracing::debug!("skipping looks/{n}: not a look name");
            continue;
        };
        if sys.fs.exists(&look_loc(&name))? {
            out.push(name);
        }
    }
    Ok(out)
}

/// Every scheme in the repository, sorted, as `(name, file)`.
pub fn scheme_names(sys: &Sys) -> Result<Vec<SchemeName>> {
    let dir = fixed(Root::Repo, "schemes");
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

pub fn read_scheme(sys: &Sys, loc: &Loc) -> Result<Scheme> {
    let v = read_json(sys, loc)?.with_context(|| format!("{} is missing", sys.fs.abs(loc).display()))?;
    serde_json::from_value(v).with_context(|| format!("{} is not a scheme", sys.fs.abs(loc).display()))
}

pub fn read_manifest(sys: &Sys) -> Result<Manifest> {
    let loc = manifest_loc();
    let v = read_json(sys, &loc)?.with_context(|| format!("{} is missing", sys.fs.abs(&loc).display()))?;
    serde_json::from_value(v).with_context(|| format!("{} is not a wallpaper manifest", sys.fs.abs(&loc).display()))
}

/// Where a wallpaper lives once assets have been fetched: the first
/// `<id>.*` under the data directory's `wallpapers/` that is a file.
pub fn wallpaper_file(sys: &Sys, id: &str) -> Result<Option<Loc>> {
    let dir = fixed(Root::Data, "wallpapers");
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

/// The state file as written, loosely: a damaged one must not stop a look
/// from being applied over it.
pub fn read_state_value(sys: &Sys) -> Option<Value> {
    read_json(sys, &state_loc()).ok().flatten()
}

/// The active look's name.
pub fn active(sys: &Sys) -> Option<String> {
    read_state_value(sys)?.get("look")?.as_str().map(str::to_owned)
}

/// The look to act on when none is named: the active one, else the
/// machine's default from local.toml.
pub fn default_look(sys: &Sys, local: &LocalToml) -> Result<LookName> {
    let name = active(sys)
        .or_else(|| local.look())
        .ok_or_else(|| hinted("no look is active and local.toml names none", "run othala look use <name>"))?;
    Ok(LookName::try_from(name)?)
}

/// A wallpaper set with `othala look wallpaper` is not part of the look, so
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
