//! The theme engine end to end, against the presets, schemes and templates in
//! tests/fixtures/config, in a throwaway HOME. Every program a reload would reach is a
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
        let local = t.path().join("home/.config/othala");
        std::fs::create_dir_all(&local).unwrap();
        std::fs::write(
            local.join("local.toml"),
            "[modules]\nenabled = [\"hyprland\", \"bat\", \"btop\", \"foot\", \"librewolf\", \"mpv\", \"nvim\", \"starship\", \"task\", \"tmux\"]\n",
        )
        .unwrap();
        Self { t }
    }

    fn home(&self) -> PathBuf {
        self.t.path().join("home")
    }

    fn state(&self, rel: &str) -> PathBuf {
        self.home().join(".local/state/othala").join(rel)
    }

    fn othala(&self) -> Command {
        let repo = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/config");
        let path = std::env::var_os("PATH").unwrap_or_default();
        let mut paths = vec![self.t.path().join("stubs")];
        paths.extend(std::env::split_paths(&path));
        let mut c = Command::cargo_bin("othala").unwrap();
        c.env_clear()
            .env("HOME", self.home())
            .env("PATH", std::env::join_paths(paths).unwrap())
            .env("XDG_RUNTIME_DIR", self.t.path().join("run"))
            .env("TMUX_TMPDIR", self.t.path().join("run"))
            .env("OTHALA_ROOT", &repo)
            .env("LANG", "C")
            .env("NO_COLOR", "1");
        c
    }
}

/// `othala diff --json`, the theme rows only: the sandbox has no links.
fn theme_drift(e: &Env) -> Vec<serde_json::Value> {
    let d = e.othala().args(["diff", "--json"]).assert().success().get_output().stdout.clone();
    let rows: Vec<serde_json::Value> = serde_json::from_slice(&d).unwrap();
    rows.into_iter().filter(|r| r["area"] == "theme").collect()
}

#[test]
fn nothing_to_show_before_a_preset_is_applied() {
    let e = Env::new();
    e.othala()
        .args(["theme", "show"])
        .assert()
        .code(1)
        .stderr(predicate::str::ends_with("error: no preset is active; run othala preset use <name>\n"));
    e.othala()
        .args(["emit", "foot", "--stdout"])
        .assert()
        .code(1)
        .stderr(predicate::str::contains("hint: run othala preset use"));
    let made: Vec<_> = std::fs::read_dir(e.home().join(".config/othala")).unwrap().collect();
    assert_eq!(made.len(), 1, "reading must create nothing beside the local.toml the test wrote");
    assert!(!e.home().join(".local/state/othala").exists(), "reading must not create directories");
}

#[test]
fn use_show_diff_and_overrides() {
    let e = Env::new();
    e.othala().args(["preset", "use", "ember", "--dry-run"]).assert().success();
    assert!(!e.state("theme.json").exists(), "a dry run writes nothing");

    e.othala()
        .args(["preset", "use", "ember"])
        .assert()
        .success()
        .stderr(predicate::str::contains("info: preset ember applied"));
    let state: serde_json::Value = serde_json::from_slice(&std::fs::read(e.state("theme.json")).unwrap()).unwrap();
    assert_eq!(state["schema"], 2);
    assert_eq!(state["preset"], "ember");
    assert!(state.get("layout").is_none() && state.get("theme").is_none());
    assert!(e.state("generated/foot.ini").is_file());
    assert!(e.state("themes.json").is_file());

    e.othala().args(["theme", "show"]).assert().success().stdout(predicate::str::starts_with("preset:    "));
    let list = e.othala().args(["preset", "list", "--json"]).assert().success().get_output().stdout.clone();
    let rows: serde_json::Value = serde_json::from_slice(&list).unwrap();
    assert!(
        rows.as_array().unwrap().iter().any(|r| r["preset"] == "ember" && r["shipped"] == true && r["active"] == true)
    );

    // Applying it again changes nothing, and nothing has drifted.
    let before = std::fs::read(e.state("theme.json")).unwrap();
    e.othala().args(["theme", "reapply"]).assert().success();
    assert_eq!(std::fs::read(e.state("theme.json")).unwrap(), before, "a reapply keeps the stamp");
    assert!(theme_drift(&e).is_empty());

    // A generated file edited by hand is drift, and a reapply puts it back.
    let foot = e.state("generated/foot.ini");
    let rendered = std::fs::read(&foot).unwrap();
    std::fs::write(&foot, "mine\n").unwrap();
    e.othala()
        .arg("diff")
        .assert()
        .success()
        .stdout(predicate::str::contains("~ theme ~/.local/state/othala/generated/foot.ini"));
    let rows = theme_drift(&e);
    assert_eq!(rows.len(), 1);
    assert_eq!(rows[0]["change"], "update");
    e.othala().args(["emit", "foot"]).assert().success().stderr(predicate::str::contains("info: emitted foot"));
    assert_eq!(std::fs::read(&foot).unwrap(), rendered);

    // A catalogue entry renders from stdin, which is how the shell previews
    // a theme it has not applied, and nothing is written.
    let catalogue: serde_json::Value = serde_json::from_slice(&std::fs::read(e.state("themes.json")).unwrap()).unwrap();
    assert!(catalogue.get("themes").is_none());
    let entry = &catalogue["presets"][0];
    assert_eq!(entry["shipped"], true);
    e.othala()
        .args(["emit", "foot", "--stdout", "--stdin"])
        .write_stdin(entry.to_string())
        .assert()
        .success()
        .stdout(predicate::str::contains(format!("({})", entry["preset"].as_str().unwrap())));
    assert_eq!(std::fs::read(&foot).unwrap(), rendered);

    // Overrides land in local.toml and in the resolved theme.
    e.othala().args(["theme", "set", "shape.radius", "3"]).assert().success();
    let local = std::fs::read_to_string(e.home().join(".config/othala/local.toml")).unwrap();
    assert!(local.ends_with("[overrides.shape]\nradius = 3\n"), "{local}");
    let state: serde_json::Value = serde_json::from_slice(&std::fs::read(e.state("theme.json")).unwrap()).unwrap();
    assert_eq!(state["shape"]["radius"], 3);
    e.othala()
        .args(["theme", "set", "layout.bar_screens", "primary"])
        .assert()
        .code(1)
        .stderr(predicate::str::contains("the layout moved to the shell"));
    e.othala().args(["theme", "set", "nope", "1"]).assert().code(1).stderr(predicate::str::contains("error: "));
    e.othala().args(["theme", "unset", "--all"]).assert().success();
    let state: serde_json::Value = serde_json::from_slice(&std::fs::read(e.state("theme.json")).unwrap()).unwrap();
    assert_ne!(state["shape"]["radius"], 3);
}

#[test]
fn unknown_presets_are_refused_before_anything_is_written() {
    let e = Env::new();
    e.othala().args(["preset", "use", "../etc"]).assert().code(2);
    e.othala().args(["preset", "use", "nosuchlook"]).assert().code(1).stderr(predicate::str::contains("error: "));
    assert!(!e.state("theme.json").exists());
}

#[test]
fn the_fixture_is_consistent() {
    Env::new()
        .othala()
        .args(["theme", "check"])
        .assert()
        .success()
        .stderr("info: schemes, presets and the wallpaper manifest are consistent\n");
}

fn local_toml(e: &Env) -> String {
    std::fs::read_to_string(e.home().join(".config/othala/local.toml")).unwrap()
}

#[test]
fn using_a_shipped_preset_clears_the_overrides_and_pins_it() {
    let e = Env::new();
    e.othala().args(["preset", "use", "ember"]).assert().success();
    e.othala().args(["theme", "set", "shape.radius", "3"]).assert().success();
    assert!(local_toml(&e).contains("[overrides.shape]"));

    e.othala().args(["preset", "use", "nocturne"]).assert().success();
    let local = local_toml(&e);
    assert!(local.contains("preset = \"nocturne\"\n"), "{local}");
    assert!(!local.contains("radius"), "{local}");
    let state: serde_json::Value = serde_json::from_slice(&std::fs::read(e.state("theme.json")).unwrap()).unwrap();
    assert_eq!(state["preset"], "nocturne");
    assert_ne!(state["shape"]["radius"], 3);
}

#[test]
fn shipped_presets_cannot_be_saved_over_or_removed() {
    let e = Env::new();
    e.othala().args(["preset", "use", "ember"]).assert().success();
    e.othala()
        .args(["preset", "save", "ember"])
        .assert()
        .code(1)
        .stderr(predicate::str::contains("error: ember is a shipped preset"));
    e.othala()
        .args(["preset", "rm", "ember"])
        .assert()
        .code(1)
        .stderr(predicate::str::contains("error: ember is a shipped preset"));
    assert!(!e.home().join(".config/othala/presets").exists());

    e.othala().args(["preset", "save", "mine"]).assert().success();
    let list = e.othala().args(["preset", "list"]).assert().success().get_output().stdout.clone();
    let list = String::from_utf8(list).unwrap();
    assert!(list.contains("* mine") && list.contains("* ember"), "{list}");
    e.othala().args(["preset", "rm", "mine"]).assert().success();
}

#[test]
fn an_old_local_toml_still_resolves_and_is_rewritten() {
    let e = Env::new();
    std::fs::create_dir_all(e.home().join(".config/othala")).unwrap();
    std::fs::write(
        e.home().join(".config/othala/local.toml"),
        "theme = \"nocturne\"\n\n[overrides.shape]\nradius = 3\n\n[overrides.layout]\nbar = \"top\"\n",
    )
    .unwrap();
    let out = e.othala().args(["theme", "reapply"]).assert().success().get_output().stderr.clone();
    let out = String::from_utf8(out).unwrap();
    assert_eq!(out.matches("overrides.layout").count(), 1, "{out}");
    let state: serde_json::Value = serde_json::from_slice(&std::fs::read(e.state("theme.json")).unwrap()).unwrap();
    assert_eq!((state["preset"].as_str(), state["shape"]["radius"].as_i64()), (Some("nocturne"), Some(3)));
    assert!(state.get("layout").is_none());
    assert!(local_toml(&e).starts_with("theme = "), "reading does not rewrite");

    e.othala().args(["theme", "set", "shape.radius", "4"]).assert().success();
    let local = local_toml(&e);
    assert!(local.starts_with("preset = \"nocturne\"\n"), "{local}");
    assert!(!local.contains("theme"), "{local}");
}

fn state_json(e: &Env) -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(e.state("theme.json")).unwrap()).unwrap()
}

#[test]
fn a_copied_scheme_is_edited_and_used() {
    let e = Env::new();
    e.othala().args(["preset", "use", "ember"]).assert().success();
    e.othala().args(["scheme", "copy", "ember-dark", "mine"]).assert().success();
    let file = e.home().join(".config/othala/schemes/mine.json");
    let copy: serde_json::Value = serde_json::from_slice(&std::fs::read(&file).unwrap()).unwrap();
    assert_eq!(copy["name"], "mine");

    e.othala().args(["scheme", "set", "mine", "primary", "#FF0066", "base", "ash_high"]).assert().success();
    e.othala().args(["theme", "set", "scheme", "mine"]).assert().success();
    let state = state_json(&e);
    assert_eq!((state["scheme"].as_str(), state["colors"]["primary"].as_str()), (Some("mine"), Some("#ff0066")));

    // Editing the scheme in use reapplies it; the catalogue follows.
    e.othala().args(["scheme", "set", "mine", "primary", "#00ff66"]).assert().success();
    assert_eq!(state_json(&e)["colors"]["primary"], "#00ff66");
    let catalogue: serde_json::Value = serde_json::from_slice(&std::fs::read(e.state("themes.json")).unwrap()).unwrap();
    let mine = catalogue["schemes"].as_array().unwrap().iter().find(|s| s["scheme"] == "mine").unwrap();
    assert_eq!((mine["user"].clone(), mine["colors"]["primary"].clone()), (true.into(), "#00ff66".into()));
    assert_eq!(mine["palette"]["ember"], "#f2824c");
    let shipped = catalogue["schemes"].as_array().unwrap().iter().find(|s| s["scheme"] == "ember-dark").unwrap();
    assert_eq!(shipped["user"], false);

    let list = e.othala().args(["scheme", "list", "--json"]).assert().success().get_output().stdout.clone();
    let rows: serde_json::Value = serde_json::from_slice(&list).unwrap();
    let row = |n: &str| rows.as_array().unwrap().iter().find(|r| r["scheme"] == n).unwrap().clone();
    assert_eq!((row("mine")["active"].clone(), row("mine")["user"].clone()), (true.into(), true.into()));
    assert_eq!((row("ember-dark")["active"].clone(), row("ember-dark")["user"].clone()), (false.into(), false.into()));
    assert_eq!(row("nocturne-dark")["variant"], "dark");

    e.othala().args(["scheme", "rm", "mine"]).assert().code(1).stderr(predicate::str::contains("is the scheme in use"));
    e.othala().args(["preset", "save", "cosy"]).assert().success();
    e.othala().args(["theme", "unset", "scheme"]).assert().success();
    // A saved preset would no longer resolve without it.
    e.othala()
        .args(["scheme", "rm", "mine"])
        .assert()
        .code(1)
        .stderr(predicate::str::contains("mine is used by preset cosy"));
    e.othala().args(["preset", "rm", "cosy"]).assert().success();
    e.othala().args(["scheme", "rm", "mine"]).assert().success();
    assert!(!file.exists());
    let catalogue = std::fs::read_to_string(e.state("themes.json")).unwrap();
    assert!(!catalogue.contains("\"mine\""));
}

#[test]
fn scheme_refusals() {
    let e = Env::new();
    e.othala().args(["preset", "use", "ember"]).assert().success();
    let refuse = |args: &[&str], msg: &str| {
        e.othala().arg("scheme").args(args).assert().code(1).stderr(predicate::str::contains(msg));
    };
    refuse(&["copy", "ember-dark", "nocturne-dark"], "a scheme named nocturne-dark exists");
    refuse(&["copy", "nope", "mine"], "no scheme named nope");
    refuse(&["set", "ember-dark", "primary", "#ffffff"], "ember-dark is a shipped scheme");
    refuse(&["rm", "ember-dark"], "ember-dark is a shipped scheme");
    refuse(&["set", "mine", "primary", "#ffffff"], "no scheme named mine");

    e.othala().args(["scheme", "copy", "ember-dark", "mine"]).assert().success();
    refuse(&["copy", "nocturne-dark", "mine"], "a scheme named mine exists");
    refuse(&["set", "mine", "nope", "#ffffff"], "nope is not a colour role");
    refuse(&["set", "mine", "primary", "#fff"], "neither #rrggbb nor a palette key");
    refuse(&["set", "mine", "primary", "gone"], "neither #rrggbb nor a palette key");
    e.othala().args(["scheme", "set", "mine", "primary"]).assert().code(2);
    let file = e.home().join(".config/othala/schemes/mine.json");
    let before = std::fs::read(&file).unwrap();
    refuse(&["set", "mine", "base", "ash", "nope", "#ffffff"], "nope is not a colour role");
    assert_eq!(std::fs::read(&file).unwrap(), before, "a refused set writes nothing");
}

#[test]
fn a_user_scheme_is_looked_up_before_the_repository() {
    let e = Env::new();
    e.othala().args(["preset", "use", "ember"]).assert().success();
    let shipped = std::fs::read_to_string(
        Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/config/schemes/ember-dark.json"),
    )
    .unwrap();
    let dir = e.home().join(".config/othala/schemes");
    std::fs::create_dir_all(&dir).unwrap();
    // The value a role names, not a copy of the shipped one.
    std::fs::write(dir.join("ember-dark.json"), shipped.replace("\"primary\": \"ember\"", "\"primary\": \"#010203\""))
        .unwrap();
    e.othala().args(["theme", "reapply"]).assert().success();
    assert_eq!(state_json(&e)["colors"]["primary"], "#010203");
}
