//! The switcher catalogue, `~/.local/state/othala/themes.json` (docs/cli.md#the-catalogue):
//! every shipped and user preset resolved as though it had been
//! applied, every scheme's colours, every wallpaper on this machine, and the
//! overrides in force.
//!
//! It exists because the shell may not run the theme engine. Resolving a preset
//! means reading the repository and possibly running matugen, which is the
//! CLI's job, so the CLI resolves all of them once into a file the shell
//! watches the way it watches theme.json. Hovering a card is then a binding,
//! not a subprocess.

use std::collections::BTreeMap;

use anyhow::Result;
use serde_json::{Value, json};

use super::model::{SCHEMA, State};
use super::resolve::{now_utc, resolve};
use super::{
    index_loc, local_toml, manifest_loc, read_manifest, read_scheme, scheme, scheme_loc, scheme_names, shipped_names,
    user_scheme_dir,
};
use super::{palette, preset, thumbs, wallpaper_dir, wallpaper_file};
use crate::sys::{Loc, Root, Sys};
use crate::txn::ops::fs::WriteFile;

/// The catalogue, and the cache writes (thumbnails, matugen) it relies on.
pub struct Index {
    pub file: WriteFile,
    pub cache: Vec<WriteFile>,
}

/// Thumbnails asked for more than once are made once.
#[derive(Default)]
struct Thumbs(BTreeMap<String, Option<String>>, Vec<WriteFile>);

impl Thumbs {
    fn get(&mut self, sys: &Sys, id: &str, src: &Loc) -> Option<String> {
        if let Some(t) = self.0.get(id) {
            return t.clone();
        }
        let t = thumbs::plan(sys, id, src).map(|(path, write)| {
            self.1.extend(write);
            path
        });
        self.0.insert(id.to_owned(), t.clone());
        t
    }

    /// The colours of a thumbnail `get` has made or found: from the write
    /// still to happen, or else from the file.
    fn palette(&self, sys: &Sys, id: &str) -> Option<palette::Palette> {
        let loc = thumbs::loc(id).ok()?;
        let bytes = match self.1.iter().find(|w| w.loc == loc) {
            Some(w) => w.content.clone(),
            None => sys.fs.read_capped(&loc, 16 << 20).ok()??,
        };
        palette::of(&bytes).inspect_err(|e| tracing::debug!("no palette for {id}: {e:#}")).ok()
    }
}

/// Resolve everything. A preset that does not resolve is listed as broken
/// rather than failing the build: one unusable preset must not cost the
/// switcher the others.
pub fn build(sys: &Sys, overrides: &Value) -> Result<Index> {
    let mut thumbs = Thumbs::default();
    let mut cache: Vec<WriteFile> = Vec::new();
    let mut presets = Vec::new();
    let mut broken = Vec::new();

    for name in shipped_names(sys)? {
        match resolve(sys, &name, None, overrides) {
            Ok(r) => {
                cache.extend(r.cache);
                let mut v = entry(sys, &mut thumbs, &r.state)?;
                if let Value::Object(m) = &mut v {
                    m.insert("shipped".into(), json!(true));
                }
                presets.push(v);
            }
            Err(e) => {
                let err = e.to_string();
                tracing::warn!("preset {name} is not usable: {err}");
                broken.push(json!({ "preset": name, "error": err, "shipped": true }));
            }
        }
    }

    // Each user preset as it would apply, so hovering one previews it too.
    for name in preset::names(sys)? {
        let resolved = preset::read(sys, &name).and_then(|mut p| {
            p.prune();
            resolve(sys, &p.base, p.wallpaper.as_deref(), &Value::Object(p.overrides))
        });
        match resolved {
            Ok(r) => {
                cache.extend(r.cache);
                let mut v = entry(sys, &mut thumbs, &r.state)?;
                if let Value::Object(m) = &mut v {
                    m.insert("preset".into(), json!(name));
                    m.insert("shipped".into(), json!(false));
                }
                presets.push(v);
            }
            Err(e) => {
                let err = format!("{e:#}");
                tracing::warn!("preset {name} is not usable: {err}");
                broken.push(json!({ "preset": name, "error": err, "shipped": false }));
            }
        }
    }

    let mut schemes = Vec::new();
    for (name, user) in scheme_names(sys)? {
        let resolved = read_scheme(sys, &scheme_loc(sys, &name)?)
            .and_then(|s| Ok((s.variant().to_owned(), scheme::colors(&s)?, s.palette)));
        if let Ok((variant, colors, palette)) = resolved {
            schemes.push(
                json!({ "scheme": name, "variant": variant, "user": user, "palette": palette, "colors": colors }),
            );
        } else {
            tracing::warn!("scheme {name} does not resolve; leaving it out of the catalogue");
        }
    }

    // Only wallpapers on this machine: the switcher offers nothing it
    // cannot apply at once (docs/cli.md#the-catalogue).
    let manifest = read_manifest(sys)?;
    let mut ids: Vec<&String> = manifest.keys().collect();
    ids.sort();
    let mut wallpapers = Vec::new();
    for id in ids {
        let Some(loc) = wallpaper_file(sys, id)? else { continue };
        let meta = &manifest[id];
        let thumb = thumbs.get(sys, id, &loc);
        let palette = thumb.as_ref().and_then(|_| thumbs.palette(sys, id)).unwrap_or_default();
        wallpapers.push(json!({
            "id": id,
            "path": sys.fs.abs(&loc).display().to_string(),
            "thumb": thumb,
            "themes": meta.themes,
            "attribution": meta.attribution,
            "tags": meta.tags,
            "colors": palette.colors,
            "color_names": palette.names,
        }));
    }

    let doc = json!({
        "schema": SCHEMA,
        "generated_at": now_utc(),
        "presets": presets,
        "schemes": schemes,
        "wallpapers": wallpapers,
        "broken": broken,
        "overrides": overrides,
    });
    let mut text = serde_json::to_string_pretty(&doc)?;
    text.push('\n');

    cache.extend(thumbs.1);
    let mut seen = std::collections::BTreeSet::new();
    cache.retain(|w| seen.insert(w.loc.clone()));
    Ok(Index { file: WriteFile::new(index_loc()?, text, 0o644), cache })
}

/// A resolved state as the catalogue lists it: without its stamp, and with
/// its wallpaper's thumbnail.
fn entry(sys: &Sys, thumbs: &mut Thumbs, state: &State) -> Result<Value> {
    let thumb = state.wallpaper.path.as_deref().and_then(|p| {
        let loc = sys.fs.locate(std::path::Path::new(p))?;
        let id = state.wallpaper.id.as_deref()?;
        thumbs.get(sys, id, &loc)
    });
    let mut v = serde_json::to_value(state)?;
    if let Value::Object(m) = &mut v {
        m.shift_remove("applied_at");
        m.shift_remove("schema");
        if let Some(Value::Object(w)) = m.get_mut("wallpaper") {
            w.insert("thumb".into(), thumb.map_or(Value::Null, Value::String));
        }
    }
    Ok(v)
}

/// The catalogue is derived data, rebuilt when anything it derives from is
/// newer. A stale one offers presets that no longer exist, which the switcher
/// can only find out by failing to apply one.
pub fn stale(sys: &Sys) -> Result<bool> {
    let Some(index) = sys.fs.stat(&index_loc()?)? else { return Ok(true) };
    let at = (index.mtime.secs, index.mtime.nanos);
    let sources = [
        Loc::new(Root::Repo, "presets")?,
        Loc::new(Root::Repo, "schemes")?,
        user_scheme_dir()?,
        manifest_loc()?,
        local_toml::loc()?,
        preset::dir()?,
        wallpaper_dir()?,
    ];
    for src in sources {
        let Some(m) = sys.fs.stat(&src)? else { continue };
        if (m.mtime.secs, m.mtime.nanos) > at {
            return Ok(true);
        }
        if m.kind == crate::sys::Kind::Dir {
            for (_, m) in sys.fs.walk(&src)? {
                if (m.mtime.secs, m.mtime.nanos) > at {
                    return Ok(true);
                }
            }
        }
    }
    Ok(false)
}
