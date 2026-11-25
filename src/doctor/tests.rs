//! Doctor's checks against a sandbox HOME and a scripted runner.

#![allow(clippy::disallowed_methods)]

use std::path::Path;

use super::*;
use crate::sys::proc::FakeRunner;
use crate::testing::Sandbox;

fn section(sys: &Sys, check: fn(&Sys, &mut Section) -> anyhow::Result<()>) -> Vec<(Level, String)> {
    let mut s = Section::new("t");
    check(sys, &mut s).unwrap();
    s.findings.into_iter().map(|f| (f.level, f.message)).collect()
}

#[test]
fn an_empty_machine_is_reported_not_crashed_on() {
    let s = Sandbox::new();
    s.fake.on("findmnt", FakeRunner::stdout(0, "ext4\n"));
    let r = run(&s.sys);
    assert!(!r.ok());
    let repo = r.sections.iter().find(|s| s.name == "repo").unwrap();
    assert!(repo.findings.iter().any(|f| f.level == Level::Problem && f.message.contains("not a git checkout")));
    let json = serde_json::to_value(&r).unwrap();
    assert_eq!(json["problems"], r.problems);
    assert!(json["sections"].as_array().unwrap().len() >= 10);
}

#[test]
fn links_are_counted_per_package() {
    let s = Sandbox::new();
    s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"zsh\", \"git\"]\n");
    for m in ["zsh", "git"] {
        s.put(
            &s.repo().join(format!("modules/tools/{m}/module.json")),
            &format!(r#"{{"label":"{m}","description":"d"}}"#),
        );
    }
    s.put(&s.repo().join("modules/tools/zsh/home/.zshenv"), "export ZDOTDIR\n");
    s.put(&s.repo().join("modules/tools/git/home/.gitconfig"), "[user]\n");
    s.put(&s.home().join(".gitconfig"), "mine\n");
    let got = section(&s.sys, checks::links);
    assert_eq!(
        got,
        [
            (Level::Problem, "git: 1 path(s) occupied by something othala does not own; run othala link".to_owned()),
            (Level::Warn, "zsh: 1 file(s) not linked; run othala link zsh".to_owned()),
        ]
    );
    s.symlink("../repo/modules/tools/zsh/home/.zshenv", &s.home().join(".zshenv"));
    let got = section(&s.sys, checks::links);
    assert_eq!(got[1], (Level::Ok, "zsh: linked".to_owned()));
}

#[test]
fn stray_rc_files_are_noticed_once_zdotdir_is_ours() {
    let s = Sandbox::new();
    s.put(&s.repo().join("modules/tools/zsh/home/.zshenv"), "export ZDOTDIR\n");
    s.put(&s.home().join(".zshrc"), "export PATH=$HOME/.bun/bin:$PATH\n");
    assert!(section(&s.sys, checks::installer).is_empty());
    s.symlink("../repo/modules/tools/zsh/home/.zshenv", &s.home().join(".zshenv"));
    let got = section(&s.sys, checks::installer);
    assert_eq!(got.len(), 1);
    assert!(got[0].1.starts_with("~/.zshrc exists, and zsh never reads it"), "{got:?}");
}

#[test]
fn the_binary_should_be_ours_and_not_a_link_into_the_checkout() {
    let s = Sandbox::new();
    let exe = s.sys.paths.bin_dir.join("othala");
    let mut sec = Section::new("t");
    s.fake.missing.lock().unwrap().push("pacman".into());
    checks::binary(&s.sys, &exe, &mut sec);
    assert_eq!(sec.findings[0].level, Level::Ok);

    s.fake.missing.lock().unwrap().clear();
    s.fake.on("pacman -Qo", FakeRunner::stdout(0, "othala-bin\n"));
    let mut sec = Section::new("t");
    checks::binary(&s.sys, Path::new("/usr/bin/othala"), &mut sec);
    let levels: Vec<_> = sec.findings.iter().map(|f| f.level).collect();
    assert_eq!(levels, [Level::Warn, Level::Warn]);
    assert!(sec.findings[1].message.contains("belongs to the othala-bin package"));

    std::fs::create_dir_all(&s.sys.paths.bin_dir).unwrap();
    s.symlink(&s.repo().join("bin/othala").display().to_string(), &exe);
    let got = section(&s.sys, checks::repo);
    assert!(got.iter().any(|(l, m)| *l == Level::Problem && m.contains("left from the shell othala")), "{got:?}");
}

#[test]
fn sections_of_a_disabled_module_are_skipped() {
    let s = Sandbox::new();
    s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"zsh\"]\n");
    s.put(&s.repo().join("modules/tools/zsh/module.json"), r#"{"label":"zsh","description":"d"}"#);
    for (check, name) in [
        (checks::theme as Check, "theme"),
        (checks::assets, "theme"),
        (checks::shell, "shell"),
        (checks::plasma, "plasma"),
    ] {
        assert_eq!(
            section(&s.sys, check),
            [(Level::Ok, format!("the {name} module is not enabled; nothing to check"))]
        );
    }
}

#[test]
fn plasma_without_a_session_is_a_warning() {
    let s = Sandbox::new();
    s.put(&s.repo().join("modules/desktop/plasma/module.json"), r#"{"label":"plasma","description":"d"}"#);
    s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"plasma\"]\n");
    assert!(matches!(section(&s.sys, checks::plasma)[..], [(Level::Warn, _)]));
    s.fake.on("pgrep -x plasmashell", FakeRunner::stdout(0, "123\n"));
    assert_eq!(section(&s.sys, checks::plasma), [(Level::Ok, "a Plasma session is running".to_owned())]);
}

#[test]
fn a_replaced_daemon_still_running_is_a_problem() {
    let s = Sandbox::new();
    s.put(&s.repo().join("modules/tools/shell/module.json"), r#"{"label":"shell","description":"d"}"#);
    s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"shell\"]\n");
    s.put(&s.sys.paths.state.join("shell"), "astral\n");
    s.put(&s.shell().join("shells/astral/profile.json"), r#"{"name": "astral", "replaces": ["mako"]}"#);
    s.put(&s.shell().join("shells/astral/stow/.keep"), "");
    s.fake.on("pgrep -x mako", FakeRunner::stdout(0, "123\n"));
    let got = section(&s.sys, checks::shell);
    assert!(
        got.contains(&(Level::Problem, "mako is running, and astral replaces it; stop and disable it".to_owned())),
        "{got:?}"
    );
}

#[test]
fn a_root_that_is_not_btrfs_skips_the_snapshot_checks() {
    let s = Sandbox::new();
    s.fake.on("findmnt -no FSTYPE /", FakeRunner::stdout(0, "ext4\n"));
    let got = section(&s.sys, checks::boot);
    assert_eq!(got.len(), 1);
    assert!(got[0].1.starts_with("/ is ext4, not btrfs"));
}

#[test]
fn plain_output_keeps_the_bash_shape() {
    let mut a = Section::new("links");
    a.ok("zsh: linked");
    a.warn("modules/ has changes").details = vec![" M modules/tools/zsh/home/.zshenv".into()];
    let mut b = Section::new("installer");
    b.findings.clear();
    let r = Report::new(vec![a, b]);
    let plain: Vec<String> = r.lines(Caps::plain()).into_iter().map(|(_, p)| p).collect();
    assert_eq!(
        plain,
        [
            "links",
            "  ok: zsh: linked",
            "  warn: modules/ has changes",
            "       M modules/tools/zsh/home/.zshenv",
            "info: no problems, 1 warning(s)",
        ]
    );
    let mut c = Section::new("repo");
    c.problem("broken");
    let r = Report::new(vec![c]);
    assert_eq!(r.lines(Caps::plain()).last().unwrap().1, "error: 1 problem(s), 0 warning(s)");
}

#[test]
fn a_pending_merge_is_a_warning_under_links() {
    let s = Sandbox::new();
    crate::merge::tests::pi(&s);
    let got = section(&s.sys, checks::links);
    assert_eq!(got.len(), 1);
    assert_eq!(got[0].0, Level::Warn);
    assert!(got[0].1.contains(".pi/agent/settings.json") && got[0].1.contains("not merged"), "{:?}", got[0]);
}
