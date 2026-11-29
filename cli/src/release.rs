//! `release` recipes: a binary downloaded from its publisher.
//!
//! [`plan`] does the small, safe work at plan time: resolving the version
//! and, for a signed manifest, downloading it and checking its signature, so
//! `--dry-run` shows the real version and checksum. The binary itself is only
//! downloaded when the planned [`ReleaseFetch`] runs; it is accepted only if
//! it hashes to the checksum verified here.
//!
//! The signature is checked by `gpg` run with a `GNUPGHOME` of its own, so the
//! user's keyring is never read or written. The key is imported there, must be
//! the pinned fingerprint, and the detached signature must be a valid
//! signature by that fingerprint (read from `--status-fd`).

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::Duration;

use anyhow::{Context, Result, anyhow, bail};
use serde_json::Value;

use crate::error::hinted;
use crate::module::{ManifestCheck, Module, Recipe, Verify, Version};
use crate::sys::archive::{Format, is_gz};
use crate::sys::net;
use crate::sys::path::check_rel;
use crate::sys::{Cmd, Loc, Root, Sys};
use crate::txn::Op;
use crate::txn::ops::fs::Symlink;
use crate::txn::ops::release::{ReleaseFetch, ReleasePrune};
use crate::ui::prompt::Prompter;

const TIMEOUT: Duration = Duration::from_secs(60);
const VERSION_CAP: u64 = 256;
const API_CAP: u64 = 4 << 20;
const MANIFEST_CAP: u64 = 1 << 20;
const KEY_CAP: u64 = 64 * 1024;

static TMP_COUNTER: AtomicU64 = AtomicU64::new(0);

/// A release recipe with its placeholders filled in for this machine.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Release {
    pub version: String,
    pub tag: String,
    pub platform: String,
    pub url: String,
    /// The asset's file name, which says whether it is an archive and what a
    /// checksum file calls it.
    pub asset: String,
    /// The sha256 GitHub records for the asset, when the release has one.
    pub digest: Option<String>,
    pub format: Option<Format>,
    /// A bare `.gz` of one binary, decompressed on download.
    pub gunzip: bool,
    pub dest: Loc,
    /// Each link, and the path inside `dest` it points at (empty: `dest`).
    pub links: Vec<(Loc, String)>,
}

/// The names a template may use.
struct Vars<'a> {
    version: &'a str,
    tag: &'a str,
    platform: &'a str,
}

impl Vars<'_> {
    fn fill(&self, s: &str) -> String {
        s.replace("{version}", self.version).replace("{tag}", self.tag).replace("{platform}", self.platform)
    }
}

impl Release {
    fn vars(&self) -> Vars<'_> {
        Vars { version: &self.version, tag: &self.tag, platform: &self.platform }
    }
}

fn placeholders(what: &str, s: &str, allowed: &[&str]) -> Result<()> {
    let mut rest = s;
    while let Some(open) = rest.find(['{', '}']) {
        let tail = &rest[open..];
        let Some(inner) = tail.strip_prefix('{').and_then(|t| t.split_once('}')) else {
            bail!("{what}: unbalanced brace in {s}");
        };
        if !allowed.contains(&inner.0) {
            bail!("{what}: {{{}}} is not a placeholder here; use {}", inner.0, braced(allowed));
        }
        rest = inner.1;
    }
    Ok(())
}

fn braced(names: &[&str]) -> String {
    names.iter().map(|n| format!("{{{n}}}")).collect::<Vec<_>>().join(", ")
}

const NAMES: [&str; 3] = ["version", "tag", "platform"];

fn https(what: &str, url: &str) -> Result<()> {
    let host = url.strip_prefix("https://").and_then(|r| r.split('/').next()).unwrap_or("");
    if host.is_empty() {
        bail!("{what}: {url} is not an https URL");
    }
    Ok(())
}

fn is_hex(s: &str, len: usize) -> bool {
    s.len() == len && s.bytes().all(|b| b.is_ascii_hexdigit())
}

/// A version or tag that is safe in URLs and paths: `1.2.3`, `25.5.31-rc1`.
fn is_version(s: &str) -> bool {
    s.len() <= 64
        && s.starts_with(|c: char| c.is_ascii_alphanumeric())
        && s.bytes().all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'+' | b'-'))
}

fn is_repo(s: &str) -> bool {
    s.split_once('/').is_some_and(|(o, r)| {
        [o, r]
            .iter()
            .all(|p| !p.is_empty() && p.bytes().all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-')))
    }) && s.matches('/').count() == 1
}

pub(crate) fn home_loc(what: &str, template: &str) -> Result<Loc> {
    let rel = template.strip_prefix("~/").ok_or_else(|| anyhow!("{what} must be under ~/, not {template}"))?;
    Loc::new(Root::Home, rel).with_context(|| format!("{what} {template}"))
}

/// The path inside `dest` that a link value points at: `{dir}` or `{dir}/x`.
fn inside(what: &str, value: &str) -> Result<String> {
    let rest = value.strip_prefix("{dir}").ok_or_else(|| anyhow!("{what} must start with {{dir}}, not {value}"))?;
    if rest.is_empty() {
        return Ok(String::new());
    }
    let rel = rest.strip_prefix('/').ok_or_else(|| anyhow!("{what}: {value} must be {{dir}} or {{dir}}/path"))?;
    check_rel(rel).with_context(|| format!("{what} {value}"))?;
    Ok(rel.to_owned())
}

struct Parts<'a> {
    version: &'a Version,
    url: Option<&'a str>,
    asset: Option<&'a str>,
    platforms: &'a BTreeMap<String, String>,
    dest: &'a str,
    links: &'a BTreeMap<String, String>,
    verify: Option<&'a Verify>,
}

fn parts(recipe: &Recipe) -> Result<Parts<'_>> {
    match recipe {
        Recipe::Release { version, url, asset, platforms, dest, links, verify, .. } => Ok(Parts {
            version,
            url: url.as_deref(),
            asset: asset.as_deref(),
            platforms,
            dest,
            links,
            verify: verify.as_ref(),
        }),
        _ => bail!("not a release recipe"),
    }
}

/// What a manifest must satisfy to be loaded; errors name the field.
pub fn validate(recipe: &Recipe) -> Result<()> {
    let p = parts(recipe)?;
    match p.version {
        Version::Url(u) => https("version", u)?,
        Version::Github { github } if !is_repo(github) => bail!("github must be owner/repo, not {github}"),
        Version::Github { .. } => {}
    }
    match (p.url, p.asset, p.version) {
        (Some(u), None, _) => {
            https("url", u)?;
            placeholders("url", u, &NAMES)?;
        }
        (None, Some(a), Version::Github { .. }) => placeholders("asset", a, &NAMES)?,
        (None, Some(_), Version::Url(_)) => bail!("asset needs a GitHub version; name the file with url"),
        _ => bail!("release needs exactly one of url and asset"),
    }
    if p.platforms.is_empty() || p.platforms.values().any(String::is_empty) {
        bail!("release platforms must map each machine architecture to a name");
    }
    placeholders("dest", p.dest, &NAMES)?;
    let dest = home_loc("dest", &Vars { version: "0.0.0", tag: "v0.0.0", platform: "p" }.fill(p.dest))?;
    if !p.dest.rsplit('/').next().is_some_and(|last| last.contains("{version}")) || dest.file_name().is_none() {
        bail!("dest must end in a name containing {{version}}, one directory per version");
    }
    if p.links.is_empty() {
        bail!("release links names no link");
    }
    let sample = Vars { version: "0.0.0", tag: "v0.0.0", platform: "p" };
    for (link, target) in p.links {
        placeholders("link", link, &NAMES)?;
        home_loc("link", &sample.fill(link))?;
        placeholders("link target", target, &["version", "tag", "platform", "dir"])?;
        inside("link target", &sample.fill(target))?;
    }
    match p.verify {
        None => {}
        Some(Verify::Checksums(u)) => {
            https("checksums", u)?;
            placeholders("checksums", u, &NAMES)?;
        }
        Some(Verify::Manifest(m)) => {
            https("manifest url", &m.url)?;
            https("manifest signature", &m.signature)?;
            https("manifest key", &m.key)?;
            for (what, t) in
                [("manifest url", &m.url), ("manifest signature", &m.signature), ("manifest checksum", &m.checksum)]
            {
                placeholders(what, t, &NAMES)?;
            }
            if !is_hex(&m.fingerprint, 40) {
                bail!("manifest fingerprint must be 40 hex digits, the key's full fingerprint");
            }
            if m.checksum.is_empty() {
                bail!("manifest checksum names no path");
            }
        }
    }
    Ok(())
}

struct Asset {
    name: String,
    url: String,
    digest: Option<String>,
}

/// The latest release of `repo`: its tag and assets.
fn github_latest(repo: &str) -> Result<(String, Vec<Asset>)> {
    let url = format!("https://api.github.com/repos/{repo}/releases/latest");
    let body = net::get(&url, API_CAP, TIMEOUT).with_context(|| format!("asking GitHub for the latest {repo}"))?;
    let doc: Value = serde_json::from_slice(&body).with_context(|| format!("{url} did not answer JSON"))?;
    let tag =
        doc.get("tag_name").and_then(Value::as_str).ok_or_else(|| anyhow!("{repo} has no latest release"))?.to_owned();
    let assets = doc
        .get("assets")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter_map(|a| {
            let text = |k| a.get(k).and_then(Value::as_str);
            let digest = text("digest").and_then(|d| d.strip_prefix("sha256:")).filter(|h| is_hex(h, 64));
            Some(Asset {
                name: text("name")?.to_owned(),
                url: text("browser_download_url")?.to_owned(),
                digest: digest.map(str::to_ascii_lowercase),
            })
        })
        .collect();
    Ok((tag, assets))
}

/// The version to install and where it goes, for this machine.
pub fn resolve(recipe: &Recipe) -> Result<Release> {
    let p = parts(recipe)?;
    let arch = std::env::consts::ARCH;
    let platform = p.platforms.get(arch).cloned().ok_or_else(|| {
        let known: Vec<_> = p.platforms.keys().map(String::as_str).collect();
        hinted(format!("no release for {arch}"), format!("this recipe has: {}", known.join(" ")))
    })?;
    let (tag, version, assets) = match p.version {
        Version::Url(u) => {
            let body = net::get(u, VERSION_CAP, TIMEOUT).with_context(|| format!("asking {u} for its version"))?;
            let text = String::from_utf8_lossy(&body).trim().to_owned();
            if !is_version(&text) {
                bail!(
                    "{u} answered \"{}\", which is not a version like 1.2.3",
                    text.chars().take(40).collect::<String>()
                );
            }
            (text.clone(), text, Vec::new())
        }
        Version::Github { github } => {
            let (tag, assets) = github_latest(github)?;
            let version = tag.strip_prefix('v').unwrap_or(&tag).to_owned();
            if !is_version(&version) {
                bail!("{github}'s latest tag \"{}\" is not a usable version", tag.chars().take(40).collect::<String>());
            }
            (tag, version, assets)
        }
    };
    let vars = Vars { version: &version, tag: &tag, platform: &platform };
    let (url, digest) = match (p.url, p.asset) {
        (Some(u), _) => {
            let url = vars.fill(u);
            let digest = assets.iter().find(|a| a.url == url).and_then(|a| a.digest.clone());
            (url, digest)
        }
        (None, Some(a)) => {
            let name = vars.fill(a);
            let found = assets.iter().find(|x| x.name == name).ok_or_else(|| {
                let names: Vec<_> = assets.iter().map(|x| x.name.as_str()).take(12).collect();
                hinted(format!("release {tag} has no asset named {name}"), format!("it has: {}", names.join(" ")))
            })?;
            (found.url.clone(), found.digest.clone())
        }
        (None, None) => bail!("release needs exactly one of url and asset"),
    };
    https("asset", &url)?;
    let asset = url.split(['?', '#']).next().and_then(|u| u.rsplit('/').next()).unwrap_or_default().to_owned();
    let format = Format::of(&asset);
    let gunzip = is_gz(&asset);
    let mut links = Vec::new();
    for (link, target) in p.links {
        let inner = inside("link target", &vars.fill(target))?;
        if format.is_none() && !inner.is_empty() {
            bail!("{asset} is a plain file, so a link can only point at {{dir}}, not {target}");
        }
        links.push((home_loc("link", &vars.fill(link))?, inner));
    }
    Ok(Release {
        url,
        asset,
        digest,
        format,
        gunzip,
        dest: home_loc("dest", &vars.fill(p.dest))?,
        links,
        version,
        tag,
        platform,
    })
}

fn host(url: &str) -> &str {
    url.strip_prefix("https://").and_then(|r| r.split('/').next()).unwrap_or(url)
}

/// What the check for a download found.
enum Found {
    Sum(String),
    /// The evidence the recipe promised is not there; the reason is shown.
    Missing(String),
}

/// The ops that install `recipe` for `module`: download the asset to `dest`
/// (skipped when it is already there with the verified checksum), point each
/// link at it, and remove the version the links left. Nothing is downloaded
/// here but the version and the checksum evidence.
pub fn plan(sys: &Sys, module: &Module, recipe: &Recipe, prompt: &Prompter) -> Result<Vec<Op>> {
    let p = parts(recipe)?;
    let rel = resolve(recipe)?;
    let name = module.name.as_str();
    let method = match p.verify {
        Some(v) => v.method(),
        None if rel.digest.is_some() => "GitHub digest",
        None => "nothing",
    };
    let fp =
        p.verify.and_then(Verify::fingerprint).map_or(String::new(), |f| format!(", key {}", f.to_ascii_uppercase()));
    tracing::info!("{name}: {} {} from {}, verified by {method}{fp}", rel.platform, rel.version, host(&rel.url));

    let found = match p.verify {
        Some(Verify::Manifest(m)) => verify_manifest(sys, m, &rel)?,
        Some(Verify::Checksums(t)) => verify_checksums(t, &rel),
        None => {
            let Some(d) = &rel.digest else {
                tracing::warn!("{name}: {} is unverified: nothing publishes a checksum for it", rel.asset);
                return Ok(ops(sys, name, &rel, None));
            };
            Found::Sum(d.clone())
        }
    };
    let sha256 = match found {
        Found::Sum(sum) => {
            tracing::info!("{name}: {} has sha256 {sum}", rel.asset);
            Some(sum)
        }
        Found::Missing(why) => {
            let question = format!("{name}: {why}. Install {} without that check?", rel.version);
            if !prompt.confirm_unchecked(&question)? {
                return Err(hinted(format!("{name}: {why}"), "nothing was installed"));
            }
            tracing::warn!("{name}: installing {} unverified: {why}", rel.version);
            None
        }
    };
    Ok(ops(sys, name, &rel, sha256))
}

fn ops(sys: &Sys, name: &str, rel: &Release, sha256: Option<String>) -> Vec<Op> {
    let abs = sys.fs.abs(&rel.dest);
    let mut needs: Vec<String> = rel.links.iter().map(|(_, inner)| inner.clone()).filter(|i| !i.is_empty()).collect();
    needs.sort();
    needs.dedup();
    let mut ops: Vec<Op> = vec![
        ReleaseFetch {
            name: name.to_owned(),
            version: rel.version.clone(),
            url: rel.url.clone(),
            dest: rel.dest.clone(),
            sha256,
            format: rel.format,
            gunzip: rel.gunzip,
            needs,
        }
        .into(),
    ];
    for (link, inner) in &rel.links {
        let target = if inner.is_empty() { abs.clone() } else { abs.join(inner) };
        ops.push(Symlink { link: link.clone(), target, backup: None, replace_link: true }.into());
    }
    ops.extend(previous(sys, rel).into_iter().map(|old| Op::from(ReleasePrune { old })));
    ops
}

/// The other versions that the links point into now: siblings of `dest`
/// named like it, with another version where `dest` has this one.
fn previous(sys: &Sys, rel: &Release) -> Vec<Loc> {
    let (Some(parent), Some(name)) = (rel.dest.parent(), rel.dest.file_name()) else { return Vec::new() };
    let Some((prefix, suffix)) = name.split_once(rel.version.as_str()) else { return Vec::new() };
    let versioned = |n: &str| {
        n.strip_prefix(prefix)
            .and_then(|r| r.strip_suffix(suffix))
            .is_some_and(|v| v.starts_with(|c: char| c.is_ascii_digit()))
    };
    let depth = parent.components().count();
    let mut old: Vec<Loc> = Vec::new();
    for (link, _) in &rel.links {
        let Ok(Some(target)) = sys.fs.read_link(link) else { continue };
        let Some(at) = sys.fs.locate(&target) else { continue };
        let Some(first) = at.starts_with(&parent).then(|| at.components().nth(depth)).flatten() else { continue };
        let Ok(dir) = parent.join(first) else { continue };
        if dir != rel.dest && versioned(first) && !old.contains(&dir) {
            old.push(dir);
        }
    }
    old
}

/// The sha256 the checksum file names for the asset.
fn verify_checksums(template: &str, rel: &Release) -> Found {
    let url = rel.vars().fill(template);
    let body = match net::get(&url, MANIFEST_CAP, TIMEOUT) {
        Ok(b) => String::from_utf8_lossy(&b).into_owned(),
        Err(e) => return Found::Missing(format!("{url} could not be downloaded ({e:#})")),
    };
    match checksum_of(&body, &rel.asset) {
        Some(sum) => Found::Sum(sum),
        None => Found::Missing(format!("{url} has no sha256 for {}", rel.asset)),
    }
}

/// The sha256 for `asset` in `SHA256SUMS`-style `text` (`<hex>  [*]<name>`),
/// or the digest of a file that holds just one.
fn checksum_of(text: &str, asset: &str) -> Option<String> {
    let lines: Vec<Vec<&str>> =
        text.lines().map(|l| l.split_whitespace().collect()).filter(|w: &Vec<_>| !w.is_empty()).collect();
    let named =
        lines.iter().find(|w| w.len() == 2 && is_hex(w[0], 64) && w[1].strip_prefix('*').unwrap_or(w[1]) == asset);
    let bare = (lines.len() == 1 && lines[0].len() == 1 && is_hex(lines[0][0], 64)).then(|| &lines[0]);
    named.or(bare).map(|w| w[0].to_ascii_lowercase())
}

/// The sha256 that the manifest of `rel`, signed by the pinned key, gives for
/// the binary. A file that cannot be had, or a manifest that lists nothing for
/// this platform, is [`Found::Missing`]; a signature that does not hold is an
/// error.
fn verify_manifest(sys: &Sys, m: &ManifestCheck, rel: &Release) -> Result<Found> {
    if !sys.run.has("gpg") {
        return Err(hinted(
            "gpg is not installed, and the manifest signature cannot be checked without it",
            "install gnupg",
        ));
    }
    let vars = rel.vars();
    let get = |what: &str, url: &str, cap| {
        net::get(url, cap, TIMEOUT).map_err(|e| format!("{what} {url} could not be downloaded ({e:#})"))
    };
    let (manifest, signature, key) = match (
        get("the manifest", &vars.fill(&m.url), MANIFEST_CAP),
        get("the manifest signature", &vars.fill(&m.signature), KEY_CAP),
        get("the signing key", &m.key, KEY_CAP),
    ) {
        (Ok(a), Ok(b), Ok(c)) => (a, b, c),
        (a, b, c) => {
            let why: Vec<_> = [a.err(), b.err(), c.err()].into_iter().flatten().collect();
            return Ok(Found::Missing(why.join("; ")));
        }
    };

    let tmp = Loc::new(
        Root::Cache,
        &format!("release/gpg-{}-{}", std::process::id(), TMP_COUNTER.fetch_add(1, Ordering::Relaxed)),
    )?;
    let checked = (|| {
        sys.fs.create_dir_all(&tmp, 0o700)?;
        check_signature(sys, &tmp, &m.fingerprint, &key, &manifest, &signature)
    })();
    let _ = sys.fs.remove_tree(&tmp);
    checked.context("the manifest is not signed by the pinned key; nothing was installed")?;

    let doc: Value = serde_json::from_slice(&manifest).context("the manifest is not JSON")?;
    let path = vars.fill(&m.checksum);
    let Some(sum) = path.split('.').try_fold(&doc, |v, k| v.get(k)).and_then(Value::as_str) else {
        return Ok(Found::Missing(format!("the signed manifest has no checksum at {path}")));
    };
    if !is_hex(sum, 64) {
        bail!("the manifest's checksum at {path} is not a sha256: {sum}");
    }
    Ok(Found::Sum(sum.to_ascii_lowercase()))
}

/// Import `key` into a fresh keyring under `dir`, insist it is `fingerprint`,
/// and check that `signature` is a valid detached signature of `data` by it.
fn check_signature(sys: &Sys, dir: &Loc, fingerprint: &str, key: &[u8], data: &[u8], signature: &[u8]) -> Result<()> {
    let want = fingerprint.to_ascii_uppercase();
    let (key_loc, data_loc, sig_loc) = (dir.join("key.asc")?, dir.join("manifest")?, dir.join("manifest.sig")?);
    sys.fs.write_atomic(&key_loc, key, 0o600)?;
    sys.fs.write_atomic(&data_loc, data, 0o600)?;
    sys.fs.write_atomic(&sig_loc, signature, 0o600)?;
    let gpg = |args: Vec<PathBuf>, first: &[&str]| {
        let cmd = Cmd::new("gpg")
            .env("GNUPGHOME", sys.fs.abs(dir))
            .args(["--batch", "--no-tty", "--status-fd", "1"])
            .args(first)
            .args(args);
        sys.run.run(&cmd)
    };

    let out = gpg(vec![sys.fs.abs(&key_loc)], &["--import"])?;
    if !out.ok() {
        bail!("gpg could not import the key: {}", out.stderr_line());
    }
    let imported: Vec<String> = out
        .stdout_str()
        .lines()
        .filter_map(|l| l.strip_prefix("[GNUPG:] IMPORT_OK "))
        .filter_map(|r| r.split_whitespace().nth(1))
        .map(str::to_ascii_uppercase)
        .collect();
    if imported.is_empty() || imported.iter().any(|f| *f != want) {
        bail!("the key at the pinned URL is {}, not {want}", imported.join(", "));
    }

    let out = gpg(vec![sys.fs.abs(&sig_loc), sys.fs.abs(&data_loc)], &["--verify"])?;
    let status = out.stdout_str();
    let signed_by_pinned = status.lines().filter_map(|l| l.strip_prefix("[GNUPG:] VALIDSIG ")).any(|r| {
        let f: Vec<_> = r.split_whitespace().collect();
        // The signing key (maybe a subkey) comes first, its primary key last.
        f.first().is_some_and(|k| k.eq_ignore_ascii_case(&want))
            || f.last().is_some_and(|k| k.eq_ignore_ascii_case(&want))
    });
    let bad = status.lines().any(|l| {
        ["BADSIG", "EXPKEYSIG", "REVKEYSIG", "ERRSIG"].iter().any(|b| l.starts_with(&format!("[GNUPG:] {b} ")))
    });
    if !out.ok() || bad || !signed_by_pinned {
        bail!("gpg does not accept the signature as made by {want}: {}", out.stderr_line());
    }
    Ok(())
}

#[cfg(test)]
mod tests;
