//! `othala wallpaper …`: the collection in assets/wallpapers.json, grown
//! from a URL, shrunk by id, and searched by colour and tag.

use std::io::Write;
use std::process::ExitCode;
use std::time::Duration;

use anyhow::{Context, Result};
use serde_json::Value;

use crate::assets::{self, Source};
use crate::cli::WallpaperCmd;
use crate::cmd::theme::write_index;
use crate::context::Ctx;
use crate::error::{hinted, user};
use crate::names::WallpaperId;
use crate::sys::fs::{sha256, sha256_hex};
use crate::sys::net;
use crate::theme::model::{Manifest, WallpaperMeta};
use crate::theme::{self, index, thumbs};
use crate::txn::op::Op;
use crate::txn::ops::fs::{Remove, WriteFile};

const DOWNLOAD_TIMEOUT: Duration = Duration::from_secs(120);

pub fn run(ctx: &Ctx, cmd: Option<WallpaperCmd>) -> Result<ExitCode> {
    let _span = tracing::info_span!("wallpaper").entered();
    match cmd.unwrap_or(WallpaperCmd::List { words: Vec::new(), json: false }) {
        WallpaperCmd::List { words, json } => list(ctx, &words, json),
        WallpaperCmd::Add { url, id } => add(ctx, &url, id),
        WallpaperCmd::Rm { ids } => rm(ctx, &ids),
        WallpaperCmd::Tag { ids } => tag(ctx, &ids),
    }
}

fn write_manifest(ctx: &Ctx, manifest: &Manifest, extra: Vec<Op>) -> Result<()> {
    let mut txn = ctx.txn("wallpaper");
    txn.push(WriteFile::new(theme::manifest_loc()?, assets::manifest_text(manifest)?, 0o644));
    txn.extend(extra);
    txn.run()?;
    Ok(())
}

/// Download, check it is an image, record it, install it, and rebuild the
/// catalogue so `>wallpaper` offers it at once.
fn add(ctx: &Ctx, url: &str, id: Option<WallpaperId>) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let mut manifest = theme::read_manifest(sys)?;
    let Source { id: found, url: image, attribution, tags } = assets::source(url)?;
    let id = id.map_or(found, String::from);
    if manifest.contains_key(&id) {
        return Err(hinted(format!("{id} is already in assets/wallpapers.json"), "name it otherwise with --id"));
    }
    if ctx.dry_run {
        tracing::info!("would add {id} from {image}");
        return Ok(ExitCode::SUCCESS);
    }
    let _lock = ctx.mutating()?;
    tracing::info!("downloading {image}");
    let bytes = net::get(&image, assets::MAX_IMAGE, DOWNLOAD_TIMEOUT)?;
    thumbs::render(&bytes).with_context(|| format!("{image} is not an image othala can read"))?;
    let meta = WallpaperMeta {
        source_url: image,
        sha256: sha256_hex(&sha256(&bytes)),
        bytes: bytes.len() as u64,
        themes: Vec::new(),
        attribution,
        tags,
        name: None,
    };
    let ops = assets::package_ops(&id, &meta, bytes)?;
    manifest.insert(id.clone(), meta);
    write_manifest(ctx, &manifest, ops)?;
    tracing::info!("added {id} to assets/wallpapers.json; commit it to keep it");
    write_index(ctx)
}

/// A wallpaper a preset names, or the one on screen, stays: removing it
/// would leave a preset that no longer resolves, or a desktop pointing at a
/// file that is gone.
fn rm(ctx: &Ctx, ids: &[WallpaperId]) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let mut manifest = theme::read_manifest(sys)?;
    let current = theme::read_state(sys).and_then(|s| s.wallpaper.id);
    let mut ops = Vec::new();
    for id in ids {
        let id = id.as_str();
        let meta = manifest.get(id).ok_or_else(|| user(format!("no wallpaper {id} in assets/wallpapers.json")))?;
        if !meta.themes.is_empty() {
            return Err(user(format!(
                "{id} is the wallpaper of {}; point the preset at another first",
                meta.themes.join(", ")
            )));
        }
        if current.as_deref() == Some(id) {
            return Err(user(format!("{id} is the current wallpaper; pick another first")));
        }
        if let Some(loc) = theme::wallpaper_file(sys, id)? {
            // The image goes last: it prunes the package's emptied directories.
            ops.push(Remove { loc: theme::wallpaper_package(id)?.join("metadata.json")?, prune_up_to: None }.into());
            ops.push(Remove { loc, prune_up_to: Some(theme::wallpaper_dir()?) }.into());
        }
        ops.push(Remove { loc: thumbs::loc(id)?, prune_up_to: None }.into());
        manifest.shift_remove(id);
    }
    let _lock = ctx.mutating()?;
    write_manifest(ctx, &manifest, ops)?;
    if !ctx.dry_run {
        tracing::info!("removed {}; commit assets/wallpapers.json to keep it that way", ids.len());
    }
    write_index(ctx)
}

/// wallhaven's tags, for wallpapers recorded before they were kept, or to
/// catch up with tags added since.
fn tag(ctx: &Ctx, ids: &[WallpaperId]) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let mut manifest = theme::read_manifest(sys)?;
    let named: Vec<String> = ids.iter().map(|i| i.as_str().to_owned()).collect();
    let mut changed = 0;
    for id in assets::ids(&manifest, &named)? {
        let Some(wh) = id.strip_prefix("wallhaven-") else {
            if !named.is_empty() {
                tracing::warn!("{id}: not from wallhaven, so there are no tags to fetch");
            }
            continue;
        };
        let tags = match assets::wallhaven(wh) {
            Ok(s) => s.tags,
            Err(e) => {
                tracing::warn!("{id}: {e:#}");
                continue;
            }
        };
        tracing::info!("{id}: {}", if tags.is_empty() { "no tags".to_owned() } else { tags.join(", ") });
        let meta = manifest.get_mut(&id).context("listed above")?;
        if meta.tags != tags {
            meta.tags = tags;
            changed += 1;
        }
    }
    if changed == 0 {
        tracing::info!("no tags changed");
        return Ok(ExitCode::SUCCESS);
    }
    let _lock = ctx.mutating()?;
    write_manifest(ctx, &manifest, Vec::new())?;
    if !ctx.dry_run {
        tracing::info!("{changed} wallpaper(s) retagged; commit assets/wallpapers.json to keep it");
    }
    write_index(ctx)
}

/// What a word is searched against: the id, the tags and the colour names.
/// A word matches the start of one of theirs, so `red` finds "red leaves"
/// and not "colored".
fn matches(w: &Value, words: &[String]) -> bool {
    let strings = |k: &str| w.get(k).and_then(Value::as_array).into_iter().flatten().filter_map(Value::as_str);
    let hay = std::iter::once(w.get("id").and_then(Value::as_str).unwrap_or_default())
        .chain(strings("tags"))
        .chain(strings("color_names"))
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    let theirs: Vec<&str> = hay.split(|c: char| !c.is_alphanumeric()).filter(|s| !s.is_empty()).collect();
    words.iter().all(|word| theirs.iter().any(|t| t.starts_with(&word.to_lowercase())))
}

/// From the catalogue, which holds the colours; rebuilt first when stale.
fn list(ctx: &Ctx, words: &[String], json: bool) -> Result<ExitCode> {
    let sys = &ctx.sys;
    if index::stale(sys)? && !ctx.dry_run {
        write_index(ctx)?;
    }
    let catalogue = theme::read_json(sys, &theme::index_loc()?)?.context("no catalogue; run othala theme index")?;
    let rows: Vec<&Value> = catalogue
        .get("wallpapers")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter(|w| matches(w, words))
        .collect();
    let mut out = std::io::stdout().lock();
    if json {
        writeln!(out, "{}", serde_json::to_string_pretty(&rows)?)?;
        return Ok(ExitCode::SUCCESS);
    }
    let joined = |w: &Value, k: &str| {
        w.get(k)
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter_map(Value::as_str)
            .collect::<Vec<_>>()
            .join(", ")
    };
    for w in &rows {
        let id = w.get("id").and_then(Value::as_str).unwrap_or_default();
        writeln!(out, "{id:<20} {:<32} {}", joined(w, "color_names"), joined(w, "tags"))?;
    }
    if rows.is_empty() && !words.is_empty() {
        return Err(user(format!("no wallpaper matches {}", words.join(" "))));
    }
    Ok(ExitCode::SUCCESS)
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use crate::testing::Sandbox;

    fn setup(s: &Sandbox) {
        s.put(
            &s.repo().join("assets/wallpapers.json"),
            r#"{"w-a": {"source_url": "https://x/w-a.png", "sha256": "00", "bytes": 3, "themes": ["dusk"], "attribution": ""},
                "w-b": {"source_url": "https://x/w-b.jpg", "sha256": "00", "bytes": 3, "themes": [], "attribution": "", "tags": ["sea"]},
                "w-c": {"source_url": "https://x/w-c.jpg", "sha256": "00", "bytes": 3, "themes": [], "attribution": ""}}"#,
        );
        for f in ["w-a.png", "w-b.jpg", "w-c.jpg"] {
            let (id, ext) = f.split_once('.').unwrap();
            let pkg = s.home().join(".local/share/wallpapers").join(id);
            s.put(&pkg.join("metadata.json"), "{}");
            s.put(&pkg.join(format!("contents/images/1x1.{ext}")), "x");
        }
        s.put(&s.home().join(".cache/othala/thumbs/w-b.png"), "t");
    }

    fn id(s: &str) -> WallpaperId {
        WallpaperId::try_from(s).unwrap_or_else(|e| panic!("{e}"))
    }

    #[test]
    fn rm_drops_the_entry_the_file_and_the_thumbnail() {
        let s = Sandbox::new();
        setup(&s);
        rm(&s.ctx("wallpaper"), &[id("w-b")]).unwrap_or_else(|e| panic!("{e:#}"));
        let m = theme::read_manifest(&s.sys).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(m.keys().collect::<Vec<_>>(), ["w-a", "w-c"]);
        assert!(!s.home().join(".local/share/wallpapers/w-b").exists(), "the whole package goes");
        assert!(s.home().join(".local/share/wallpapers/w-a").exists());
        assert!(!s.home().join(".cache/othala/thumbs/w-b.png").exists());
        assert!(s.home().join(".local/state/othala/themes.json").exists(), "the catalogue is rebuilt");
    }

    #[test]
    fn rm_keeps_what_a_preset_or_the_screen_uses() {
        let s = Sandbox::new();
        setup(&s);
        let e = rm(&s.ctx("wallpaper"), &[id("w-a")]).unwrap_err();
        assert_eq!(e.to_string(), "w-a is the wallpaper of dusk; point the preset at another first");
        let colors: serde_json::Map<_, _> =
            crate::theme::model::ROLES.iter().map(|r| ((*r).to_owned(), json!("#000000"))).collect();
        let state = json!({
            "preset": "dusk", "name": "Dusk", "scheme": "dusk", "variant": "dark", "match_wallpaper": false,
            "wallpaper": {"id": "w-c", "path": null, "override": false},
            "colors": colors,
            "shape": {"radius": 1, "gap": 1, "border": 1, "blur": false, "opacity": 1.0},
            "fonts": {"ui": "a", "mono": "b", "size": 10.0},
        });
        s.put(&s.home().join(".local/state/othala/theme.json"), &state.to_string());
        let e = rm(&s.ctx("wallpaper"), &[id("w-c")]).unwrap_err();
        assert_eq!(e.to_string(), "w-c is the current wallpaper; pick another first");
        assert_eq!(theme::read_manifest(&s.sys).unwrap_or_else(|e| panic!("{e}")).len(), 3);
    }

    #[test]
    fn words_match_the_id_tags_and_colours() {
        let w = json!({"id": "wallhaven-x", "tags": ["night sky"], "color_names": ["blue", "dark"]});
        for words in [&["blue", "dark"][..], &["Night"], &["wallhaven"], &[]] {
            let words: Vec<String> = words.iter().map(|w| (*w).to_owned()).collect();
            assert!(matches(&w, &words), "{words:?}");
        }
        assert!(!matches(&w, &["blue".into(), "red".into()]));
        assert!(!matches(&json!({"id": "x", "tags": ["colored pencils"]}), &["red".into()]));
    }
}
