#![allow(clippy::disallowed_methods)]

use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use std::sync::Arc;

use super::*;
use crate::module;
use crate::sys::fs::{sha256, sha256_hex};
use crate::sys::net::fake;
use crate::sys::proc::RealRunner;
use crate::testing::Sandbox;
use crate::txn::op::{Precheck, Stash};

fn hex(b: &[u8]) -> String {
    sha256_hex(&sha256(b))
}

/// A sandbox whose programs are real, for gpg.
fn real(s: &Sandbox) -> Sys {
    let mut sys = s.sys();
    sys.run = Arc::new(RealRunner::new());
    sys
}

struct Key {
    home: tempfile::TempDir,
    fingerprint: String,
}

impl Key {
    fn new(sys: &Sys) -> Option<Self> {
        if !sys.run.has("gpg") {
            eprintln!("gpg is not installed; skipping");
            return None;
        }
        let home = tempfile::tempdir().unwrap();
        let k = Self { home, fingerprint: String::new() };
        let args = [
            "--pinentry-mode",
            "loopback",
            "--passphrase",
            "",
            "--quick-generate-key",
            "test <t@example.test>",
            "ed25519",
            "sign",
            "never",
        ];
        k.gpg(sys, &args).unwrap();
        let colons = k.gpg(sys, &["--with-colons", "--list-keys"]).unwrap();
        let fingerprint =
            colons.lines().find_map(|l| l.strip_prefix("fpr:::::::::")).unwrap().trim_end_matches(':').to_owned();
        Some(Self { fingerprint, ..k })
    }

    fn gpg(&self, sys: &Sys, args: &[&str]) -> Result<String> {
        let cmd = Cmd::new("gpg").env("GNUPGHOME", self.home.path()).args(["--batch", "--no-tty"]).args(args);
        Ok(sys.run.check(&cmd)?.stdout_str())
    }

    fn public(&self, sys: &Sys) -> Vec<u8> {
        self.gpg(sys, &["--armor", "--export", &self.fingerprint]).unwrap().into_bytes()
    }

    fn sign(&self, sys: &Sys, data: &[u8]) -> Vec<u8> {
        let dir = tempfile::tempdir().unwrap();
        let (file, sig) = (dir.path().join("m"), dir.path().join("m.sig"));
        std::fs::write(&file, data).unwrap();
        self.gpg(sys, &["--detach-sign", "--output", sig.to_str().unwrap(), file.to_str().unwrap()]).unwrap();
        std::fs::read(&sig).unwrap()
    }
}

const BINARY: &[u8] = b"#!/bin/sh\necho claude\n";

/// A module `claude` with one release recipe; `base` is a URL prefix
/// unique to the test.
fn recipe(s: &Sandbox, base: &str, version: &str, verify: &str) -> (module::Module, Recipe) {
    let arch = std::env::consts::ARCH;
    let body = format!(
        r#"{{"label":"Claude","description":"d","install":[{{"kind":"release",
        "version":"{version}",
        "url":"{base}/{{version}}/{{platform}}/claude",
        "platforms":{{"{arch}":"plat","nope":"x"}},
        "dest":"~/.local/share/claude/versions/{{version}}",
        "link":"~/.local/bin/claude",
        "verify":{verify}}}]}}"#
    );
    s.put(&s.repo().join("modules/tools/claude/module.json"), &body);
    let mut all = module::all(&s.sys).unwrap();
    let m = all.remove(0);
    let r = m.manifest.install[0].clone();
    (m, r)
}

fn manifest_verify(base: &str, fp: &str) -> String {
    format!(
        r#"{{"manifest":{{"url":"{base}/{{version}}/manifest.json","signature":"{base}/{{version}}/manifest.json.sig",
        "key":"{base}/key.asc","fingerprint":"{fp}","checksum":"platforms.{{platform}}.checksum"}}}}"#
    )
}

fn manifest(sum: &str) -> Vec<u8> {
    format!(r#"{{"version":"1.2.3","platforms":{{"plat":{{"binary":"claude","checksum":"{sum}","size":1}}}}}}"#)
        .into_bytes()
}

/// Run the planned ops as a transaction would, stopping at the first failure.
fn apply(sys: &Sys, ops: &[Op]) -> Result<()> {
    for (i, op) in ops.iter().enumerate() {
        let a = op.action();
        if a.precheck(sys)? == Precheck::AlreadyDone {
            continue;
        }
        let stash = Stash { dir: Loc::new(Root::State, "txn/t")?, index: i };
        let undo = a.prepare(sys, &stash)?;
        a.apply(sys, &undo)?;
        a.verify(sys)?;
    }
    Ok(())
}

fn nothing_installed(s: &Sandbox) {
    let home = s.home();
    assert!(!home.join(".local/bin/claude").exists() && home.join(".local/bin/claude").symlink_metadata().is_err());
    let versions = home.join(".local/share/claude/versions");
    let left: Vec<_> = std::fs::read_dir(&versions).into_iter().flatten().flatten().map(|e| e.file_name()).collect();
    assert!(left.is_empty(), "{left:?}");
}

fn serve_signed(base: &str, sys: &Sys, key: &Key, signer: &Key, sum: &str) {
    let m = manifest(sum);
    fake::serve(&format!("{base}/key.asc"), &key.public(sys));
    fake::serve(&format!("{base}/1.2.3/manifest.json"), &m);
    fake::serve(&format!("{base}/1.2.3/manifest.json.sig"), &signer.sign(sys, &m));
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
}

#[test]
fn a_signed_manifest_installs_and_links() {
    let s = Sandbox::new();
    let sys = real(&s);
    let Some(key) = Key::new(&sys) else { return };
    let base = "https://good.test";
    serve_signed(base, &sys, &key, &key, &hex(BINARY));
    let (m, r) = recipe(&s, base, "1.2.3", &manifest_verify(base, &key.fingerprint));

    let ops = plan(&sys, &m, &r, false).unwrap();
    apply(&sys, &ops).unwrap();
    let dest = s.home().join(".local/share/claude/versions/1.2.3");
    assert_eq!(std::fs::read(&dest).unwrap(), BINARY);
    assert_eq!(std::fs::metadata(&dest).unwrap().permissions().mode() & 0o777, 0o755);
    assert_eq!(std::fs::read_link(s.home().join(".local/bin/claude")).unwrap(), dest);
    // The scratch keyring is gone, and a second run has nothing to do.
    assert!(std::fs::read_dir(s.home().join(".cache/othala/release")).unwrap().next().is_none());
    for op in plan(&sys, &m, &r, false).unwrap() {
        assert_eq!(op.action().precheck(&sys).unwrap(), Precheck::AlreadyDone);
    }
}

#[test]
fn a_newer_version_moves_the_link() {
    let s = Sandbox::new();
    let base = "https://newer.test";
    let sys = real(&s);
    let sum = hex(BINARY);
    let old = Path::new(s.home()).join(".local/share/claude/versions/1.0.0");
    s.put(&old, "old");
    s.put(&s.home().join(".local/bin/.keep"), "");
    s.symlink(old.to_str().unwrap(), &s.home().join(".local/bin/claude"));
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
    let (m, r) = recipe(&s, base, "1.2.3", &format!(r#"{{"sha256":"{sum}"}}"#));
    apply(&sys, &plan(&sys, &m, &r, false).unwrap()).unwrap();
    assert_eq!(
        std::fs::read_link(s.home().join(".local/bin/claude")).unwrap(),
        s.home().join(".local/share/claude/versions/1.2.3")
    );
    assert_eq!(std::fs::read_to_string(old).unwrap(), "old");
}

#[test]
fn a_manifest_signed_by_another_key_installs_nothing() {
    let s = Sandbox::new();
    let sys = real(&s);
    let (Some(key), Some(other)) = (Key::new(&sys), Key::new(&sys)) else { return };
    let base = "https://other.test";
    serve_signed(base, &sys, &key, &other, &hex(BINARY));
    let (m, r) = recipe(&s, base, "1.2.3", &manifest_verify(base, &key.fingerprint));
    let err = format!("{:#}", plan(&sys, &m, &r, false).unwrap_err());
    assert!(err.contains("not signed by the pinned key"), "{err}");
    nothing_installed(&s);
}

#[test]
fn a_wrong_pinned_fingerprint_installs_nothing() {
    let s = Sandbox::new();
    let sys = real(&s);
    let Some(key) = Key::new(&sys) else { return };
    let base = "https://wrongfp.test";
    serve_signed(base, &sys, &key, &key, &hex(BINARY));
    let (m, r) = recipe(&s, base, "1.2.3", &manifest_verify(base, &"AB".repeat(20)));
    let err = format!("{:#}", plan(&sys, &m, &r, false).unwrap_err());
    assert!(err.contains("not signed by the pinned key") && err.contains("not ABAB"), "{err}");
    nothing_installed(&s);
}

#[test]
fn a_checksum_mismatch_installs_nothing() {
    let s = Sandbox::new();
    let sys = real(&s);
    let Some(key) = Key::new(&sys) else { return };
    let base = "https://badsum.test";
    serve_signed(base, &sys, &key, &key, &hex(b"something else"));
    let (m, r) = recipe(&s, base, "1.2.3", &manifest_verify(base, &key.fingerprint));
    let ops = plan(&sys, &m, &r, false).unwrap();
    let err = format!("{:#}", apply(&sys, &ops).unwrap_err());
    assert!(err.contains("checksum mismatch"), "{err}");
    nothing_installed(&s);
}

#[test]
fn no_verification_needs_yes() {
    let s = Sandbox::new();
    let base = "https://none.test";
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
    let (m, r) = recipe(&s, base, "1.2.3", r#""none""#);
    let err = plan(&s.sys, &m, &r, false).unwrap_err().to_string();
    assert!(err.contains("no verification"), "{err}");
    nothing_installed(&s);
    apply(&s.sys, &plan(&s.sys, &m, &r, true).unwrap()).unwrap();
    assert_eq!(std::fs::read(s.home().join(".local/bin/claude")).unwrap(), BINARY);
}

#[test]
fn a_pinned_sha256_is_checked() {
    let s = Sandbox::new();
    let base = "https://pinned.test";
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
    let (m, r) = recipe(&s, base, "1.2.3", &format!(r#"{{"sha256":"{}"}}"#, hex(b"other")));
    let ops = plan(&s.sys, &m, &r, false).unwrap();
    assert!(apply(&s.sys, &ops).is_err());
    nothing_installed(&s);
    let (m, r) = recipe(&s, base, "1.2.3", &format!(r#"{{"sha256":"{}"}}"#, hex(BINARY).to_uppercase()));
    apply(&s.sys, &plan(&s.sys, &m, &r, false).unwrap()).unwrap();
    assert_eq!(std::fs::read(s.home().join(".local/bin/claude")).unwrap(), BINARY);
}

#[test]
fn the_version_comes_from_its_url() {
    let s = Sandbox::new();
    let base = "https://latest.test";
    fake::serve(&format!("{base}/stable"), b"2.4.6\n");
    let (_, r) = recipe(&s, base, &format!("{base}/stable"), r#""none""#);
    let rel = resolve(&r).unwrap();
    assert_eq!((rel.version.as_str(), rel.platform.as_str()), ("2.4.6", "plat"));
    assert_eq!(rel.url, format!("{base}/2.4.6/plat/claude"));
    fake::serve(&format!("{base}/stable"), b"<html>oops</html>");
    assert!(resolve(&r).unwrap_err().to_string().contains("not a version"));
}

#[test]
fn a_bad_recipe_is_refused_at_load() {
    let s = Sandbox::new();
    let arch = std::env::consts::ARCH;
    let good = |v: &str, url: &str, dest: &str, verify: &str| {
        format!(
            r#"{{"label":"x","description":"d","install":[{{"kind":"release","version":"{v}","url":"{url}","platforms":{{"{arch}":"p"}},"dest":"{dest}","link":"~/.local/bin/x","verify":{verify}}}]}}"#
        )
    };
    let u = "https://h.test/{version}/x";
    let d = "~/.local/share/x/{version}";
    let fp = "A".repeat(40);
    let m = |url: &str, fp: &str| {
        format!(
            r#"{{"manifest":{{"url":"{url}","signature":"{url}","key":"https://h.test/k","fingerprint":"{fp}","checksum":"a"}}}}"#
        )
    };
    for body in [
        good("1.2.3", "http://h.test/x", d, r#""none""#),
        good("1.2.3", "https://h.test/{arch}", d, r#""none""#),
        good("1.2.3", u, "/usr/local/x", r#""none""#),
        good("1.2.3", u, "~/../x", r#""none""#),
        good("latest", u, d, r#""none""#),
        good("https://h.test/stable", u, d, &format!(r#"{{"sha256":"{}"}}"#, "a".repeat(64))),
        good("1.2.3", u, d, r#"{"sha256":"abc"}"#),
        good("1.2.3", u, d, &m("https://h.test/m", "ABC")),
        good("1.2.3", u, d, &m("http://h.test/m", &fp)),
        good("1.2.3", u, d, r#""maybe""#),
    ] {
        s.put(&s.repo().join("modules/tools/x/module.json"), &body);
        assert!(module::all(&s.sys).is_err(), "{body}");
    }
    s.put(&s.repo().join("modules/tools/x/module.json"), &good("1.2.3", u, d, &m("https://h.test/{version}/m", &fp)));
    assert!(module::all(&s.sys).is_ok());
}
