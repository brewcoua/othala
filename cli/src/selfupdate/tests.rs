//! Self-update against an in-memory release server: every refusal leaves
//! the installed binary as it was.

#![allow(clippy::disallowed_methods)]

use std::collections::BTreeMap;
use std::path::PathBuf;

use anyhow::{Result, anyhow, bail};

use super::*;
use crate::cmd::selfupdate::{Outcome, update};
use crate::context::Ctx;
use crate::sys::fs::{sha256, sha256_hex};
use crate::sys::proc::FakeRunner;
use crate::testing::Sandbox;

fn sums_for(binary: &[u8]) -> Vec<u8> {
    format!("{}  {ASSET}\n{}  othala.tar.gz\n", sha256_hex(&sha256(binary)), "0".repeat(64)).into_bytes()
}

/// A release server in memory.
struct Fake {
    latest: String,
    files: BTreeMap<(String, String), Vec<u8>>,
}

impl Fake {
    fn release(tag: &str, binary: &[u8]) -> Self {
        let mut files = BTreeMap::new();
        files.insert((tag.to_owned(), SUMS.to_owned()), sums_for(binary));
        files.insert((tag.to_owned(), ASSET.to_owned()), binary.to_vec());
        Self { latest: tag.to_owned(), files }
    }

    fn file(&self, tag: &str, name: &str) -> Result<Vec<u8>> {
        self.files.get(&(tag.to_owned(), name.to_owned())).cloned().ok_or_else(|| anyhow!("404 {tag}/{name}"))
    }
}

impl Releases for Fake {
    fn latest_tag(&self) -> Result<String> {
        Ok(self.latest.clone())
    }

    fn get(&self, tag: &str, name: &str) -> Result<Vec<u8>> {
        self.file(tag, name)
    }

    fn download(&self, sys: &Sys, tag: &str, name: &str, dest: &Loc, want: &str) -> Result<()> {
        let bytes = self.file(tag, name)?;
        if sha256_hex(&sha256(&bytes)) != want {
            bail!("checksum mismatch");
        }
        sys.fs.write_atomic(dest, &bytes, 0o755)
    }
}

fn ctx(s: &Sandbox) -> Ctx {
    s.ctx("othala self update")
}

/// A sandbox with an installed binary saying `old`, and no pacman.
fn installed_sandbox() -> (Sandbox, PathBuf) {
    let s = Sandbox::new();
    s.fake.missing.lock().unwrap().push("pacman".into());
    let exe = s.sys.paths.bin_dir.join("othala");
    s.put(&exe, "old");
    (s, exe)
}

fn bin_prefix(s: &Sandbox) -> String {
    format!("{}/", s.sys.paths.bin_dir.display())
}

#[test]
fn sums_must_list_the_asset() {
    let e = sum_for(b"0000  othala.tar.gz\n", "v0.2.0", ASSET).unwrap_err();
    assert!(e.to_string().contains("lists no"), "{e:#}");
}

#[test]
fn an_update_swaps_the_binary_and_keeps_the_old_one() {
    let (s, exe) = installed_sandbox();
    let rel = Fake::release("v99.0.0", b"new");
    s.fake.on(&bin_prefix(&s), FakeRunner::stdout(0, "othala 99.0.0\n"));
    let got = update(&ctx(&s), &rel, &exe, None).unwrap();
    assert_eq!(got, Outcome::Updated);
    assert_eq!(s.read(&exe).as_deref(), Some("new"));
    assert_eq!(s.read(&s.sys.paths.bin_dir.join("othala.old")).as_deref(), Some("old"));
    assert!(!s.sys.paths.bin_dir.join(".othala.new").exists());
    let cmds = s.fake.commands();
    assert!(cmds.iter().any(|c| c.ends_with(".othala.new self version")), "{cmds:?}");
    assert!(cmds.iter().any(|c| c.ends_with("/othala self version")), "{cmds:?}");
}

#[test]
fn a_binary_that_fails_its_self_test_is_never_installed() {
    let (s, exe) = installed_sandbox();
    let rel = Fake::release("v99.0.0", b"new");
    s.fake.on(&bin_prefix(&s), FakeRunner::stdout(0, "othala 98.0.0\n"));
    let e = update(&ctx(&s), &rel, &exe, None).unwrap_err();
    assert!(format!("{e:#}").contains("failed its self-test"), "{e:#}");
    assert_eq!(s.read(&exe).as_deref(), Some("old"));
    assert!(!s.sys.paths.bin_dir.join(".othala.new").exists());
}

#[test]
fn a_tampered_binary_is_never_installed() {
    let (s, exe) = installed_sandbox();
    let mut rel = Fake::release("v99.0.0", b"new");
    rel.files.insert(("v99.0.0".into(), ASSET.into()), b"evil".to_vec());
    let e = update(&ctx(&s), &rel, &exe, None).unwrap_err();
    assert!(format!("{e:#}").contains("checksum mismatch"), "{e:#}");
    assert_eq!(s.read(&exe).as_deref(), Some("old"));
}

#[test]
fn no_newer_release_means_nothing_to_do() {
    let (s, exe) = installed_sandbox();
    let rel = Fake::release("v0.0.1", b"older");
    assert_eq!(update(&ctx(&s), &rel, &exe, None).unwrap(), Outcome::UpToDate);
    assert_eq!(s.read(&exe).as_deref(), Some("old"));
}

#[test]
fn a_pinned_older_release_is_a_downgrade() {
    let (s, exe) = installed_sandbox();
    let rel = Fake::release("v0.0.1", b"older");
    s.fake.on(&bin_prefix(&s), FakeRunner::stdout(0, "othala 0.0.1\n"));
    let v = semver::Version::new(0, 0, 1);
    assert_eq!(update(&ctx(&s), &rel, &exe, Some(&v)).unwrap(), Outcome::Updated);
    assert_eq!(s.read(&exe).as_deref(), Some("older"));
}

#[test]
fn only_the_installed_binary_is_replaced() {
    let (s, _) = installed_sandbox();
    let rel = Fake::release("v99.0.0", b"new");
    let e = update(&ctx(&s), &rel, &s.repo().join("target/othala"), None).unwrap_err();
    assert!(e.to_string().contains("self update only replaces"), "{e:#}");

    let (s, exe) = installed_sandbox();
    s.fake.missing.lock().unwrap().clear();
    let e = update(&ctx(&s), &rel, &exe, None).unwrap_err();
    assert!(e.to_string().contains("belongs to the"), "{e:#}");
}

#[test]
fn a_dry_run_only_checks() {
    let (s, exe) = installed_sandbox();
    let rel = Fake::release("v99.0.0", b"new");
    let mut c = ctx(&s);
    c.dry_run = true;
    assert_eq!(update(&c, &rel, &exe, None).unwrap(), Outcome::Available);
    assert_eq!(s.read(&exe).as_deref(), Some("old"));
}

#[test]
fn gitlab_urls() {
    let g = GitLab { project_url: "https://gitlab.com/futharkd/othala/cli".into() };
    assert_eq!(g.api_latest(), "https://gitlab.com/api/v4/projects/futharkd%2Fothala%2Fcli/releases/permalink/latest");
    assert_eq!(
        g.asset_url("v1.2.3", ASSET),
        "https://gitlab.com/futharkd/othala/cli/-/releases/v1.2.3/downloads/othala-x86_64-linux-musl"
    );
}
