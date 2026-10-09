//! `othala theme check`: the data the theme engine reads is consistent. Every
//! scheme resolves, every theme names a scheme, a wallpaper and fonts that
//! exist, and the wallpaper manifest and the themes agree about each other.
//!
//! The scheme check calls the engine's own resolver, so it cannot drift
//! from what `othala theme use` accepts. Problems are collected, not
//! returned one at a time: CI wants the whole list.

use std::collections::BTreeSet;

use anyhow::{Context, Result};
use serde_json::Value;

use super::{manifest_loc, names, read_json, read_scheme, scheme, scheme_loc, scheme_names, theme_loc};
use crate::sys::{Loc, Root, Sys};

fn fonts_loc() -> Result<Loc> {
    Ok(Loc::new(Root::Repo, "assets/fonts.json")?)
}

fn has_all(v: &Value, key: &str, fields: &[&str]) -> bool {
    v.get(key).and_then(Value::as_object).is_some_and(|o| fields.iter().all(|f| o.contains_key(*f)))
}

/// The shape SPECS.md §3.1 asks of a theme file.
fn well_formed(v: &Value) -> bool {
    v.get("name").is_some_and(Value::is_string)
        && v.get("scheme").is_some_and(Value::is_string)
        && v.get("match_wallpaper").is_none_or(|m| m.is_boolean() || m.is_null())
        && has_all(v, "shape", &["radius", "gap", "border", "blur", "opacity"])
        && has_all(v, "fonts", &["ui", "mono", "size"])
        && has_all(v, "layout", &["bar"])
}

fn check_schemes(sys: &Sys, out: &mut Vec<String>) -> Result<()> {
    for name in scheme_names(sys)? {
        let loc = scheme_loc(&name);
        let raw = read_json(sys, &loc).ok().flatten();
        if !raw
            .as_ref()
            .and_then(|v| v.get("variant"))
            .and_then(Value::as_str)
            .is_some_and(|v| v == "dark" || v == "light")
        {
            out.push(format!("scheme {name}: variant must be \"dark\" or \"light\""));
        }
        if read_scheme(sys, &loc).and_then(|s| scheme::colors(&s)).is_err() {
            out.push(format!("scheme {name}: does not resolve"));
        }
    }
    Ok(())
}

fn check_themes(sys: &Sys, manifest: &Value, out: &mut Vec<String>) -> Result<()> {
    for name in names(sys)? {
        let Some(v) = read_json(sys, &theme_loc(&name)).ok().flatten().filter(well_formed) else {
            out.push(format!(
                "theme {name}: missing or malformed name, scheme, shape, fonts or layout (SPECS.md §3.1)"
            ));
            continue;
        };
        let scheme = v["scheme"].as_str().unwrap_or_default();
        let scheme_file = Loc::new(Root::Repo, &format!("schemes/{scheme}.json"));
        if !scheme_file.is_ok_and(|l| sys.fs.exists(&l).unwrap_or(false)) {
            out.push(format!("theme {name}: no scheme named {scheme}"));
        }

        let wallpaper = v.get("wallpaper").and_then(Value::as_str).filter(|w| !w.is_empty());
        if let Some(w) = wallpaper {
            match manifest.get(w) {
                None => out.push(format!("theme {name}: wallpaper {w} is not in assets/wallpapers.json")),
                Some(entry) => {
                    let listed = entry
                        .get("themes")
                        .and_then(Value::as_array)
                        .is_some_and(|l| l.iter().any(|x| x.as_str() == Some(name.as_str())));
                    if !listed {
                        out.push(format!("wallpaper {w}: does not list {name} in its themes[]"));
                    }
                }
            }
        }
        if v.get("match_wallpaper").and_then(Value::as_bool) == Some(true) && wallpaper.is_none() {
            out.push(format!("theme {name}: match_wallpaper is set but the theme names no wallpaper"));
        }
    }
    Ok(())
}

fn check_manifest(sys: &Sys, manifest: &Value, out: &mut Vec<String>) {
    let Some(entries) = manifest.as_object() else {
        out.push("assets/wallpapers.json: not a JSON object".into());
        return;
    };
    let sha = |v: &Value| {
        v.as_str().is_some_and(|s| s.len() == 64 && s.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')))
    };
    let bad: Vec<&str> = entries
        .iter()
        .filter(|(_, e)| {
            !(e.get("source_url").is_some_and(Value::is_string)
                && e.get("sha256").is_some_and(sha)
                && e.get("bytes").is_some_and(Value::is_number)
                && e.get("themes").is_some_and(Value::is_array)
                && e.get("attribution").is_some_and(Value::is_string))
        })
        .map(|(k, _)| k.as_str())
        .collect();
    if !bad.is_empty() {
        out.push(format!("assets/wallpapers.json: malformed entries: {}", bad.join(" ")));
    }
    for (id, e) in entries {
        for theme in e.get("themes").and_then(Value::as_array).into_iter().flatten().filter_map(Value::as_str) {
            if theme.is_empty() {
                continue;
            }
            let dir = Loc::new(Root::Repo, &format!("themes/{theme}"));
            if !dir.is_ok_and(|d| sys.fs.stat(&d).ok().flatten().is_some_and(|m| m.kind == crate::sys::Kind::Dir)) {
                out.push(format!("wallpaper {id}: lists theme {theme}, which does not exist"));
            }
        }
    }
}

/// A font a theme names but assets/fonts.json does not list is a theme that
/// renders in a fallback face on a fresh machine, with nothing to say why.
fn check_fonts(sys: &Sys, out: &mut Vec<String>) -> Result<()> {
    let loc = fonts_loc()?;
    let known = read_json(sys, &loc)?.with_context(|| format!("{} is missing", sys.show(&loc)))?;
    let mut used = BTreeSet::new();
    for name in names(sys)? {
        let Some(v) = read_json(sys, &theme_loc(&name)).ok().flatten() else { continue };
        for slot in ["ui", "mono"] {
            if let Some(font) = v.get("fonts").and_then(|f| f.get(slot)).and_then(Value::as_str) {
                used.insert((font.to_owned(), slot));
            }
        }
    }
    for (font, slot) in used {
        match known.get(&font).map(|k| k.get("used_for").and_then(Value::as_str).unwrap_or("null")) {
            None => out.push(format!("font {font}: not in assets/fonts.json")),
            Some(u) if u != slot => out.push(format!("font {font}: listed as {u}, used as {slot}")),
            Some(_) => {}
        }
    }
    Ok(())
}

/// Every problem found, in the order the bash check reported them.
pub fn check(sys: &Sys) -> Result<Vec<String>> {
    let mut out = Vec::new();
    let mloc = manifest_loc();
    let manifest = read_json(sys, &mloc)?.with_context(|| format!("{} is missing", sys.show(&mloc)))?;
    check_schemes(sys, &mut out)?;
    check_themes(sys, &manifest, &mut out)?;
    check_manifest(sys, &manifest, &mut out);
    check_fonts(sys, &mut out)?;
    Ok(out)
}
