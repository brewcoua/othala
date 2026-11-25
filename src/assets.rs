//! Wallpapers and fonts (config repo SPECS.md §5).
//!
//! A wallpaper is a KDE wallpaper package, so System Settings lists it
//! (docs/cli.md#assets): `<id>/metadata.json` and `<id>/contents/images/<W>x<H>.<ext>`.
//!
//! Every theme a machine can switch to has to be installed before the
//! Appearance page opens, because switching provisions nothing: no download, no
//! spinner, no install step (docs/cli.md#assets). That makes this the one
//! place allowed to reach the network, and it does so only from
//! `assets fetch` and `wallpaper add` and `tag`.

use anyhow::{Context, Result};
use image::ImageReader;
use indexmap::IndexMap;
use serde::Deserialize;
use serde_json::json;

use std::io::Cursor;
use std::time::Duration;

use crate::error::{hinted, user};
use crate::names::is_valid;
use crate::sys::net;
use crate::sys::{Cmd, Kind, Loc, Root, Sys};
use crate::theme::model::{Manifest, WallpaperMeta};
use crate::theme::{self, read_json, thumbs};
use crate::txn::op::Op;
use crate::txn::ops::fs::{Move, WriteFile};
use crate::txn::ops::net::{Fetch, Local, local};

/// The manifest records the extension in `source_url`, because a wallhaven
/// id says nothing about whether the file is a png or a jpg.
fn ext(url: &str) -> &str {
    url.rsplit_once('.').map_or("", |(_, e)| e)
}

/// The manifest's ids, or the named ones after checking they exist.
pub fn ids(manifest: &Manifest, named: &[String]) -> Result<Vec<String>> {
    if named.is_empty() {
        return Ok(manifest.keys().cloned().collect());
    }
    for id in named {
        if !manifest.contains_key(id) {
            return Err(user(format!("no wallpaper {id} in assets/wallpapers.json")));
        }
    }
    Ok(named.to_vec())
}

/// Where a wallpaper is, and whether it matches its entry. A file that is
/// present but does not match is never silently replaced.
pub fn state(sys: &Sys, id: &str, meta: &WallpaperMeta) -> Result<Local> {
    match theme::wallpaper_file(sys, id)? {
        None => Ok(Local::Missing),
        Some(loc) => local(sys, &loc, &meta.sha256),
    }
}

/// `<W>x<H>.<ext>`, the name Plasma reads an image's size from.
pub fn image_name(bytes: &[u8], ext: &str) -> Result<String> {
    let (w, h) = ImageReader::new(Cursor::new(bytes)).with_guessed_format()?.into_dimensions()?;
    Ok(format!("{w}x{h}.{ext}"))
}

/// What System Settings calls it: the entry's `name`, else its first tags, else the id.
fn title(id: &str, meta: &WallpaperMeta) -> String {
    if let Some(name) = &meta.name {
        return name.clone();
    }
    let tags: Vec<String> = meta
        .tags
        .iter()
        .take(2)
        .map(|t| {
            t.split(' ')
                .map(|w| {
                    let mut c = w.chars();
                    c.next().map_or_else(String::new, |f| f.to_uppercase().chain(c).collect())
                })
                .collect::<Vec<_>>()
                .join(" ")
        })
        .collect();
    if tags.is_empty() { id.to_owned() } else { tags.join(", ") }
}

/// The package's `metadata.json`.
fn metadata(id: &str, meta: &WallpaperMeta) -> Result<String> {
    let mut plugin = json!({"Id": id, "Name": title(id, meta)});
    if !meta.attribution.is_empty() {
        plugin["Authors"] = json!([{"Name": meta.attribution}]);
    }
    let mut text = serde_json::to_string_pretty(&json!({"KPlugin": plugin}))?;
    text.push('\n');
    Ok(text)
}

fn package(id: &str) -> Result<Loc> {
    theme::wallpaper_package(id).with_context(|| format!("{id} is not a directory name"))
}

pub fn fetch_op(id: &str, meta: &WallpaperMeta) -> Result<Fetch> {
    Ok(Fetch {
        id: id.to_owned(),
        url: meta.source_url.clone(),
        dest: package(id)?,
        ext: ext(&meta.source_url).to_owned(),
        metadata: metadata(id, meta)?,
        sha256: meta.sha256.clone(),
        bytes: meta.bytes,
    })
}

/// A wallpaper already in hand as a package: what `wallpaper add` installs.
pub fn package_ops(id: &str, meta: &WallpaperMeta, bytes: Vec<u8>) -> Result<Vec<Op>> {
    let dir = package(id)?;
    let image = dir.join(&format!("contents/images/{}", image_name(&bytes, ext(&meta.source_url))?))?;
    Ok(vec![
        WriteFile::new(dir.join("metadata.json")?, metadata(id, meta)?, 0o644).into(),
        WriteFile::new(image, bytes, 0o644).into(),
    ])
}

/// A wallpaper from before packages: the first `<id>.*` file in the old directory.
fn legacy_file(sys: &Sys, id: &str) -> Result<Option<Loc>> {
    let dir = theme::legacy_wallpaper_dir()?;
    let prefix = format!("{id}.");
    for n in sys.fs.list(&dir)? {
        let loc = dir.join(&n)?;
        if n.starts_with(&prefix) && sys.fs.stat(&loc)?.is_some_and(|m| m.kind == Kind::File) {
            return Ok(Some(loc));
        }
    }
    Ok(None)
}

/// What `assets fetch` does, and how many wallpapers are already there.
#[derive(Debug)]
pub struct FetchPlan {
    pub ops: Vec<Op>,
    pub present: usize,
    pub fetched: usize,
    pub moved: usize,
}

/// A wallpaper missing from its package is moved in from the old directory when the file there
/// matches its entry, and downloaded otherwise. A corrupt package image stops everything before
/// anything is fetched: repairing it is a decision about whether the file or the manifest is
/// right (config repo SPECS.md §5.1).
pub fn plan_fetch(sys: &Sys, manifest: &Manifest, ids: &[String]) -> Result<FetchPlan> {
    let mut plan = FetchPlan { ops: Vec::new(), present: 0, fetched: 0, moved: 0 };
    for id in ids {
        let meta = &manifest[id.as_str()];
        match state(sys, id, meta)? {
            Local::Ok => plan.present += 1,
            Local::Corrupt => {
                return Err(user(format!(
                    "{id}: the local file does not match its checksum; delete it and fetch again, or fix the manifest"
                )));
            }
            Local::Missing => {
                let old = match legacy_file(sys, id)? {
                    Some(old) if local(sys, &old, &meta.sha256)? == Local::Ok => Some(old),
                    _ => None,
                };
                if let Some(old) = old {
                    let bytes = sys.fs.read(&old)?.with_context(|| format!("{id}: {} is gone", sys.show(&old)))?;
                    let ext = old.file_name().and_then(|n| n.rsplit_once('.')).map_or("", |(_, e)| e);
                    let dir = package(id)?;
                    let to = dir.join(&format!("contents/images/{}", image_name(&bytes, ext)?))?;
                    plan.ops.push(Move { from: old, to }.into());
                    plan.ops.push(WriteFile::new(dir.join("metadata.json")?, metadata(id, meta)?, 0o644).into());
                    plan.moved += 1;
                } else {
                    plan.ops.push(fetch_op(id, meta)?.into());
                    plan.fetched += 1;
                }
            }
        }
    }
    Ok(plan)
}

/// Files left in the old wallpaper directory that the manifest does not describe, plus
/// thumbnails of wallpapers that are no longer installed. Packages are not listed: the
/// directory they live in is System Settings' too, and holds the user's own.
pub fn orphans(sys: &Sys, manifest: &Manifest) -> Result<Vec<Loc>> {
    let mut out = Vec::new();
    let dir = theme::legacy_wallpaper_dir()?;
    for name in sys.fs.list(&dir)? {
        let loc = dir.join(&name)?;
        if sys.fs.lstat(&loc)?.is_none_or(|m| m.kind != Kind::File) {
            continue;
        }
        let id = name.rsplit_once('.').map_or(name.as_str(), |(stem, _)| stem);
        if !manifest.contains_key(id) {
            out.push(loc);
        }
    }
    let thumbs = Loc::root_of(Root::Cache).join("thumbs")?;
    for name in sys.fs.list(&thumbs)? {
        let Some(id) = name.strip_suffix(".png") else { continue };
        let loc = thumbs::loc(id)?;
        if sys.fs.lstat(&loc)?.is_none_or(|m| m.kind != Kind::File) {
            continue;
        }
        if theme::wallpaper_file(sys, id)?.is_none() {
            out.push(loc);
        }
    }
    Ok(out)
}

// --- adding ----------------------------------------------------------------

/// A wallpaper about to be added: what `wallpaper add` records.
#[derive(Debug, PartialEq, Eq)]
pub struct Source {
    pub id: String,
    /// The image itself, which is what the manifest's `source_url` names.
    pub url: String,
    pub attribution: String,
    pub tags: Vec<String>,
}

const API_TIMEOUT: Duration = Duration::from_secs(30);
/// Far above anything in the collection, and below what a thumbnail is made from.
pub const MAX_IMAGE: u64 = 128 << 20;
const IMAGE_EXTS: [&str; 4] = ["png", "jpg", "jpeg", "webp"];

/// The wallhaven id in a page link (`wallhaven.cc/w/<id>`, `whvn.cc/<id>`)
/// or a full-size image link (`w.wallhaven.cc/full/xx/wallhaven-<id>.png`).
pub fn wallhaven_id(url: &str) -> Option<String> {
    let rest = url.strip_prefix("https://").or_else(|| url.strip_prefix("http://")).unwrap_or(url);
    let rest = rest.strip_prefix("www.").unwrap_or(rest);
    let (host, path) = rest.split_once('/')?;
    let path = path.split(['?', '#']).next().unwrap_or_default();
    let id = match host {
        "wallhaven.cc" => path.strip_prefix("w/")?.split('/').next()?,
        "whvn.cc" => path.split('/').next()?,
        "w.wallhaven.cc" => path.rsplit('/').next()?.strip_prefix("wallhaven-")?.split('.').next()?,
        _ => return None,
    };
    (!id.is_empty() && id.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit())).then(|| id.to_owned())
}

/// What wallhaven's API says about a wallpaper: where the image is, and
/// its tags.
fn parse_wallhaven(id: &str, body: &[u8]) -> Result<Source> {
    #[derive(Deserialize)]
    struct Tag {
        name: String,
    }
    #[derive(Deserialize)]
    struct Data {
        path: String,
        #[serde(default)]
        tags: Vec<Tag>,
    }
    #[derive(Deserialize)]
    struct Answer {
        data: Data,
    }
    let a: Answer = serde_json::from_slice(body)
        .with_context(|| format!("wallhaven's answer for {id} is not the expected JSON"))?;
    Ok(Source {
        id: format!("wallhaven-{id}"),
        url: a.data.path,
        attribution: format!("wallhaven.cc/w/{id}"),
        tags: a.data.tags.into_iter().map(|t| t.name.to_lowercase()).collect(),
    })
}

/// Ask wallhaven about one of its wallpapers.
pub fn wallhaven(id: &str) -> Result<Source> {
    let url = format!("https://wallhaven.cc/api/v1/w/{id}");
    let body = net::get(&url, 1 << 20, API_TIMEOUT).with_context(|| format!("could not ask wallhaven about {id}"))?;
    parse_wallhaven(id, &body)
}

/// Any other image: its id is the file name, made into a valid one.
fn direct(url: &str) -> Result<Source> {
    let name = url.rsplit('/').next().unwrap_or_default();
    let (stem, ext) = name.rsplit_once('.').unwrap_or((name, ""));
    if url.contains(['?', '#']) || !IMAGE_EXTS.contains(&ext.to_ascii_lowercase().as_str()) {
        return Err(hinted(
            format!("{url} is not a direct link to an image"),
            "give a URL ending in .png, .jpg or .webp, or a wallhaven page",
        ));
    }
    let id: String = stem
        .to_ascii_lowercase()
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '_' { c } else { '-' })
        .collect::<String>()
        .trim_matches('-')
        .chars()
        .take(64)
        .collect();
    if !is_valid(&id) {
        return Err(hinted(format!("no usable id in {url}"), "name it with --id"));
    }
    let attribution = url.strip_prefix("https://").unwrap_or(url).to_owned();
    Ok(Source { id, url: url.to_owned(), attribution, tags: Vec::new() })
}

/// Where the image behind `url` is, and what to record it as.
pub fn source(url: &str) -> Result<Source> {
    match wallhaven_id(url) {
        Some(id) => wallhaven(&id),
        None => direct(url),
    }
}

/// The manifest as it is kept: sorted by id, two-space indented.
pub fn manifest_text(manifest: &Manifest) -> Result<String> {
    let mut m = manifest.clone();
    m.sort_keys();
    let mut text = serde_json::to_string_pretty(&m)?;
    text.push('\n');
    Ok(text)
}

// --- fonts -----------------------------------------------------------------

/// One entry of `assets/fonts.json`.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FontMeta {
    pub source: String,
    pub package: String,
    pub used_for: String,
}

pub fn read_fonts(sys: &Sys) -> Result<IndexMap<String, FontMeta>> {
    let loc = theme::fonts_loc()?;
    let v = read_json(sys, &loc)?.with_context(|| format!("{} is missing", sys.show(&loc)))?;
    serde_json::from_value(v).with_context(|| format!("{} is not a font manifest", sys.show(&loc)))
}

/// The font families no installed font provides, with what to install;
/// `None` when there is no fontconfig to ask.
///
/// Fonts are installed as packages, not fetched. What this checks is the
/// thing that actually breaks a theme: whether fontconfig can see the family
/// a theme names, rather than whether a package is recorded as present.
pub fn missing_fonts(sys: &Sys) -> Result<Option<Vec<(String, FontMeta)>>> {
    if !sys.run.has("fc-list") {
        return Ok(None);
    }
    let mut out = Vec::new();
    for (family, f) in read_fonts(sys)? {
        let found = sys.run.run(&Cmd::new("fc-list").args(["-q", &family])).is_ok_and(|o| o.ok());
        if !found {
            out.push((family, f));
        }
    }
    Ok(Some(out))
}

/// [`missing_fonts`], logged; `false` when a family is missing.
pub fn check_fonts(sys: &Sys) -> Result<bool> {
    let Some(missing) = missing_fonts(sys)? else {
        tracing::warn!("fontconfig is not installed; cannot tell whether the themes' fonts are available");
        return Ok(true);
    };
    for (family, f) in &missing {
        tracing::warn!("font {family} is missing; install {} ({})", f.package, f.source);
    }
    if missing.is_empty() {
        tracing::info!("fonts: every family the themes name is installed");
    }
    Ok(missing.is_empty())
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::sys::fs::{sha256, sha256_hex};
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;
    use serde_json::json;

    fn manifest(s: &Sandbox) -> Manifest {
        let sum = sha256_hex(&sha256(b"png"));
        s.put(
            &s.repo().join("assets/wallpapers.json"),
            &format!(
                r#"{{"w-a": {{"source_url": "https://x/w-a.png", "sha256": "{sum}", "bytes": 3}},
                    "w-b": {{"source_url": "https://x/w-b.jpg", "sha256": "{sum}", "bytes": 3}}}}"#
            ),
        );
        theme::read_manifest(&s.sys).unwrap()
    }

    /// A wallpaper in its package, or in the old directory.
    fn wp(s: &Sandbox, name: &str, content: &str) {
        let (id, ext) = name.rsplit_once('.').unwrap();
        s.put(&s.home().join(format!(".local/share/wallpapers/{id}/contents/images/1x1.{ext}")), content);
    }

    fn old(s: &Sandbox, name: &str, content: &str) {
        s.put(&s.home().join(".local/share/othala/wallpapers").join(name), content);
    }

    pub(crate) fn png(w: u32, h: u32) -> Vec<u8> {
        let mut out = Vec::new();
        image::RgbImage::new(w, h).write_to(&mut Cursor::new(&mut out), image::ImageFormat::Png).unwrap();
        out
    }

    fn entry(bytes: &[u8], url: &str) -> WallpaperMeta {
        WallpaperMeta {
            source_url: url.into(),
            sha256: sha256_hex(&sha256(bytes)),
            bytes: bytes.len() as u64,
            themes: Vec::new(),
            attribution: "wallhaven.cc/w/x".into(),
            tags: vec!["digital art".into(), "sunset".into(), "sea".into()],
            name: None,
        }
    }

    fn run(s: &Sandbox, ops: Vec<Op>) -> Result<()> {
        let ctx = s.ctx("assets");
        let mut txn = ctx.txn("assets");
        txn.extend(ops);
        txn.run().map(drop)
    }

    #[test]
    fn fetches_only_what_is_missing() {
        let s = Sandbox::new();
        let m = manifest(&s);
        wp(&s, "w-a.png", "png");
        let plan = plan_fetch(&s.sys, &m, &ids(&m, &[]).unwrap()).unwrap();
        assert_eq!((plan.present, plan.fetched, plan.moved), (1, 1, 0));
        let [Op::Fetch(f)] = &plan.ops[..] else { panic!("{:?}", plan.ops) };
        assert_eq!(f.dest.rel_str(), ".local/share/wallpapers/w-b");
    }

    #[test]
    fn a_corrupt_file_stops_the_fetch() {
        let s = Sandbox::new();
        let m = manifest(&s);
        wp(&s, "w-b.jpg", "gif");
        let e = plan_fetch(&s.sys, &m, &ids(&m, &[]).unwrap()).unwrap_err();
        assert!(e.to_string().starts_with("w-b: the local file does not match"));
    }

    #[test]
    fn unknown_ids_are_refused() {
        let s = Sandbox::new();
        let m = manifest(&s);
        let e = ids(&m, &["nope".into()]).unwrap_err();
        assert_eq!(e.to_string(), "no wallpaper nope in assets/wallpapers.json");
    }

    #[test]
    fn orphans_are_unknown_wallpapers_and_stale_thumbnails() {
        let s = Sandbox::new();
        let m = manifest(&s);
        wp(&s, "w-a.png", "png");
        old(&s, "stray.jpg", "x");
        old(&s, "w-a.png", "png");
        s.put(&s.home().join(".cache/othala/thumbs/w-a.png"), "t");
        s.put(&s.home().join(".cache/othala/thumbs/w-b.png"), "t");
        let got: Vec<String> = orphans(&s.sys, &m).unwrap().iter().map(|l| l.rel_str().to_owned()).collect();
        assert_eq!(got, ["wallpapers/stray.jpg", "thumbs/w-b.png"]);
    }

    #[test]
    fn a_package_has_metadata_and_a_sized_image() {
        let s = Sandbox::new();
        let bytes = png(3, 2);
        let mut meta = entry(&bytes, "https://x/w-a.png");
        let ops = package_ops("w-a", &meta, bytes.clone()).unwrap();
        run(&s, ops).unwrap();
        let pkg = s.home().join(".local/share/wallpapers/w-a");
        assert_eq!(
            s.sys.fs.read(&package("w-a").unwrap().join("contents/images/3x2.png").unwrap()).unwrap(),
            Some(bytes)
        );
        let v: serde_json::Value = serde_json::from_str(&s.read(&pkg.join("metadata.json")).unwrap()).unwrap();
        assert_eq!(
            v,
            json!({"KPlugin": {"Id": "w-a", "Name": "Digital Art, Sunset", "Authors": [{"Name": "wallhaven.cc/w/x"}]}})
        );
        assert_eq!(title("w-a", &WallpaperMeta { tags: Vec::new(), ..meta.clone() }), "w-a");
        meta.name = Some("Dusk".into());
        assert_eq!(title("w-a", &meta), "Dusk");
    }

    #[test]
    fn a_fetch_downloads_into_the_package() {
        let s = Sandbox::new();
        let bytes = png(4, 1);
        crate::sys::net::fake::serve("https://fetch.test/w-a.png", &bytes);
        let plan = FetchPlan {
            ops: vec![fetch_op("w-a", &entry(&bytes, "https://fetch.test/w-a.png")).unwrap().into()],
            present: 0,
            fetched: 1,
            moved: 0,
        };
        run(&s, plan.ops).unwrap();
        let pkg = s.home().join(".local/share/wallpapers/w-a");
        assert!(pkg.join("contents/images/4x1.png").is_file());
        assert!(pkg.join("metadata.json").is_file());
        assert!(!pkg.join("contents/images/download.png").exists());
    }

    #[test]
    fn a_checksum_mismatch_fails_and_leaves_nothing() {
        let s = Sandbox::new();
        let wanted = png(4, 1);
        let mut served = wanted.clone();
        *served.last_mut().unwrap() ^= 1;
        crate::sys::net::fake::serve("https://mismatch.test/w-a.png", &served);
        let plan = FetchPlan {
            ops: vec![fetch_op("w-a", &entry(&wanted, "https://mismatch.test/w-a.png")).unwrap().into()],
            present: 0,
            fetched: 1,
            moved: 0,
        };
        let e = run(&s, plan.ops).unwrap_err();
        assert!(format!("{e:#}").contains("checksum mismatch"), "{e:#}");
        assert!(!s.home().join(".local/share/wallpapers").exists());
    }

    #[test]
    fn an_old_file_moves_into_its_package_once() {
        let s = Sandbox::new();
        let bytes = png(5, 3);
        let m: Manifest = [("w-a".to_owned(), entry(&bytes, "https://x/w-a.png"))].into_iter().collect();
        let old = Loc::new(Root::Data, "wallpapers").unwrap();
        s.sys.fs.create_dir_all(&old, 0o755).unwrap();
        s.sys.fs.write_atomic(&old.join("w-a.png").unwrap(), &bytes, 0o644).unwrap();
        let plan = plan_fetch(&s.sys, &m, &["w-a".to_owned()]).unwrap();
        assert_eq!((plan.fetched, plan.moved), (0, 1));
        run(&s, plan.ops).unwrap();
        let pkg = s.home().join(".local/share/wallpapers/w-a");
        assert_eq!(
            s.sys.fs.read(&package("w-a").unwrap().join("contents/images/5x3.png").unwrap()).unwrap(),
            Some(bytes)
        );
        assert!(pkg.join("metadata.json").is_file());
        assert!(!s.home().join(".local/share/othala/wallpapers/w-a.png").exists());
        let again = plan_fetch(&s.sys, &m, &["w-a".to_owned()]).unwrap();
        assert_eq!((again.present, again.ops.len()), (1, 0));
    }

    #[test]
    fn an_old_file_that_does_not_match_is_downloaded_over() {
        let s = Sandbox::new();
        let m: Manifest = [("w-a".to_owned(), entry(&png(5, 3), "https://x/w-a.png"))].into_iter().collect();
        old(&s, "w-a.png", "gif");
        let plan = plan_fetch(&s.sys, &m, &["w-a".to_owned()]).unwrap();
        assert_eq!((plan.fetched, plan.moved), (1, 0));
    }

    #[test]
    fn wallhaven_links_of_every_kind() {
        for url in [
            "https://wallhaven.cc/w/1qkod1",
            "wallhaven.cc/w/1qkod1?q=x",
            "https://whvn.cc/1qkod1",
            "https://w.wallhaven.cc/full/1q/wallhaven-1qkod1.png",
        ] {
            assert_eq!(wallhaven_id(url).as_deref(), Some("1qkod1"), "{url}");
        }
        assert_eq!(wallhaven_id("https://example.com/w/1qkod1.png"), None);
        assert_eq!(wallhaven_id("https://wallhaven.cc/search?q=x"), None);
    }

    #[test]
    fn wallhaven_answers_give_the_image_and_tags() {
        let body = br##"{"data": {"id": "1qkod1", "path": "https://w.wallhaven.cc/full/1q/wallhaven-1qkod1.png",
            "colors": ["#000000"], "tags": [{"id": 1, "name": "Digital Art"}, {"id": 2, "name": "sunset"}]}}"##;
        assert_eq!(
            parse_wallhaven("1qkod1", body).unwrap(),
            Source {
                id: "wallhaven-1qkod1".into(),
                url: "https://w.wallhaven.cc/full/1q/wallhaven-1qkod1.png".into(),
                attribution: "wallhaven.cc/w/1qkod1".into(),
                tags: vec!["digital art".into(), "sunset".into()],
            }
        );
        assert!(parse_wallhaven("x", b"{\"error\": \"Nothing here\"}").is_err());
    }

    #[test]
    fn direct_links_are_named_after_the_file() {
        let s = direct("https://example.com/art/Night Sky (2).JPG").unwrap();
        assert_eq!(s.id, "night-sky--2");
        assert_eq!(s.attribution, "example.com/art/Night Sky (2).JPG");
        assert!(direct("https://example.com/image?id=3").is_err());
        assert!(direct("https://example.com/page.html").is_err());
    }

    #[test]
    fn the_manifest_round_trips_byte_for_byte() {
        let s = Sandbox::new();
        let text = "{\n  \"a\": {\n    \"source_url\": \"https://x/a.png\",\n    \"sha256\": \"00\",\n    \"bytes\": 1,\n    \"themes\": [],\n    \"attribution\": \"x\"\n  }\n}\n";
        s.put(&s.repo().join("assets/wallpapers.json"), text);
        assert_eq!(manifest_text(&theme::read_manifest(&s.sys).unwrap()).unwrap(), text);
    }

    #[test]
    fn missing_fonts_are_named_with_their_package() {
        let s = Sandbox::new();
        s.put(
            &s.repo().join("assets/fonts.json"),
            r#"{"Inter": {"source": "pacman", "package": "inter-font", "used_for": "ui"}}"#,
        );
        assert!(check_fonts(&s.sys).unwrap());
        s.fake.on("fc-list -q Inter", FakeRunner::fail(1, ""));
        assert!(!check_fonts(&s.sys).unwrap());
    }
}
