//! User presets (config repo SPECS.md §9): the look of this machine, saved under a name in
//! `~/.config/othala/presets/<name>.toml` and applied again in one go. A
//! user preset holds a shipped preset as its base, local.toml's `[overrides]`, the wallpaper set with
//! `othala theme wallpaper`, and each monitor's pick under split. It names
//! files on this machine, so it lives in the machine's configuration, not in
//! the checkout.

use std::collections::BTreeMap;
use std::path::PathBuf;

use anyhow::{Context, Result};
use serde_json::{Map, Value};
use toml_edit::{DocumentMut, Item, Table, value};

use super::local_toml::{self, LocalToml};
use super::model::Mode;
use super::{default_preset, read_state, wallpaper_override};
use crate::error::hinted;
use crate::names::PresetName;
use crate::sys::fs::ambient_file;
use crate::sys::{Kind, Loc, Root, Sys};

const HEADER: &str = "# othala preset (config repo SPECS.md §9), written by \"othala preset save\".\n";

#[derive(Clone, Debug, PartialEq)]
pub struct Preset {
    /// The shipped preset it builds on.
    pub base: PresetName,
    /// The wallpaper set with `othala theme wallpaper`; the base's own when
    /// there is none.
    pub wallpaper: Option<PathBuf>,
    /// Each monitor's pick, under split.
    pub screens: BTreeMap<String, String>,
    pub overrides: Map<String, Value>,
}

pub fn dir() -> Result<Loc> {
    Ok(Loc::new(Root::Config, "presets")?)
}

pub fn loc(name: &PresetName) -> Result<Loc> {
    Ok(Loc::new(Root::Config, &format!("presets/{name}.toml"))?)
}

/// Every preset, sorted. A file whose name is not a valid preset name is not
/// a preset.
pub fn names(sys: &Sys) -> Result<Vec<PresetName>> {
    Ok(sys
        .fs
        .list(&dir()?)?
        .into_iter()
        .filter_map(|n| n.strip_suffix(".toml").and_then(|s| PresetName::try_from(s).ok()))
        .collect())
}

pub fn read(sys: &Sys, name: &PresetName) -> Result<Preset> {
    let loc = loc(name)?;
    let text = sys
        .fs
        .read_string(&loc)?
        .ok_or_else(|| hinted(format!("no preset named {name}"), "try: othala preset list"))?;
    Preset::parse(&text).with_context(|| format!("{} is not a preset", sys.fs.abs(&loc).display()))
}

/// The look as it is now.
pub fn capture(sys: &Sys) -> Result<Preset> {
    let local = LocalToml::read(sys)?;
    let screens =
        read_state(sys).map(|s| s.wallpaper).filter(|w| w.mode == Mode::Split).map(|w| w.screens).unwrap_or_default();
    let overrides = match local.overrides() {
        Value::Object(m) => m,
        _ => Map::new(),
    };
    Ok(Preset { base: default_preset(sys, &local)?, wallpaper: wallpaper_override(sys), screens, overrides })
}

fn missing(path: &str) -> bool {
    !matches!(ambient_file(PathBuf::from(path).as_path()), Ok(Some((_, m))) if m.kind == Kind::File)
}

impl Preset {
    pub fn parse(text: &str) -> Result<Self> {
        let t = LocalToml::parse(text)?;
        let base = t.preset().context("it names no preset")?;
        let wallpaper = t.doc.get("wallpaper").and_then(Item::as_str).map(PathBuf::from);
        let screens = t
            .doc
            .get("screens")
            .and_then(Item::as_table_like)
            .map(|s| s.iter().filter_map(|(k, v)| Some((k.to_owned(), v.as_str()?.to_owned()))).collect())
            .unwrap_or_default();
        let overrides = match t.overrides() {
            Value::Object(m) => m,
            _ => Map::new(),
        };
        Ok(Self { base: PresetName::try_from(base)?, wallpaper, screens, overrides })
    }

    pub fn render(&self) -> String {
        let mut doc = DocumentMut::new();
        doc["preset"] = value(self.base.as_str());
        if let Some(w) = &self.wallpaper {
            doc["wallpaper"] = value(w.display().to_string());
        }
        if !self.screens.is_empty() {
            let mut t = Table::new();
            for (k, v) in &self.screens {
                t[k.as_str()] = value(v.as_str());
            }
            t.decor_mut().set_prefix("\n");
            doc["screens"] = Item::Table(t);
        }
        HEADER.to_owned() + &doc.to_string() + &local_toml::sections(&self.overrides)
    }

    /// Drop the pictures no longer on this machine, so the base's own
    /// wallpaper stands in for them; what was dropped, as warnings.
    pub fn prune(&mut self) -> Vec<String> {
        let mut gone = Vec::new();
        if let Some(w) = self.wallpaper.take_if(|w| missing(&w.display().to_string())) {
            gone.push(format!("the wallpaper {} is gone; using the base's own", w.display()));
        }
        self.screens.retain(|screen, path| {
            let keep = !missing(path);
            if !keep {
                gone.push(format!("the wallpaper {path} for {screen} is gone"));
            }
            keep
        });
        gone
    }
}
