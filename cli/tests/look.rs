//! The look engine end to end, against this checkout's looks, schemes and
//! templates, in a throwaway HOME. Every program a reload would reach is a
//! stub earlier on PATH, so the running session is never touched.
#![allow(clippy::disallowed_methods, clippy::disallowed_types, clippy::unwrap_used)]

use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};

use assert_cmd::Command;
use predicates::prelude::*;

struct Env {
    t: tempfile::TempDir,
}

impl Env {
    fn new() -> Self {
        let t = tempfile::tempdir().unwrap();
        for d in ["home", "stubs", "run"] {
            std::fs::create_dir_all(t.path().join(d)).unwrap();
        }
        for (cmd, status) in [("gsettings", 0), ("hyprctl", 0), ("makoctl", 0), ("pkill", 0), ("bat", 0), ("pgrep", 1)]
        {
            let p = t.path().join("stubs").join(cmd);
            std::fs::write(&p, format!("#!/bin/sh\nexit {status}\n")).unwrap();
            std::fs::set_permissions(&p, std::fs::Permissions::from_mode(0o755)).unwrap();
        }
        Self { t }
    }

    fn home(&self) -> PathBuf {
        self.t.path().join("home")
    }

    fn state(&self, rel: &str) -> PathBuf {
        self.home().join(".local/state/othala").join(rel)
    }

    fn othala(&self) -> Command {
        let repo = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap();
        let path = std::env::var_os("PATH").unwrap_or_default();
        let mut paths = vec![self.t.path().join("stubs")];
        paths.extend(std::env::split_paths(&path));
        let mut c = Command::cargo_bin("othala").unwrap();
        c.env_clear()
            .env("HOME", self.home())
            .env("PATH", std::env::join_paths(paths).unwrap())
            .env("XDG_RUNTIME_DIR", self.t.path().join("run"))
            .env("TMUX_TMPDIR", self.t.path().join("run"))
            .env("OTHALA_ROOT", repo)
            .env("LANG", "C")
            .env("NO_COLOR", "1");
        c
    }
}

/// `othala diff --json`, the look rows only: the sandbox has no links.
fn look_drift(e: &Env) -> Vec<serde_json::Value> {
    let d = e.othala().args(["diff", "--json"]).assert().success().get_output().stdout.clone();
    let rows: Vec<serde_json::Value> = serde_json::from_slice(&d).unwrap();
    rows.into_iter().filter(|r| r["area"] == "look").collect()
}

#[test]
fn nothing_to_show_before_a_look_is_applied() {
    let e = Env::new();
    e.othala()
        .args(["look", "show"])
        .assert()
        .code(1)
        .stderr(predicate::str::ends_with("error: no look is active; run othala look use <name>\n"));
    e.othala()
        .args(["emit", "foot", "--stdout"])
        .assert()
        .code(1)
        .stderr(predicate::str::contains("hint: run othala look use"));
    assert!(!e.home().join(".config/othala").exists(), "reading must not create directories");
}

#[test]
fn use_show_diff_and_overrides() {
    let e = Env::new();
    e.othala().args(["look", "use", "ember", "--dry-run"]).assert().success();
    assert!(!e.state("look.json").exists(), "a dry run writes nothing");

    e.othala()
        .args(["look", "use", "ember"])
        .assert()
        .success()
        .stderr(predicate::str::contains("info: look ember applied"));
    let state: serde_json::Value = serde_json::from_slice(&std::fs::read(e.state("look.json")).unwrap()).unwrap();
    assert_eq!(state["look"], "ember");
    assert!(e.state("generated/foot.ini").is_file());
    assert!(e.state("looks.json").is_file());

    e.othala().args(["look", "show"]).assert().success().stdout(predicate::str::starts_with("look:      "));
    let list = e.othala().args(["look", "list", "--json"]).assert().success().get_output().stdout.clone();
    let rows: serde_json::Value = serde_json::from_slice(&list).unwrap();
    assert!(rows.as_array().unwrap().iter().any(|r| r["look"] == "ember" && r["active"] == true));

    // Applying it again changes nothing, and nothing has drifted.
    let before = std::fs::read(e.state("look.json")).unwrap();
    e.othala().args(["look", "reapply"]).assert().success();
    assert_eq!(std::fs::read(e.state("look.json")).unwrap(), before, "a reapply keeps the stamp");
    assert!(look_drift(&e).is_empty());

    // A generated file edited by hand is drift, and a reapply puts it back.
    let foot = e.state("generated/foot.ini");
    let rendered = std::fs::read(&foot).unwrap();
    std::fs::write(&foot, "mine\n").unwrap();
    e.othala()
        .arg("diff")
        .assert()
        .success()
        .stdout(predicate::str::contains("~ look ~/.local/state/othala/generated/foot.ini"));
    let rows = look_drift(&e);
    assert_eq!(rows.len(), 1);
    assert_eq!(rows[0]["change"], "update");
    e.othala().args(["emit", "foot"]).assert().success().stderr(predicate::str::contains("info: emitted foot"));
    assert_eq!(std::fs::read(&foot).unwrap(), rendered);

    // Overrides land in local.toml and in the resolved look.
    e.othala().args(["look", "set", "shape.radius", "3"]).assert().success();
    let local = std::fs::read_to_string(e.home().join(".config/othala/local.toml")).unwrap();
    assert!(local.ends_with("[overrides.shape]\nradius = 3\n"), "{local}");
    let state: serde_json::Value = serde_json::from_slice(&std::fs::read(e.state("look.json")).unwrap()).unwrap();
    assert_eq!(state["shape"]["radius"], 3);
    e.othala().args(["look", "set", "nope", "1"]).assert().code(1).stderr(predicate::str::contains("error: "));
    e.othala().args(["look", "unset", "--all"]).assert().success();
    let state: serde_json::Value = serde_json::from_slice(&std::fs::read(e.state("look.json")).unwrap()).unwrap();
    assert_ne!(state["shape"]["radius"], 3);
}

#[test]
fn unknown_looks_are_refused_before_anything_is_written() {
    let e = Env::new();
    e.othala().args(["look", "use", "../etc"]).assert().code(2);
    e.othala().args(["look", "use", "nosuchlook"]).assert().code(1).stderr(predicate::str::contains("error: "));
    assert!(!e.state("look.json").exists());
}

#[test]
fn the_checkout_is_consistent() {
    Env::new()
        .othala()
        .args(["look", "check"])
        .assert()
        .success()
        .stderr("info: schemes, looks and the wallpaper manifest are consistent\n");
}
