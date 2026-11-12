//! Bootstrap's step selection, progress and steps, against a sandbox.

#![allow(clippy::disallowed_methods)]

use super::*;
use crate::compat;
use crate::sys::proc::FakeRunner;
use crate::testing::Sandbox;

fn arch() -> Sandbox {
    let s = Sandbox::new();
    s.put(&s.etc().join("os-release"), "ID=arch\n");
    s
}

fn opts(only: Option<Step>) -> Options {
    Options { preset: None, shell: None, from: None, only }
}

#[test]
fn an_unfinished_run_resumes_and_a_finished_one_starts_over() {
    assert_eq!(selected(&[], None, None), ORDER);
    assert_eq!(selected(&[Step::Base, Step::Helper], None, None)[0], Step::Checkout);
    assert_eq!(selected(&ORDER, None, None), ORDER);
    assert_eq!(
        selected(&[], Some(Step::System), None),
        [Step::System, Step::Services, Step::Defaults, Step::LoginShell]
    );
    assert_eq!(selected(&[], None, Some(Step::Theme)), [Step::Theme]);
}

#[test]
fn another_othala_wrote_the_progress_so_it_is_forgotten() {
    let mine = Progress { version: compat::VERSION.to_owned(), done: vec![Step::Base] };
    let theirs = Progress { version: "0.0.1".to_owned(), done: vec![Step::Base] };
    let older = Progress { done: vec![Step::Base], ..Progress::default() };

    assert!(!stale(&mine, &opts(None)));
    assert!(stale(&theirs, &opts(None)));
    assert!(stale(&older, &opts(None)));
    assert!(!stale(&Progress { version: "0.0.1".to_owned(), done: Vec::new() }, &opts(None)));
    assert!(!stale(&theirs, &opts(Some(Step::Theme))));
    assert!(!stale(&theirs, &Options { preset: None, shell: None, from: Some(Step::Theme), only: None }));
}

#[test]
fn only_arch_is_bootstrapped() {
    let s = Sandbox::new();
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    s.put(&s.etc().join("os-release"), "ID=fedora\n");
    let e = bootstrap(&s.ctx("othala bootstrap"), &opts(None)).unwrap_err();
    assert!(e.to_string().contains("provisions Arch (this is fedora)"), "{e:#}");
}

#[test]
fn user_units_the_machine_lacks_are_skipped() {
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    let s = arch();
    s.fake.on(
        "systemctl --user list-unit-files --no-legend pipewire.socket",
        FakeRunner::stdout(0, "pipewire.socket enabled\n"),
    );
    s.fake.on("systemctl --user list-unit-files", FakeRunner::stdout(0, ""));
    s.fake.once("systemctl --user is-enabled", FakeRunner::stdout(1, "disabled\n"));
    s.fake.once("systemctl --user is-enabled", FakeRunner::stdout(1, "disabled\n"));
    s.fake.on("systemctl --user is-enabled", FakeRunner::stdout(0, "enabled\n"));
    bootstrap(&s.ctx("othala bootstrap"), &opts(Some(Step::Services))).unwrap();
    let enabled: Vec<_> = s.fake.commands().into_iter().filter(|c| c.contains(" enable ")).collect();
    assert_eq!(enabled, ["systemctl --user enable pipewire.socket"]);
    let p = s.read(&s.sys.paths.state.join("bootstrap.json")).unwrap();
    assert!(p.contains("\"services\""), "{p}");
    assert!(p.contains(compat::VERSION), "{p}");
}

#[test]
fn a_failed_step_is_not_recorded_and_says_how_to_resume() {
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    let s = arch();
    s.fake.missing.lock().unwrap().push("pacman".into());
    let e = bootstrap(&s.ctx("othala bootstrap"), &opts(Some(Step::Base))).unwrap_err();
    assert!(crate::error::find_hint(&e).unwrap().contains("--from base"), "{e:#}");
    assert!(s.read(&s.sys.paths.state.join("bootstrap.json")).is_none());
}

#[test]
fn an_existing_helper_is_kept() {
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    let s = arch();
    bootstrap(&s.ctx("othala bootstrap"), &opts(Some(Step::Helper))).unwrap();
    assert!(!s.fake.commands().iter().any(|c| c.starts_with("makepkg") || c.contains("aur.archlinux.org")));
}

#[test]
fn a_missing_helper_is_built_from_the_aur() {
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    let s = arch();
    s.fake.missing.lock().unwrap().extend(["paru".to_owned(), "yay".to_owned()]);
    bootstrap(&s.ctx("othala bootstrap"), &opts(Some(Step::Helper))).unwrap();
    let cmds = s.fake.commands();
    assert!(
        cmds.iter().any(|c| c.contains("clone --quiet --depth 1 -- https://aur.archlinux.org/paru.git")),
        "{cmds:?}"
    );
    assert!(cmds.contains(&"makepkg -si".to_owned()), "{cmds:?}");
}

#[test]
fn default_applications_are_set_and_the_rest_of_mimeapps_kept() {
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    let s = arch();
    let file = s.sys.paths.config_home.join("mimeapps.list");
    s.put(
        &file,
        "[Added Associations]\nimage/png=gimp.desktop;\n\n[Default Applications]\nimage/png=feh.desktop;\ntext/html=librewolf.desktop;\n",
    );
    s.put(
        &s.shell().join("shells/astral/profile.json"),
        r#"{"name": "astral", "image_apps": ["astral-images.desktop"]}"#,
    );
    s.put(&s.sys.paths.state.join("shell"), "astral\n");
    bootstrap(&s.ctx("othala bootstrap"), &opts(Some(Step::Defaults))).unwrap();
    let once = s.read(&file).unwrap();
    assert!(once.starts_with("[Added Associations]\nimage/png=gimp.desktop;\n\n[Default Applications]\n"), "{once}");
    assert!(once.contains("image/png=astral-images.desktop;swayimg.desktop;\n"), "{once}");
    assert!(once.contains("video/mp4=mpv.desktop;\n"), "{once}");
    assert!(once.contains("text/html=librewolf.desktop;\n"), "{once}");
    assert!(!once.contains("feh"), "{once}");
    assert_eq!(with_defaults(&once, &["astral-images.desktop".to_owned()]), once);
}

#[test]
fn a_missing_mimeapps_gets_the_section() {
    let fresh = with_defaults("", &[]);
    assert!(fresh.starts_with("[Default Applications]\nimage/png="), "{fresh}");
    assert_eq!(fresh.lines().count(), 1 + IMAGE_TYPES.len() + VIDEO_TYPES.len());
    assert_eq!(with_defaults(&fresh, &[]), fresh);
}

#[test]
fn links_write_the_default_modules_once() {
    let s = arch();
    let m = |layer: &str, name: &str, req: &str| {
        s.put(
            &s.repo().join(format!("modules/{layer}/{name}/module.json")),
            &format!(r#"{{"label":"{name}","description":"d","requires":[{req}]}}"#),
        );
    };
    m("tools", "zsh", "");
    m("desktop", "hyprland", r#""zsh""#);
    let local = s.sys.paths.config.join("local.toml");

    enable_default(&s.ctx("othala bootstrap")).unwrap();
    let text = s.read(&local).unwrap();
    assert!(text.contains("[modules]") && text.contains(r#"enabled = ["zsh", "hyprland"]"#), "{text}");

    s.put(&local, "[modules]\nenabled = [\"zsh\"]\n");
    enable_default(&s.ctx("othala bootstrap")).unwrap();
    assert_eq!(s.read(&local).unwrap(), "[modules]\nenabled = [\"zsh\"]\n");
}
