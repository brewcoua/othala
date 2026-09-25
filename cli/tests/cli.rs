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
