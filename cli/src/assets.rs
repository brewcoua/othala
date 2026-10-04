//! Wallpapers and fonts (SPECS.md §5).
//!
//! Every theme a machine can switch to has to be installed before the
//! switcher opens, because switching provisions nothing: no download, no
//! spinner, no install step (SPECS.md §1, §4.5). That makes this the one
//! place allowed to reach the network, and it does so only from
//! `assets fetch` and `wallpaper add` and `tag`.

use anyhow::{Context, Result};
use indexmap::IndexMap;
use serde::Deserialize;

use std::time::Duration;

use crate::error::{hinted, user};
use crate::names::is_valid;
use crate::sys::net;
use crate::sys::{Cmd, Kind, Loc, Root, Sys};
use crate::theme::model::{Manifest, WallpaperMeta};
use crate::theme::{self, read_json, thumbs};
use crate::txn::ops::net::{Fetch, Local, local};

pub fn wallpaper_dir() -> Loc {
    Loc::root_of(Root::Data).join("wallpapers").unwrap_or_else(|_| Loc::root_of(Root::Data))
}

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

pub fn fetch_op(id: &str, meta: &WallpaperMeta) -> Result<Fetch> {
    let name = format!("{id}.{}", ext(&meta.source_url));
    Ok(Fetch {
        id: id.to_owned(),
        url: meta.source_url.clone(),
        dest: wallpaper_dir().join(&name).with_context(|| format!("{id}: {name} is not a file name"))?,
        sha256: meta.sha256.clone(),
        bytes: meta.bytes,
    })
}

/// What `assets fetch` does: the downloads, and how many are already there.
/// A corrupt file stops it before anything is fetched: repairing it is a
/// decision about whether the file or the manifest is right (SPECS.md §5.1).
pub fn plan_fetch(sys: &Sys, manifest: &Manifest, ids: &[String]) -> Result<(Vec<Fetch>, usize)> {
    let mut ops = Vec::new();
    let mut present = 0;
    for id in ids {
        let meta = &manifest[id.as_str()];
        match state(sys, id, meta)? {
            Local::Ok => present += 1,
            Local::Corrupt => {
                return Err(user(format!(
                    "{id}: the local file does not match its checksum; delete it and fetch again, or fix the manifest"
                )));
            }
            Local::Missing => ops.push(fetch_op(id, meta)?),
        }
    }
    Ok((ops, present))
}

/// Everything under the wallpaper directory that the manifest does not
/// describe, plus thumbnails of wallpapers that are no longer installed.
pub fn orphans(sys: &Sys, manifest: &Manifest) -> Result<Vec<Loc>> {
    let mut out = Vec::new();
    let dir = wallpaper_dir();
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
    let loc = Loc::new(Root::Repo, "assets/fonts.json")?;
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
mod tests {
    use super::*;
    use crate::sys::fs::{sha256, sha256_hex};
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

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

    fn wp(s: &Sandbox, name: &str, content: &str) {
        s.put(&s.home().join(".local/share/othala/wallpapers").join(name), content);
    }

    #[test]
    fn fetches_only_what_is_missing() {
        let s = Sandbox::new();
        let m = manifest(&s);
        wp(&s, "w-a.png", "png");
        let (ops, present) = plan_fetch(&s.sys, &m, &ids(&m, &[]).unwrap()).unwrap();
        assert_eq!(present, 1);
        assert_eq!(ops.len(), 1);
        assert_eq!(ops[0].dest.rel_str(), "wallpapers/w-b.jpg");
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
        wp(&s, "stray.jpg", "x");
        s.put(&s.home().join(".cache/othala/thumbs/w-a.png"), "t");
        s.put(&s.home().join(".cache/othala/thumbs/w-b.png"), "t");
        let got: Vec<String> = orphans(&s.sys, &m).unwrap().iter().map(|l| l.rel_str().to_owned()).collect();
        assert_eq!(got, ["wallpapers/stray.jpg", "thumbs/w-b.png"]);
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
