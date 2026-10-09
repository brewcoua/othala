//! A preset, its scheme, its wallpaper and the overrides, resolved into the
//! state every emitter renders from (config repo SPECS.md §3.4).

use std::collections::BTreeMap;
use std::path::Path;

use anyhow::{Context, Result, anyhow, bail};
use serde_json::{Map, Value};

use super::model::{Colors, Fonts, PresetSpec, ROLES, SCHEMA, Shape, State, Wallpaper, is_hex};
use super::stretch::Stretch;
use super::{matugen, read_manifest, read_scheme, read_shipped, scheme, scheme_loc, wallpaper_file};
use crate::error::hinted;
use crate::names::PresetName;
use crate::sys::fs::ambient_file;
use crate::sys::{Kind, Sys};
use crate::txn::ops::fs::WriteFile;

/// A resolved preset, the cache writes resolving it planned, and what it had
/// to say along the way. Warnings are returned rather than logged: the
/// catalogue resolves every preset and keeps quiet about all but failures.
pub struct Resolved {
    pub state: State,
    /// `[overrides.stretch]`, checked, for the apply that cuts the pieces.
    pub stretch: Stretch,
    pub cache: Vec<WriteFile>,
    pub warnings: Vec<String>,
}

/// jq's `*`: objects merge recursively, anything else is replaced; keys new
/// to `a` are appended.
pub fn deep_merge(a: &mut Value, b: &Value) {
    match (a, b) {
        (Value::Object(a), Value::Object(b)) => {
            for (k, v) in b {
                match a.get_mut(k) {
                    Some(slot) => deep_merge(slot, v),
                    None => {
                        a.insert(k.clone(), v.clone());
                    }
                }
            }
        }
        (a, b) => *a = b.clone(),
    }
}

/// The current time as the state file writes it.
pub fn now_utc() -> String {
    jiff::Timestamp::now().strftime("%Y-%m-%dT%H:%M:%SZ").to_string()
}

/// Resolve `name`. `forced` is a wallpaper file that replaces the preset's own
/// (`othala theme wallpaper <file>`); `overrides` is local.toml's
/// `[overrides]`.
pub fn resolve(sys: &Sys, name: &PresetName, forced: Option<&Path>, overrides: &Value) -> Result<Resolved> {
    let mut warnings = Vec::new();
    let mut cache = Vec::new();

    let mut merged =
        read_shipped(sys, name)?.ok_or_else(|| hinted(format!("no preset named {name}"), "try: othala preset list"))?;
    if !merged.is_object() {
        bail!("preset {name} is not a JSON object (config repo SPECS.md §3.1)");
    }
    let mut ov = overrides.clone();
    if let Value::Object(m) = &mut ov {
        m.shift_remove("colors");
        if m.shift_remove("layout").is_some() {
            warnings.push(
                "[overrides.layout] is ignored: the layout moved to the shell; run othala theme unset layout".into(),
            );
        }
    }
    deep_merge(&mut merged, &ov);
    let spec: PresetSpec = serde_json::from_value(merged)
        .with_context(|| format!("preset {name} does not follow config repo SPECS.md §3.1"))?;

    // The scheme.
    let scheme_name = spec.scheme.clone().ok_or_else(|| anyhow!("preset {name} names no scheme"))?;
    let sloc = scheme_loc(sys, &scheme_name)?;
    if !sys.fs.exists(&sloc)? {
        bail!(
            "preset {name} names scheme {scheme_name}, which is not in {}",
            sys.fs.root_path(sloc.root()).join("schemes").display()
        );
    }
    let invalid = || format!("scheme {} is invalid (config repo SPECS.md §3.2)", sys.fs.abs(&sloc).display());
    let sch = read_scheme(sys, &sloc).with_context(invalid)?;
    let variant = sch.variant().to_owned();
    let mut colors = scheme::colors(&sch).with_context(invalid)?;

    // The wallpaper.
    let mode = spec.wallpaper_mode.unwrap_or_default();
    let stretch =
        Stretch::parse(spec.stretch.as_ref()).with_context(|| format!("preset {name}: bad stretch override"))?;
    let mut wp = Wallpaper {
        id: spec.wallpaper.clone().filter(|w| !w.is_empty()),
        path: None,
        forced: false,
        mode,
        screens: BTreeMap::new(),
    };
    if let Some(f) = forced {
        let (canon, _) = ambient_file(f)?
            .filter(|(_, m)| m.kind == Kind::File)
            .ok_or_else(|| anyhow!("no such wallpaper: {}", f.display()))?;
        let stem = canon.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
        let stem = match stem.rfind('.') {
            Some(i) => stem[..i].to_owned(),
            None => stem,
        };
        wp = Wallpaper { id: Some(stem), path: Some(canon.display().to_string()), forced: true, ..wp };
    } else if let Some(id) = &wp.id {
        if !read_manifest(sys)?.contains_key(id) {
            bail!("preset {name} references wallpaper {id}, which is not in assets/wallpapers.json");
        }
        match wallpaper_file(sys, id)? {
            Some(loc) => wp.path = Some(sys.fs.abs(&loc).display().to_string()),
            None => warnings.push(format!(
                "wallpaper {id} is not installed under {}; colours still apply",
                sys.paths.data.join("wallpapers").display()
            )),
        }
    }

    let match_wallpaper = spec.match_wallpaper.unwrap_or(false);
    if match_wallpaper {
        let Some(path) = &wp.path else {
            bail!(
                "preset {name} matches colours to its wallpaper, but {} is not on this machine",
                wp.id.as_deref().unwrap_or("")
            );
        };
        let (derived, write) = matugen::colors(sys, Path::new(path), &variant)?;
        colors.extend(derived);
        cache.extend(write);
    }

    // Colour overrides come last, over matugen too.
    if let Some(Value::Object(c)) = overrides.get("colors") {
        merge_colors(&mut colors, c).with_context(|| format!("preset {name} resolved to invalid colours"))?;
    }

    let missing = || anyhow!("preset {name} is missing shape or fonts fields (config repo SPECS.md §3.1)");
    let (Some(shape), Some(fonts)) = (spec.shape, spec.fonts) else {
        return Err(missing());
    };
    let shape: Shape = serde_json::from_value(shape).map_err(|e| missing().context(e))?;
    let fonts: Fonts = serde_json::from_value(fonts).map_err(|e| missing().context(e))?;

    let state = State {
        schema: SCHEMA,
        preset: name.clone(),
        name: spec.name.unwrap_or_else(|| name.to_string()),
        scheme: scheme_name,
        variant,
        match_wallpaper,
        wallpaper: wp,
        colors,
        shape,
        fonts,
        applied_at: now_utc(),
    };
    Ok(Resolved { state, stretch, cache, warnings })
}

fn merge_colors(colors: &mut Colors, over: &Map<String, Value>) -> Result<()> {
    let mut bad = Vec::new();
    for (k, v) in over {
        if !ROLES.contains(&k.as_str()) {
            bail!("{k} is not a colour role (config repo SPECS.md §3.2)");
        }
        match v.as_str() {
            Some(s) if is_hex(s) => {
                colors.insert(k.clone(), s.to_owned());
            }
            _ => bad.push(k.as_str()),
        }
    }
    if !bad.is_empty() {
        bail!("resolved colours are not #rrggbb: {}", bad.join(", "));
    }
    Ok(())
}

/// Keep the previous timestamp when nothing else changed, so applying the
/// same preset twice leaves theme.json as it was.
pub fn keep_stamp(state: &mut State, prev: Option<&State>) {
    if let Some(p) = prev {
        let mut same = state.clone();
        same.applied_at.clone_from(&p.applied_at);
        if &same == p {
            *state = same;
        }
    }
}
