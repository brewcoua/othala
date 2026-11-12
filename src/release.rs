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

use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::Duration;

use anyhow::{Context, Result, anyhow, bail};
use serde_json::Value;

use crate::error::hinted;
use crate::module::{ManifestCheck, Module, Recipe, Verify};
use crate::sys::net;
use crate::sys::{Cmd, Loc, Root, Sys};
use crate::txn::Op;
use crate::txn::ops::fs::Symlink;
use crate::txn::ops::release::ReleaseFetch;

const TIMEOUT: Duration = Duration::from_secs(60);
const VERSION_CAP: u64 = 256;
const MANIFEST_CAP: u64 = 1 << 20;
const KEY_CAP: u64 = 64 * 1024;

static TMP_COUNTER: AtomicU64 = AtomicU64::new(0);

/// A release recipe with its placeholders filled in for this machine.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Release {
    pub version: String,
    pub platform: String,
    pub url: String,
    pub dest: Loc,
    pub link: Loc,
}

fn placeholders(what: &str, s: &str) -> Result<()> {
    let mut rest = s;
    while let Some(open) = rest.find(['{', '}']) {
        let tail = &rest[open..];
        let Some(inner) = tail.strip_prefix('{').and_then(|t| t.split_once('}')) else {
            bail!("{what}: unbalanced brace in {s}");
        };
        if !matches!(inner.0, "version" | "platform") {
            bail!("{what}: {{{}}} is not a placeholder; use {{version}} or {{platform}}", inner.0);
        }
        rest = inner.1;
    }
    Ok(())
}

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

/// X.Y.Z, digits only: it ends up in URLs and paths.
fn is_version(s: &str) -> bool {
    let parts: Vec<_> = s.split('.').collect();
    parts.len() == 3 && parts.iter().all(|p| !p.is_empty() && p.bytes().all(|b| b.is_ascii_digit()))
}

fn home_loc(what: &str, template: &str) -> Result<Loc> {
    let rel = template.strip_prefix("~/").ok_or_else(|| anyhow!("{what} must be under ~/, not {template}"))?;
    Loc::new(Root::Home, rel).with_context(|| format!("{what} {template}"))
}

fn fill(s: &str, version: &str, platform: &str) -> String {
    s.replace("{version}", version).replace("{platform}", platform)
}

fn parts(recipe: &Recipe) -> Result<Parts<'_>> {
    match recipe {
        Recipe::Release { version, url, platforms, dest, link, verify } => {
            Ok(Parts { version, url, platforms, dest, link, verify })
        }
        Recipe::Pkg { .. } => bail!("not a release recipe"),
    }
}

struct Parts<'a> {
    version: &'a str,
    url: &'a str,
    platforms: &'a std::collections::BTreeMap<String, String>,
    dest: &'a str,
    link: &'a str,
    verify: &'a Verify,
}

/// What a manifest must satisfy to be loaded; errors name the field.
pub fn validate(recipe: &Recipe) -> Result<()> {
    let p = parts(recipe)?;
    let pinned = !p.version.starts_with("https://");
    if pinned {
        if !is_version(p.version) {
            bail!("release version must be an https URL or a pinned X.Y.Z, not {}", p.version);
        }
    } else {
        https("version", p.version)?;
    }
    https("url", p.url)?;
    placeholders("url", p.url)?;
    if p.platforms.is_empty() || p.platforms.values().any(String::is_empty) {
        bail!("release platforms must map each machine architecture to a name");
    }
    for (what, t) in [("dest", p.dest), ("link", p.link)] {
        placeholders(what, t)?;
        home_loc(what, &fill(t, "0.0.0", "p"))?;
    }
    match p.verify {
        Verify::None => {}
        Verify::Sha256(h) => {
            if !is_hex(h, 64) {
                bail!("verify sha256 must be 64 hex digits");
            }
            if !pinned {
                bail!("verify sha256 needs a pinned version, not a version URL");
            }
        }
        Verify::Manifest(m) => {
            https("manifest url", &m.url)?;
            https("manifest signature", &m.signature)?;
            https("manifest key", &m.key)?;
            for (what, t) in
                [("manifest url", &m.url), ("manifest signature", &m.signature), ("manifest checksum", &m.checksum)]
            {
                placeholders(what, t)?;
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

/// The version to install and where it goes, for this machine.
pub fn resolve(recipe: &Recipe) -> Result<Release> {
    let p = parts(recipe)?;
    let version = if p.version.starts_with("https://") {
        let body = net::get(p.version, VERSION_CAP, TIMEOUT)
            .with_context(|| format!("asking {} for its version", p.version))?;
        let text = String::from_utf8_lossy(&body).trim().to_owned();
        if !is_version(&text) {
            bail!(
                "{} answered \"{}\", which is not a version like 1.2.3",
                p.version,
                text.chars().take(40).collect::<String>()
            );
        }
        text
    } else {
        p.version.to_owned()
    };
    let arch = std::env::consts::ARCH;
    let platform = p.platforms.get(arch).cloned().ok_or_else(|| {
        let known: Vec<_> = p.platforms.keys().map(String::as_str).collect();
        hinted(format!("no release for {arch}"), format!("this recipe has: {}", known.join(" ")))
    })?;
    Ok(Release {
        url: fill(p.url, &version, &platform),
        dest: home_loc("dest", &fill(p.dest, &version, &platform))?,
        link: home_loc("link", &fill(p.link, &version, &platform))?,
        version,
        platform,
    })
}

fn host(url: &str) -> &str {
    url.strip_prefix("https://").and_then(|r| r.split('/').next()).unwrap_or(url)
}

/// The ops that install `recipe` for `module`: download the binary to `dest`
/// (skipped when it is already there with the verified checksum) and point
/// `link` at it. Nothing is downloaded here but the version and manifest.
pub fn plan(sys: &Sys, module: &Module, recipe: &Recipe, assume_yes: bool) -> Result<Vec<Op>> {
    let p = parts(recipe)?;
    if matches!(p.verify, Verify::None) && !assume_yes {
        return Err(hinted(
            format!("{} has no verification: the binary would be installed unchecked", module.name),
            "pass --yes to install it anyway",
        ));
    }
    let rel = resolve(recipe)?;
    let name = module.name.as_str();
    let fp = p.verify.fingerprint().map_or(String::new(), |f| format!(", key {}", f.to_ascii_uppercase()));
    tracing::info!(
        "{name}: {} {} from {}, verified by {}{fp}",
        rel.platform,
        rel.version,
        host(&rel.url),
        p.verify.method()
    );

    let sha256 = match p.verify {
        Verify::None => {
            tracing::warn!("{name}: installing {} without any check", rel.version);
            None
        }
        Verify::Sha256(h) => Some(h.to_ascii_lowercase()),
        Verify::Manifest(m) => {
            let sum = verify_manifest(sys, m, &rel)?;
            tracing::info!("{name}: manifest signature valid; {} has sha256 {sum}", rel.version);
            Some(sum)
        }
    };
    let target = sys.fs.abs(&rel.dest);
    Ok(vec![
        ReleaseFetch { name: name.to_owned(), version: rel.version.clone(), url: rel.url, dest: rel.dest, sha256 }
            .into(),
        Symlink { link: rel.link, target, backup: None, replace_link: true }.into(),
    ])
}

/// The sha256 that the manifest of `rel`, signed by the pinned key, gives for
/// the binary.
fn verify_manifest(sys: &Sys, m: &ManifestCheck, rel: &Release) -> Result<String> {
    if !sys.run.has("gpg") {
        return Err(hinted(
            "gpg is not installed, and the manifest signature cannot be checked without it",
            "install gnupg",
        ));
    }
    let manifest = net::get(&fill(&m.url, &rel.version, &rel.platform), MANIFEST_CAP, TIMEOUT)
        .context("downloading the manifest")?;
    let signature = net::get(&fill(&m.signature, &rel.version, &rel.platform), KEY_CAP, TIMEOUT)
        .context("downloading the manifest signature")?;
    let key = net::get(&m.key, KEY_CAP, TIMEOUT).context("downloading the signing key")?;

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
    let path = fill(&m.checksum, &rel.version, &rel.platform);
    let found = path.split('.').try_fold(&doc, |v, k| v.get(k)).and_then(Value::as_str);
    let sum = found.ok_or_else(|| anyhow!("the manifest has no checksum at {path}"))?;
    if !is_hex(sum, 64) {
        bail!("the manifest's checksum at {path} is not a sha256: {sum}");
    }
    Ok(sum.to_ascii_lowercase())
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
