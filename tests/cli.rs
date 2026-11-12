//! The binary from the outside: exit codes, the plain `error:` contract,
//! and the commands that only print.
#![allow(clippy::disallowed_methods, clippy::disallowed_types, clippy::unwrap_used)]

use assert_cmd::Command;
use predicates::prelude::*;

struct Env {
    t: tempfile::TempDir,
}

impl Env {
    fn new() -> Self {
        let t = tempfile::tempdir().unwrap();
        std::fs::create_dir_all(t.path().join("home")).unwrap();
        std::fs::create_dir_all(t.path().join("repo")).unwrap();
        Self { t }
    }

    fn othala(&self) -> Command {
        let home = self.t.path().join("home");
        let mut c = Command::cargo_bin("othala").unwrap();
        c.env_clear()
            .env("HOME", &home)
            .env("PATH", std::env::var_os("PATH").unwrap_or_default())
            .env("OTHALA_ROOT", self.t.path().join("repo"))
            .env("OTHALA_SHELL_ROOT", self.t.path().join("shell"))
            .env("LANG", "C")
            .env("NO_COLOR", "1");
        c
    }
}

#[test]
fn root_prints_the_checkout() {
    let e = Env::new();
    e.othala().arg("root").assert().success().stdout(format!("{}\n", e.t.path().join("repo").display()));
}

#[test]
fn self_version() {
    Env::new().othala().args(["self", "version"]).assert().success().stdout(predicate::str::starts_with("othala "));
}

#[test]
fn usage_mistakes_exit_2() {
    Env::new().othala().arg("no-such-command").assert().code(2);
}

#[test]
fn errors_are_plain_error_lines_with_a_hint() {
    Env::new()
        .othala()
        .arg("cd")
        .assert()
        .code(1)
        .stderr("error: othala cd changes directory through a zsh function this shell does not have\nhint: use cd \"$(othala root)\"\n");
}

#[test]
fn transaction_ids_are_validated() {
    Env::new()
        .othala()
        .args(["txn", "show", "../../etc/passwd"])
        .assert()
        .code(1)
        .stderr(predicate::str::starts_with("error: \"../../etc/passwd\" is not a transaction id"));
}

#[test]
fn history_is_empty_json_on_a_new_machine() {
    Env::new().othala().args(["history", "--json"]).assert().success().stdout("[]\n");
}

#[test]
fn completions_render() {
    Env::new()
        .othala()
        .args(["completions", "zsh"])
        .assert()
        .success()
        .stdout(predicate::str::contains("#compdef othala"));
}

impl Env {
    /// A `zsh` module with one file in its `home/`, enabled.
    fn module_zsh(&self) {
        self.put("repo/modules/tools/zsh/module.json", r#"{"label":"zsh","description":"d"}"#);
        self.put("repo/modules/tools/zsh/home/.zshenv", "env\n");
        self.put("home/.config/othala/local.toml", "[modules]\nenabled = [\"zsh\"]\n");
    }

    fn put(&self, rel: &str, content: &str) {
        let p = self.t.path().join(rel);
        std::fs::create_dir_all(p.parent().unwrap()).unwrap();
        std::fs::write(p, content).unwrap();
    }
}

#[test]
fn unlink_without_modules_says_so() {
    let e = Env::new();
    e.module_zsh();
    e.othala()
        .arg("unlink")
        .assert()
        .code(1)
        .stderr("error: unlink needs module names, or --all to remove every link\nhint: run othala unlink <module>… or othala unlink --all\n");
}

#[test]
fn link_diff_and_unlink_end_to_end() {
    let e = Env::new();
    e.module_zsh();
    e.put("home/.zshenv", "mine\n");
    e.othala()
        .arg("link")
        .arg("nope")
        .assert()
        .code(1)
        .stderr(predicate::str::starts_with("error: no module named nope"));

    let diff = e.othala().args(["diff", "--json"]).assert().success().get_output().stdout.clone();
    let rows: serde_json::Value = serde_json::from_slice(&diff).unwrap();
    assert_eq!(rows[0]["change"], "conflict");
    assert_eq!(rows[0]["target"], "../repo/modules/tools/zsh/home/.zshenv");

    e.othala().args(["link", "--dry-run"]).assert().success().stderr(predicate::str::contains("plan: link ~/.zshenv"));
    assert!(e.t.path().join("home/.zshenv").is_file());

    e.othala()
        .arg("link")
        .assert()
        .success()
        .stderr(predicate::str::contains("warn: conflict: ~/.zshenv exists and is not ours"))
        .stderr(predicate::str::contains("info: linked: zsh"));
    assert_eq!(
        std::fs::read_link(e.t.path().join("home/.zshenv")).unwrap(),
        std::path::Path::new("../repo/modules/tools/zsh/home/.zshenv")
    );
    e.othala().arg("diff").assert().success().stdout("").stderr(predicate::str::contains("no drift"));

    e.othala().args(["unlink", "--all"]).assert().success().stderr(predicate::str::contains("info: unlinked: zsh"));
    assert!(!e.t.path().join("home/.zshenv").exists());
}

#[test]
fn shell_backends_come_from_the_shell_root() {
    let e = Env::new();
    e.put("repo/shells/wrong/profile.json", r#"{"name": "wrong"}"#);
    e.put("shell/shells/right/profile.json", r#"{"name": "right", "description": "d"}"#);
    e.othala()
        .args(["shell", "list"])
        .assert()
        .success()
        .stdout(predicate::str::contains("right").and(predicate::str::contains("wrong").not()));
}

#[test]
fn module_list_json_and_the_mod_alias() {
    let e = Env::new();
    let dir = e.t.path().join("repo/modules/tools/theme");
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("module.json"), r#"{"label":"Theme","description":"d"}"#).unwrap();
    let out = e.othala().args(["mod", "list", "--json"]).assert().success().get_output().stdout.clone();
    let rows: serde_json::Value = serde_json::from_slice(&out).unwrap();
    assert_eq!(rows[0]["name"], "theme");
    assert_eq!(rows[0]["layer"], "tools");
    assert_eq!(rows[0]["requires"], serde_json::json!([]));
    assert!(rows[0]["enabled"].is_boolean() && rows[0]["runs_here"].is_boolean());
}
