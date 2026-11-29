#![allow(clippy::disallowed_methods)]

use std::io::{Cursor, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use std::sync::Arc;

use super::*;
use crate::module;
use crate::sys::fs::{sha256, sha256_hex};
use crate::sys::net::fake;
use crate::sys::proc::RealRunner;
use crate::testing::Sandbox;
use crate::txn::op::{Action, Precheck, Stash};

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

fn no_terminal() -> Prompter {
    Prompter::non_interactive(false)
}

/// A module `claude` with one release recipe: `fields` is the JSON between
/// `"kind":"release"` and the platforms.
fn install(s: &Sandbox, fields: &str) -> (module::Module, Recipe) {
    let arch = std::env::consts::ARCH;
    let body = format!(
        r#"{{"label":"Claude","description":"d","install":[{{"kind":"release",{fields},
        "platforms":{{"{arch}":"plat","nope":"x"}}}}]}}"#
    );
    s.put(&s.repo().join("modules/tools/claude/module.json"), &body);
    let mut all = module::all(&s.sys).unwrap();
    let m = all.remove(0);
    let r = m.manifest.install[0].clone();
    (m, r)
}

/// Claude's shape: a version URL, one plain binary per version. `base` is a
/// URL prefix unique to the test.
fn recipe(s: &Sandbox, base: &str, verify: &str) -> (module::Module, Recipe) {
    fake::serve(&format!("{base}/stable"), b"1.2.3\n");
    let verify = if verify.is_empty() { String::new() } else { format!(r#","verify":{verify}"#) };
    install(
        s,
        &format!(
            r#""version":"{base}/stable","url":"{base}/{{version}}/{{platform}}/claude",
            "dest":"~/.local/share/claude/versions/{{version}}","links":{{"~/.local/bin/claude":"{{dir}}"}}{verify}"#
        ),
    )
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

/// Nothing at `link`, and nothing left under `versions`.
fn nothing_installed_at(s: &Sandbox, link: &str, versions: &str) {
    let home = s.home();
    assert!(home.join(link).symlink_metadata().is_err(), "{link} exists");
    let left: Vec<_> =
        std::fs::read_dir(home.join(versions)).into_iter().flatten().flatten().map(|e| e.file_name()).collect();
    assert!(left.is_empty(), "{left:?}");
}

fn nothing_installed(s: &Sandbox) {
    nothing_installed_at(s, ".local/bin/claude", ".local/share/claude/versions");
}

fn serve_signed(base: &str, sys: &Sys, key: &Key, signer: &Key, sum: &str) {
    let m = manifest(sum);
    fake::serve(&format!("{base}/key.asc"), &key.public(sys));
    fake::serve(&format!("{base}/1.2.3/manifest.json"), &m);
    fake::serve(&format!("{base}/1.2.3/manifest.json.sig"), &signer.sign(sys, &m));
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
}

fn err_of(r: Result<Vec<Op>>) -> String {
    format!("{:#}", r.unwrap_err())
}

// --- archives built in memory ------------------------------------------------

/// A tar header whose name and link are written raw, so that `..` and
/// absolute paths get in, which `tar::Header::set_path` refuses.
fn raw_header(name: &str, link: &str, size: u64, mode: u32, kind: tar::EntryType) -> tar::Header {
    let mut h = tar::Header::new_gnu();
    h.set_entry_type(kind);
    h.set_size(size);
    h.set_mode(mode);
    let old = h.as_old_mut();
    old.name[..name.len()].copy_from_slice(name.as_bytes());
    old.linkname[..link.len()].copy_from_slice(link.as_bytes());
    h.set_cksum();
    h
}

fn tar(entries: &[(&str, &[u8], u32)], links: &[(&str, &str)]) -> Vec<u8> {
    let mut b = tar::Builder::new(Vec::new());
    for (name, data, mode) in entries {
        b.append(&raw_header(name, "", data.len() as u64, *mode, tar::EntryType::Regular), *data).unwrap();
    }
    for (name, target) in links {
        b.append(&raw_header(name, target, 0, 0o777, tar::EntryType::Symlink), std::io::empty()).unwrap();
    }
    b.into_inner().unwrap()
}

fn tar_gz(entries: &[(&str, &[u8], u32)], links: &[(&str, &str)]) -> Vec<u8> {
    let mut e = flate2::write::GzEncoder::new(Vec::new(), flate2::Compression::fast());
    e.write_all(&tar(entries, links)).unwrap();
    e.finish().unwrap()
}

fn tar_xz(entries: &[(&str, &[u8], u32)]) -> Vec<u8> {
    let mut out = Vec::new();
    lzma_rs::xz_compress(&mut Cursor::new(tar(entries, &[])), &mut out).unwrap();
    out
}

fn zip(entries: &[(&str, &[u8])]) -> Vec<u8> {
    let mut w = zip::ZipWriter::new(Cursor::new(Vec::new()));
    let o = zip::write::SimpleFileOptions::default().compression_method(zip::CompressionMethod::Stored);
    for (name, data) in entries {
        w.start_file(*name, o.unix_permissions(0o755)).unwrap();
        w.write_all(data).unwrap();
    }
    w.finish().unwrap().into_inner()
}

const TOOL: &[u8] = b"#!/bin/sh\necho tool\n";

fn github_json(tag: &str, assets: &[(&str, &str, Option<&str>)]) -> String {
    let assets: Vec<_> = assets
        .iter()
        .map(|(name, url, digest)| {
            let digest = digest.map_or("null".to_owned(), |d| format!(r#""sha256:{d}""#));
            format!(r#"{{"name":"{name}","browser_download_url":"{url}","digest":{digest}}}"#)
        })
        .collect();
    format!(r#"{{"tag_name":"{tag}","assets":[{}]}}"#, assets.join(","))
}

/// A GitHub archive recipe over `repo` (unique to the test); `verify` is the
/// optional JSON after `"verify":`.
fn github(s: &Sandbox, repo: &str, asset: &str, links: &str, verify: &str) -> (module::Module, Recipe) {
    let verify = if verify.is_empty() { String::new() } else { format!(r#","verify":{verify}"#) };
    install(
        s,
        &format!(
            r#""version":{{"github":"{repo}"}},"asset":"{asset}",
            "dest":"~/.local/share/tool/{{version}}","links":{{{links}}}{verify}"#
        ),
    )
}

fn serve_github(repo: &str, tag: &str, asset: &str, body: &[u8], digest: Option<&str>) -> String {
    let url = format!("https://dl.test/{repo}/{asset}");
    fake::serve(
        &format!("https://api.github.com/repos/{repo}/releases/latest"),
        github_json(tag, &[(asset, &url, digest)]).as_bytes(),
    );
    fake::serve(&url, body);
    url
}

const TOOL_LINK: &str = r#""~/.local/bin/tool":"{dir}/bin/tool""#;

fn fetch_of(ops: &[Op]) -> &crate::txn::ops::release::ReleaseFetch {
    let Op::ReleaseFetch(f) = &ops[0] else { panic!("{ops:?}") };
    f
}

// --- signed manifests --------------------------------------------------------

#[test]
fn a_signed_manifest_installs_and_links() {
    let s = Sandbox::new();
    let sys = real(&s);
    let Some(key) = Key::new(&sys) else { return };
    let base = "https://good.test";
    serve_signed(base, &sys, &key, &key, &hex(BINARY));
    let (m, r) = recipe(&s, base, &manifest_verify(base, &key.fingerprint));

    let ops = plan(&sys, &m, &r, &no_terminal()).unwrap();
    apply(&sys, &ops).unwrap();
    let dest = s.home().join(".local/share/claude/versions/1.2.3");
    assert_eq!(std::fs::read(&dest).unwrap(), BINARY);
    assert_eq!(std::fs::metadata(&dest).unwrap().permissions().mode() & 0o777, 0o755);
    assert_eq!(std::fs::read_link(s.home().join(".local/bin/claude")).unwrap(), dest);
    // The scratch keyring is gone, and a second run has nothing to do.
    assert!(std::fs::read_dir(s.home().join(".cache/othala/release")).unwrap().next().is_none());
    for op in plan(&sys, &m, &r, &no_terminal()).unwrap() {
        assert_eq!(op.action().precheck(&sys).unwrap(), Precheck::AlreadyDone);
    }
}

#[test]
fn a_manifest_signed_by_another_key_installs_nothing() {
    let s = Sandbox::new();
    let sys = real(&s);
    let (Some(key), Some(other)) = (Key::new(&sys), Key::new(&sys)) else { return };
    let base = "https://other.test";
    serve_signed(base, &sys, &key, &other, &hex(BINARY));
    let (m, r) = recipe(&s, base, &manifest_verify(base, &key.fingerprint));
    let err = err_of(plan(&sys, &m, &r, &no_terminal()));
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
    let (m, r) = recipe(&s, base, &manifest_verify(base, &"AB".repeat(20)));
    let err = err_of(plan(&sys, &m, &r, &no_terminal()));
    assert!(err.contains("not signed by the pinned key") && err.contains("not ABAB"), "{err}");
    nothing_installed(&s);
}

#[test]
fn a_manifest_checksum_mismatch_installs_nothing() {
    let s = Sandbox::new();
    let sys = real(&s);
    let Some(key) = Key::new(&sys) else { return };
    let base = "https://badsum.test";
    serve_signed(base, &sys, &key, &key, &hex(b"something else"));
    let (m, r) = recipe(&s, base, &manifest_verify(base, &key.fingerprint));
    let ops = plan(&sys, &m, &r, &no_terminal()).unwrap();
    let err = format!("{:#}", apply(&sys, &ops).unwrap_err());
    assert!(err.contains("checksum mismatch"), "{err}");
    nothing_installed(&s);
}

#[test]
fn a_missing_manifest_asks_and_refuses_without_a_terminal() {
    let s = Sandbox::new();
    let sys = real(&s);
    let Some(key) = Key::new(&sys) else { return };
    let base = "https://nomanifest.test";
    fake::serve(&format!("{base}/key.asc"), &key.public(&sys));
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
    let (m, r) = recipe(&s, base, &manifest_verify(base, &key.fingerprint));
    for yes in [false, true] {
        let err = err_of(plan(&sys, &m, &r, &Prompter::non_interactive(yes)));
        assert!(err.contains("could not be downloaded") && err.contains("needs an answer"), "{err}");
    }
    nothing_installed(&s);
}

// --- checksum files ----------------------------------------------------------

fn checksums_recipe(s: &Sandbox, base: &str) -> (module::Module, Recipe) {
    recipe(s, base, &format!(r#"{{"checksums":"{base}/{{version}}/SHA256SUMS"}}"#))
}

#[test]
fn a_checksum_file_with_the_asset_verifies_it() {
    let s = Sandbox::new();
    let base = "https://sums.test";
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
    let sums = format!("{}  other\n{} *claude\n", hex(b"x"), hex(BINARY));
    fake::serve(&format!("{base}/1.2.3/SHA256SUMS"), sums.as_bytes());
    let (m, r) = checksums_recipe(&s, base);
    let ops = plan(&s.sys, &m, &r, &no_terminal()).unwrap();
    assert_eq!(fetch_of(&ops).sha256.as_deref(), Some(hex(BINARY).as_str()));
    apply(&s.sys, &ops).unwrap();
    assert_eq!(std::fs::read(s.home().join(".local/bin/claude")).unwrap(), BINARY);

    // A different download under the listed checksum installs nothing.
    let s = Sandbox::new();
    fake::serve(&format!("{base}/1.2.3/plat/claude"), b"tampered");
    let (m, r) = checksums_recipe(&s, base);
    let ops = plan(&s.sys, &m, &r, &no_terminal()).unwrap();
    assert!(format!("{:#}", apply(&s.sys, &ops).unwrap_err()).contains("checksum mismatch"));
    nothing_installed(&s);
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
}

#[test]
fn a_checksum_file_without_the_asset_asks_and_refuses_without_a_terminal() {
    let s = Sandbox::new();
    let base = "https://nolines.test";
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
    fake::serve(&format!("{base}/1.2.3/SHA256SUMS"), format!("{}  other\n", hex(b"x")).as_bytes());
    let (m, r) = checksums_recipe(&s, base);
    for yes in [false, true] {
        let err = err_of(plan(&s.sys, &m, &r, &Prompter::non_interactive(yes)));
        assert!(err.contains("no sha256 for claude") && err.contains("needs an answer"), "{err}");
    }
    nothing_installed(&s);
}

#[test]
fn a_missing_checksum_file_asks_and_refuses_without_a_terminal() {
    let s = Sandbox::new();
    // Nothing serves this host, so the fake answers 404.
    let (m, r) = checksums_recipe(&s, "https://nosums.test");
    let err = err_of(plan(&s.sys, &m, &r, &Prompter::non_interactive(true)));
    assert!(err.contains("SHA256SUMS could not be downloaded") && err.contains("needs an answer"), "{err}");
    nothing_installed(&s);
}

#[test]
fn a_bare_digest_file_is_a_checksum() {
    assert_eq!(checksum_of(&format!("{}\n", "AB".repeat(32)), "x"), Some("ab".repeat(32)));
    assert_eq!(checksum_of(&format!("{}  x\n", "ab".repeat(32)), "y"), None);
    assert_eq!(checksum_of("not a digest\n", "x"), None);
    let two = format!("{0}  a\n{1}  b\n", "11".repeat(32), "22".repeat(32));
    assert_eq!(checksum_of(&two, "b"), Some("22".repeat(32)));
    assert_eq!(checksum_of(&two, "c"), None);
}

// --- GitHub ------------------------------------------------------------------

#[test]
fn a_github_digest_verifies_the_asset() {
    let s = Sandbox::new();
    let archive = tar_gz(&[("bin/tool", TOOL, 0o755), ("share/note", b"n", 0o644)], &[]);
    serve_github("o/digest", "v25.5.31", "tool-plat.tar.gz", &archive, Some(&hex(&archive)));
    let (m, r) = github(&s, "o/digest", "tool-{platform}.tar.gz", TOOL_LINK, "");
    let rel = resolve(&r).unwrap();
    assert_eq!((rel.version.as_str(), rel.tag.as_str()), ("25.5.31", "v25.5.31"));

    let ops = plan(&s.sys, &m, &r, &no_terminal()).unwrap();
    assert_eq!(fetch_of(&ops).sha256.as_deref(), Some(hex(&archive).as_str()));
    apply(&s.sys, &ops).unwrap();
    let dir = s.home().join(".local/share/tool/25.5.31");
    assert_eq!(std::fs::read(dir.join("bin/tool")).unwrap(), TOOL);
    assert_eq!(std::fs::metadata(dir.join("bin/tool")).unwrap().permissions().mode() & 0o777, 0o755);
    assert_eq!(std::fs::read_link(s.home().join(".local/bin/tool")).unwrap(), dir.join("bin/tool"));
    for op in plan(&s.sys, &m, &r, &no_terminal()).unwrap() {
        assert_eq!(op.action().precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
    }
}

#[test]
fn a_github_digest_that_differs_installs_nothing() {
    let s = Sandbox::new();
    let archive = tar_gz(&[("bin/tool", TOOL, 0o755)], &[]);
    serve_github("o/baddigest", "v1.0.0", "tool-plat.tar.gz", &archive, Some(&hex(b"other")));
    let (m, r) = github(&s, "o/baddigest", "tool-{platform}.tar.gz", TOOL_LINK, "");
    let ops = plan(&s.sys, &m, &r, &no_terminal()).unwrap();
    assert!(format!("{:#}", apply(&s.sys, &ops).unwrap_err()).contains("checksum mismatch"));
    nothing_installed_at(&s, ".local/bin/tool", ".local/share/tool");
}

#[test]
fn a_github_asset_without_a_digest_installs_unverified() {
    let s = Sandbox::new();
    let archive = tar_gz(&[("bin/tool", TOOL, 0o755)], &[]);
    serve_github("o/nodigest", "v1.0.0", "tool-plat.tar.gz", &archive, None);
    let (m, r) = github(&s, "o/nodigest", "tool-{platform}.tar.gz", TOOL_LINK, "");
    let ops = plan(&s.sys, &m, &r, &no_terminal()).unwrap();
    assert_eq!(fetch_of(&ops).sha256, None);
    apply(&s.sys, &ops).unwrap();
    assert!(s.home().join(".local/bin/tool").exists());
}

#[test]
fn a_github_release_without_the_named_asset_is_refused() {
    let s = Sandbox::new();
    serve_github("o/noasset", "v1.0.0", "tool-other.tar.gz", b"x", None);
    let (_, r) = github(&s, "o/noasset", "tool-{platform}.tar.gz", TOOL_LINK, "");
    let err = format!("{:#}", resolve(&r).unwrap_err());
    assert!(err.contains("no asset named tool-plat.tar.gz"), "{err}");
}

#[test]
fn a_github_url_template_finds_the_digest_by_url() {
    let s = Sandbox::new();
    let archive = tar_gz(&[("bin/tool", TOOL, 0o755)], &[]);
    let url = serve_github("o/byurl", "v2.0.0", "tool-plat.tar.gz", &archive, Some(&hex(&archive)));
    let (_, r) = install(
        &s,
        &format!(
            r#""version":{{"github":"o/byurl"}},"url":"{}","dest":"~/.local/share/tool/{{version}}",
            "links":{{{TOOL_LINK}}}"#,
            url.replace("tool-plat", "tool-{platform}")
        ),
    );
    assert_eq!(resolve(&r).unwrap().digest, Some(hex(&archive)));
}

#[test]
fn a_github_checksums_file_uses_the_tag() {
    let s = Sandbox::new();
    let archive = tar_gz(&[("bin/tool", TOOL, 0o755)], &[]);
    serve_github("o/tagsums", "v3.1.0", "tool-plat.tar.gz", &archive, None);
    fake::serve(
        "https://dl.test/o/tagsums/v3.1.0/SHA256SUMS",
        format!("{}  tool-plat.tar.gz\n", hex(&archive)).as_bytes(),
    );
    let (m, r) = github(
        &s,
        "o/tagsums",
        "tool-{platform}.tar.gz",
        TOOL_LINK,
        r#"{"checksums":"https://dl.test/o/tagsums/{tag}/SHA256SUMS"}"#,
    );
    let ops = plan(&s.sys, &m, &r, &no_terminal()).unwrap();
    assert_eq!(fetch_of(&ops).sha256.as_deref(), Some(hex(&archive).as_str()));
}

// --- archives ----------------------------------------------------------------

fn install_archive(s: &Sandbox, repo: &str, asset: &str, body: &[u8]) -> Result<()> {
    serve_github(repo, "v1.0.0", asset, body, Some(&hex(body)));
    let (m, r) = github(s, repo, &asset.replace("plat", "{platform}"), TOOL_LINK, "");
    apply(&s.sys, &plan(&s.sys, &m, &r, &no_terminal())?)
}

#[test]
fn tar_xz_and_zip_unpack() {
    let s = Sandbox::new();
    install_archive(&s, "o/xz", "tool-plat.tar.xz", &tar_xz(&[("bin/tool", TOOL, 0o755)])).unwrap();
    assert_eq!(std::fs::read(s.home().join(".local/share/tool/1.0.0/bin/tool")).unwrap(), TOOL);
    let s = Sandbox::new();
    install_archive(&s, "o/zip", "tool-plat.zip", &zip(&[("bin/tool", TOOL)])).unwrap();
    assert_eq!(std::fs::read(s.home().join(".local/share/tool/1.0.0/bin/tool")).unwrap(), TOOL);
}

fn gz(body: &[u8]) -> Vec<u8> {
    let mut e = flate2::write::GzEncoder::new(Vec::new(), flate2::Compression::fast());
    e.write_all(body).unwrap();
    e.finish().unwrap()
}

fn gz_recipe(s: &Sandbox, repo: &str, asset: &str, body: &[u8], digest: &str) -> (module::Module, Recipe) {
    serve_github(repo, "v1.0.0", asset, body, Some(digest));
    install(
        s,
        &format!(
            r#""version":{{"github":"{repo}"}},"asset":"{}",
            "dest":"~/.local/share/tool/{{version}}","links":{{"~/.local/bin/tool":"{{dir}}"}}"#,
            asset.replace("plat", "{platform}")
        ),
    )
}

#[test]
fn a_bare_gz_installs_an_executable() {
    let s = Sandbox::new();
    let body = gz(TOOL);
    let (m, r) = gz_recipe(&s, "o/gz", "tool-plat.gz", &body, &hex(&body));
    let ops = plan(&s.sys, &m, &r, &no_terminal()).unwrap();
    apply(&s.sys, &ops).unwrap();
    let file = s.home().join(".local/share/tool/1.0.0");
    assert_eq!(std::fs::read(&file).unwrap(), TOOL);
    assert_eq!(std::fs::metadata(&file).unwrap().permissions().mode() & 0o777, 0o755);
    assert_eq!(std::fs::read_link(s.home().join(".local/bin/tool")).unwrap(), file);
    for op in plan(&s.sys, &m, &r, &no_terminal()).unwrap() {
        assert_eq!(op.action().precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
    }
}

#[test]
fn a_bare_gz_with_a_wrong_digest_installs_nothing() {
    let s = Sandbox::new();
    let (m, r) = gz_recipe(&s, "o/badgz", "tool-plat.gz", &gz(TOOL), &hex(b"other"));
    let ops = plan(&s.sys, &m, &r, &no_terminal()).unwrap();
    assert!(format!("{:#}", apply(&s.sys, &ops).unwrap_err()).contains("checksum mismatch"));
    nothing_installed_at(&s, ".local/bin/tool", ".local/share/tool");
}

#[test]
fn a_tar_gz_is_still_an_archive() {
    let s = Sandbox::new();
    let (m, r) = github(&s, "o/stillarchive", "tool-{platform}.tar.gz", TOOL_LINK, "");
    let body = tar_gz(&[("bin/tool", TOOL, 0o755)], &[]);
    serve_github("o/stillarchive", "v1.0.0", "tool-plat.tar.gz", &body, Some(&hex(&body)));
    let ops = plan(&s.sys, &m, &r, &no_terminal()).unwrap();
    assert!(!fetch_of(&ops).gunzip && fetch_of(&ops).format == Some(Format::TarGz));
    apply(&s.sys, &ops).unwrap();
    assert_eq!(std::fs::read(s.home().join(".local/share/tool/1.0.0/bin/tool")).unwrap(), TOOL);
}

#[test]
fn an_entry_escaping_the_directory_installs_nothing() {
    let escapes: Vec<(&str, Vec<u8>)> = vec![
        ("tar-dotdot", tar_gz(&[("bin/tool", TOOL, 0o755), ("../evil", b"x", 0o644)], &[])),
        ("tar-abs", tar_gz(&[("/tmp/evil", b"x", 0o644)], &[])),
        ("tar-link-out", tar_gz(&[], &[("bin", "../../../etc")])),
        ("tar-link-abs", tar_gz(&[], &[("bin", "/etc")])),
        ("tar-link-after", tar_gz(&[], &[("a", "x/../../y")])),
        ("tar-through-link", tar_gz(&[("bin/tool", TOOL, 0o755)], &[("bin", ".")])),
        ("zip-dotdot", zip(&[("bin/tool", TOOL), ("../evil", b"x")])),
    ];
    for (repo, body) in escapes {
        let s = Sandbox::new();
        let asset = if repo.starts_with("zip") { "tool-plat.zip" } else { "tool-plat.tar.gz" };
        assert!(install_archive(&s, &format!("o/{repo}"), asset, &body).is_err(), "{repo} installed");
        nothing_installed_at(&s, ".local/bin/tool", ".local/share/tool");
        assert!(!s.home().join("evil").exists() && !s.home().join(".local/share/evil").exists(), "{repo}");
    }
}

#[test]
fn a_link_to_a_file_the_archive_lacks_is_refused() {
    let s = Sandbox::new();
    let err =
        install_archive(&s, "o/lacks", "tool-plat.tar.gz", &tar_gz(&[("bin/other", TOOL, 0o755)], &[])).unwrap_err();
    assert!(format!("{err:#}").contains("no bin/tool"), "{err:#}");
    nothing_installed_at(&s, ".local/bin/tool", ".local/share/tool");
}

#[test]
fn an_inner_link_inside_the_directory_is_kept() {
    let s = Sandbox::new();
    let body = tar_gz(
        &[("lib/real", b"r", 0o644), ("bin/tool", TOOL, 0o755)],
        &[("lib/alias", "real"), ("bin/lib", "../lib")],
    );
    install_archive(&s, "o/inner", "tool-plat.tar.gz", &body).unwrap();
    let dir = s.home().join(".local/share/tool/1.0.0");
    assert_eq!(std::fs::read_link(dir.join("lib/alias")).unwrap(), Path::new("real"));
    assert_eq!(std::fs::read_link(dir.join("bin/lib")).unwrap(), Path::new("../lib"));
}

// --- versions ----------------------------------------------------------------

#[test]
fn a_newer_version_moves_the_link_and_removes_the_old_one() {
    let s = Sandbox::new();
    let base = "https://newer.test";
    let sys = real(&s);
    let old = Path::new(s.home()).join(".local/share/claude/versions/1.0.0");
    s.put(&old, "old");
    s.put(&s.home().join(".local/bin/.keep"), "");
    s.symlink(old.to_str().unwrap(), &s.home().join(".local/bin/claude"));
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
    let (m, r) = recipe(&s, base, "");
    let ops = plan(&sys, &m, &r, &no_terminal()).unwrap();
    assert!(matches!(ops.last(), Some(Op::ReleasePrune(_))));
    apply(&sys, &ops).unwrap();
    let new = s.home().join(".local/share/claude/versions/1.2.3");
    assert_eq!(std::fs::read_link(s.home().join(".local/bin/claude")).unwrap(), new);
    assert!(!old.exists());
    assert_eq!(std::fs::read(&new).unwrap(), BINARY);
}

#[test]
fn removing_the_old_version_can_be_rolled_back() {
    let s = Sandbox::new();
    let old = Loc::new(Root::Home, ".local/share/claude/versions/1.0.0").unwrap();
    s.put(&s.home().join(".local/share/claude/versions/1.0.0/bin"), "old");
    let op = crate::txn::ops::release::ReleasePrune { old: old.clone() };
    let stash = Stash { dir: Loc::new(Root::State, "txn/t").unwrap(), index: 0 };
    let undo = op.prepare(&s.sys, &stash).unwrap();
    op.apply(&s.sys, &undo).unwrap();
    op.verify(&s.sys).unwrap();
    op.revert(&s.sys, &undo).unwrap();
    assert_eq!(std::fs::read_to_string(s.home().join(".local/share/claude/versions/1.0.0/bin")).unwrap(), "old");
}

#[test]
fn an_unrelated_link_target_is_not_removed() {
    let s = Sandbox::new();
    let base = "https://unrelated.test";
    let other = s.home().join(".local/share/claude/versions/keep-me");
    s.put(&other, "x");
    s.put(&s.home().join(".local/bin/.keep"), "");
    s.symlink(other.to_str().unwrap(), &s.home().join(".local/bin/claude"));
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
    let (m, r) = recipe(&s, base, "");
    apply(&s.sys, &plan(&s.sys, &m, &r, &no_terminal()).unwrap()).unwrap();
    assert!(other.exists());
}

#[test]
fn no_verification_at_all_installs_with_a_warning() {
    let s = Sandbox::new();
    let base = "https://none.test";
    fake::serve(&format!("{base}/1.2.3/plat/claude"), BINARY);
    let (m, r) = recipe(&s, base, "");
    let ops = plan(&s.sys, &m, &r, &no_terminal()).unwrap();
    assert_eq!(fetch_of(&ops).sha256, None);
    apply(&s.sys, &ops).unwrap();
    assert_eq!(std::fs::read(s.home().join(".local/bin/claude")).unwrap(), BINARY);
}

#[test]
fn the_version_comes_from_its_url() {
    let s = Sandbox::new();
    let base = "https://latest.test";
    let (_, r) = recipe(&s, base, "");
    fake::serve(&format!("{base}/stable"), b"2.4.6\n");
    let rel = resolve(&r).unwrap();
    assert_eq!((rel.version.as_str(), rel.platform.as_str()), ("2.4.6", "plat"));
    assert_eq!(rel.url, format!("{base}/2.4.6/plat/claude"));
    assert_eq!(rel.links[0].1, "");
    fake::serve(&format!("{base}/stable"), b"<html>oops</html>");
    assert!(resolve(&r).unwrap_err().to_string().contains("not a version"));
}

#[test]
#[allow(clippy::many_single_char_names)]
fn a_bad_recipe_is_refused_at_load() {
    let s = Sandbox::new();
    let arch = std::env::consts::ARCH;
    let good = |version: &str, asset: &str, dest: &str, links: &str, verify: &str| {
        format!(
            r#"{{"label":"x","description":"d","install":[{{"kind":"release","version":{version},{asset},"platforms":{{"{arch}":"p"}},"dest":"{dest}","links":{links}{verify}}}]}}"#
        )
    };
    let v = r#""https://h.test/stable""#;
    let gh = r#"{"github":"o/r"}"#;
    let u = r#""url":"https://h.test/{version}/x""#;
    let d = "~/.local/share/x/{version}";
    let l = r#"{"~/.local/bin/x":"{dir}"}"#;
    let fp = "A".repeat(40);
    let m = |url: &str, fp: &str| {
        format!(
            r#","verify":{{"manifest":{{"url":"{url}","signature":"{url}","key":"https://h.test/k","fingerprint":"{fp}","checksum":"a"}}}}"#
        )
    };
    for body in [
        good(v, r#""url":"http://h.test/x""#, d, l, ""),
        good(v, r#""url":"https://h.test/{arch}""#, d, l, ""),
        good(v, u, "/usr/local/x", l, ""),
        good(v, u, "~/../x", l, ""),
        good(v, u, "~/.local/share/x", l, ""),
        good(r#""1.2.3""#, u, d, l, ""),
        good(r#"{"github":"nope"}"#, u, d, l, ""),
        good(v, r#""asset":"x.zip""#, d, l, ""),
        good(gh, r#""asset":"x","url":"https://h.test/x""#, d, l, ""),
        good(gh, "\"extra\":1", d, l, ""),
        good(v, u, d, "{}", ""),
        good(v, u, d, r#"{"/bin/x":"{dir}"}"#, ""),
        good(v, u, d, r#"{"~/.local/bin/x":"/opt/x"}"#, ""),
        good(v, u, d, r#"{"~/.local/bin/x":"{dir}/../x"}"#, ""),
        good(v, u, d, r#"{"~/.local/bin/x":"{dir}x"}"#, ""),
        good(v, u, d, l, r#","verify":{"sha256":"abc"}"#),
        good(v, u, d, l, r#","verify":"none""#),
        good(v, u, d, l, r#","verify":{"checksums":"http://h.test/s"}"#),
        good(v, u, d, l, &m("https://h.test/m", "ABC")),
        good(v, u, d, l, &m("http://h.test/m", &fp)),
    ] {
        s.put(&s.repo().join("modules/tools/x/module.json"), &body);
        assert!(module::all(&s.sys).is_err(), "{body}");
    }
    for ok in [
        good(v, u, d, l, &m("https://h.test/{version}/m", &fp)),
        good(
            gh,
            r#""asset":"x-{platform}.tar.gz""#,
            d,
            r#"{"~/.local/bin/x":"{dir}/x-{platform}/x"}"#,
            r#","verify":{"checksums":"https://h.test/{tag}/SUMS"}"#,
        ),
    ] {
        s.put(&s.repo().join("modules/tools/x/module.json"), &ok);
        module::all(&s.sys).unwrap();
    }
}
