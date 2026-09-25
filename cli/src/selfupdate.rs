//! Updating the othala binary from signed GitLab releases.
//!
//! A release publishes the binary, `SHA256SUMS`, and `SHA256SUMS.minisig`,
//! signed on the owner's machine (`.ci/release-sign.sh`), never in CI. An
//! update is taken only when, in order:
//!
//! 1. the signature verifies against a public key compiled in here;
//! 2. its trusted comment names the release being installed, so an older
//!    signed release cannot be served in place of a newer one;
//! 3. the binary's line in `SHA256SUMS` matches what was downloaded;
//! 4. the downloaded binary, staged beside the installed one, runs and says
//!    it is the version expected.
//!
//! Only then does [`SelfReplace`] swap it in, keeping the previous binary as
//! `othala.old`. Until the swap, the binary on disk is the old one; after
//! it, the new one, verified.

use std::path::{Path, PathBuf};
use std::time::Duration;

use anyhow::{Context, Result, anyhow, bail};
use serde::Serialize;

use crate::error::hinted;
use crate::sys::net::{self, Expect};
use crate::sys::{Cmd, Loc, Sys};
use crate::txn::ops::bin::SelfReplace;

/// The minisign public keys a release may be signed with, base64 (the
/// second line of a `.pub` file): the current key and, during a rotation,
/// the next. Written by `.ci/release-sign.sh init`.
pub const KEYS: &[&str] = &["RWSd7UGWXedWiLMpID0V2DCCYPY0NPHkce6PFcE5vTZZ6I7SOi1PhdYv"];

/// The release asset this build updates from.
pub const ASSET: &str = "othala-x86_64-linux-musl";
const SUMS: &str = "SHA256SUMS";
const SIG: &str = "SHA256SUMS.minisig";

/// Where releases are published when `OTHALA_RELEASES` does not say.
pub const DEFAULT_RELEASES: &str = "https://gitlab.com/brewcoua/othala";

const BINARY_CAP: u64 = 64 * 1024 * 1024;
const SMALL_CAP: u64 = 64 * 1024;
const TIMEOUT: Duration = Duration::from_secs(300);
const SELF_TEST_TIMEOUT: Duration = Duration::from_secs(10);

pub fn current() -> semver::Version {
    semver::Version::parse(env!("CARGO_PKG_VERSION")).unwrap_or_else(|_| semver::Version::new(0, 0, 0))
}

/// Where releases come from. The real one is GitLab over https; tests
/// serve files from memory.
pub trait Releases {
    /// The latest release's tag, `v1.2.3`.
    fn latest_tag(&self) -> Result<String>;
    /// A small asset of a release, in memory.
    fn get(&self, tag: &str, name: &str) -> Result<Vec<u8>>;
    /// A large asset, streamed to `dest` (mode 0755) and kept only if it
    /// hashes to `sha256`.
    fn download(&self, sys: &Sys, tag: &str, name: &str, dest: &Loc, sha256: &str) -> Result<()>;
}

pub struct GitLab {
    /// `https://gitlab.com/brewcoua/othala`.
    project_url: String,
}

impl GitLab {
    pub fn from_env() -> Result<Self> {
        let url = crate::paths::var("OTHALA_RELEASES").unwrap_or_else(|| DEFAULT_RELEASES.to_owned());
        let url = url.trim_end_matches('/').to_owned();
        let Some(rest) = url.strip_prefix("https://") else {
            bail!("OTHALA_RELEASES must be an https URL, not {url}");
        };
        if !rest.contains('/') {
            bail!("OTHALA_RELEASES must name a project, like {DEFAULT_RELEASES}");
        }
        Ok(Self { project_url: url })
    }

    fn api_latest(&self) -> String {
        let rest = self.project_url.trim_start_matches("https://");
        let (host, project) = rest.split_once('/').unwrap_or((rest, ""));
        format!("https://{host}/api/v4/projects/{}/releases/permalink/latest", project.replace('/', "%2F"))
    }

    fn asset_url(&self, tag: &str, name: &str) -> String {
        format!("{}/-/releases/{tag}/downloads/{name}", self.project_url)
    }
}

impl Releases for GitLab {
    fn latest_tag(&self) -> Result<String> {
        let url = self.api_latest();
        let body = net::get(&url, SMALL_CAP, TIMEOUT)?;
        let v: serde_json::Value = serde_json::from_slice(&body).with_context(|| format!("reading {url}"))?;
        v.get("tag_name").and_then(|t| t.as_str()).map(str::to_owned).ok_or_else(|| anyhow!("{url} names no tag"))
    }

    fn get(&self, tag: &str, name: &str) -> Result<Vec<u8>> {
        net::get(&self.asset_url(tag, name), SMALL_CAP, TIMEOUT)
    }

    fn download(&self, sys: &Sys, tag: &str, name: &str, dest: &Loc, sha256: &str) -> Result<()> {
        let expect = Expect { sha256: Some(sha256), bytes: None };
        net::fetch(&sys.fs, &self.asset_url(tag, name), dest, BINARY_CAP, 0o755, &expect, TIMEOUT)?;
        Ok(())
    }
}

pub fn tag_version(tag: &str) -> Result<semver::Version> {
    semver::Version::parse(tag.strip_prefix('v').unwrap_or(tag)).with_context(|| format!("{tag} is not a version"))
}

/// What `self update --check` reports.
#[derive(Debug, Serialize)]
pub struct Available {
    pub current: String,
    pub latest: String,
    pub tag: String,
    pub newer: bool,
}

/// The release to install: the latest, or `pinned`.
pub fn check(rel: &dyn Releases, pinned: Option<&semver::Version>) -> Result<Available> {
    let tag = match pinned {
        Some(v) => format!("v{v}"),
        None => rel.latest_tag().context("finding the latest othala release")?,
    };
    let latest = tag_version(&tag)?;
    let current = current();
    Ok(Available { newer: latest > current, current: current.to_string(), latest: latest.to_string(), tag })
}

/// Check `SHA256SUMS` against its signature, for release `tag`, and return
/// the SHA-256 it lists for `asset`.
pub fn verify_sums(keys: &[&str], sums: &[u8], sig: &[u8], tag: &str, asset: &str) -> Result<String> {
    if keys.is_empty() {
        return Err(hinted(
            "this othala was built without a release key, so it cannot verify an update",
            "install a release build with install.sh",
        ));
    }
    let sig_text = std::str::from_utf8(sig).context("the release signature is not text")?;
    let signature = minisign_verify::Signature::decode(sig_text).context("the release signature is malformed")?;
    let mut verified = false;
    for key in keys {
        let pk = minisign_verify::PublicKey::from_base64(key).context("a compiled-in release key is malformed")?;
        if pk.verify(sums, &signature, false).is_ok() {
            verified = true;
            break;
        }
    }
    if !verified {
        bail!("{SUMS} of {tag} is not signed by an othala release key; not installing it");
    }
    let want = format!("othala {tag}");
    let comment = signature.trusted_comment().trim();
    if comment != want {
        bail!("the signature of {tag} is for \"{comment}\", not \"{want}\"; not installing it");
    }
    let text = std::str::from_utf8(sums).context("SHA256SUMS is not text")?;
    for line in text.lines() {
        let Some((hash, name)) = line.split_once(char::is_whitespace) else { continue };
        let name = name.trim_start().trim_start_matches('*');
        if name == asset && hash.len() == 64 && hash.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Ok(hash.to_ascii_lowercase());
        }
    }
    bail!("{SUMS} of {tag} lists no {asset}")
}

/// The installed binary othala replaces: `~/.local/bin/othala`, as a place
/// in the home directory.
pub fn target(sys: &Sys) -> Result<Loc> {
    sys.locate(&sys.paths.bin_dir.join("othala"))
}

/// Refuse to replace a binary othala did not install: one run from
/// elsewhere, or one a package owns.
pub fn check_owner(sys: &Sys, exe: &Path) -> Result<()> {
    let target = sys.fs.abs(&target(sys)?);
    if exe != target {
        return Err(hinted(
            format!("othala runs from {}, and self update only replaces {}", exe.display(), target.display()),
            "update it the way it was installed, or install with install.sh",
        ));
    }
    if sys.run.has("pacman") {
        let out = sys.run.run(&Cmd::new("pacman").args(["-Qo", "--quiet"]).arg(exe))?;
        if out.ok() {
            return Err(hinted(
                format!("{} belongs to the {} package", exe.display(), out.stdout_str().trim()),
                "update it with pacman",
            ));
        }
    }
    Ok(())
}

/// What `<binary> self version` prints for `version`.
pub fn version_line(version: &str) -> String {
    format!("othala {version}")
}

/// Run `binary self version`; it must say `version`.
pub fn self_test(sys: &Sys, binary: &Path, version: &str) -> Result<()> {
    let cmd = Cmd::new(binary.to_string_lossy()).args(["self", "version"]).timeout(SELF_TEST_TIMEOUT);
    let said = sys.run.stdout(&cmd).with_context(|| format!("{} does not run", binary.display()))?;
    if said.trim() != version_line(version) {
        bail!("{} says \"{}\", not \"{}\"", binary.display(), said.trim(), version_line(version));
    }
    Ok(())
}

/// Download, verify and self-test release `avail`, staged beside the
/// installed binary; return the op that swaps it in.
pub fn stage(sys: &Sys, rel: &dyn Releases, keys: &[&str], avail: &Available) -> Result<SelfReplace> {
    let tag = &avail.tag;
    let sums = rel.get(tag, SUMS).with_context(|| format!("fetching {SUMS} of {tag}"))?;
    let sig = rel.get(tag, SIG).with_context(|| format!("fetching {SIG} of {tag}; an unsigned release is refused"))?;
    let sha256 = verify_sums(keys, &sums, &sig, tag, ASSET)?;
    tracing::info!("{SUMS} of {tag} is signed by a release key");

    let target = target(sys)?;
    let staged = sibling(&target, ".othala.new")?;
    if sys.fs.lstat(&staged)?.is_some() {
        sys.fs.remove_file(&staged)?;
    }
    rel.download(sys, tag, ASSET, &staged, &sha256).with_context(|| format!("downloading {ASSET} of {tag}"))?;
    if let Err(e) = self_test(sys, &sys.fs.abs(&staged), &avail.latest) {
        let _ = sys.fs.remove_file(&staged);
        return Err(
            e.context(format!("the downloaded othala {} failed its self-test; not installing it", avail.latest))
        );
    }
    Ok(SelfReplace { old: sibling(&target, "othala.old")?, target, staged, version: avail.latest.clone() })
}

fn sibling(loc: &Loc, name: &str) -> Result<Loc> {
    let parent = loc.parent().ok_or_else(|| anyhow!("{} has no directory", loc.rel_str()))?;
    Ok(parent.join(name)?)
}

/// The binary to run after an update: the target, as an absolute path.
pub fn installed(sys: &Sys) -> Result<PathBuf> {
    Ok(sys.fs.abs(&target(sys)?))
}

#[cfg(test)]
mod tests;
