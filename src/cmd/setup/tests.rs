//! Setup's gating, the module choice and the steps, against a sandbox.

#![allow(clippy::disallowed_methods)]

use super::*;
use crate::paths;
use crate::sys::proc::FakeRunner;
use crate::testing::Sandbox;

fn opts(only: Option<Step>) -> Options {
    Options { modules: Vec::new(), preset: None, shell: None, from: None, only }
}

fn arch() -> Sandbox {
    let s = Sandbox::new();
    s.put(&s.etc().join("os-release"), "ID=arch\n");
    s
}

fn mn(n: &str) -> ModuleName {
    n.parse().unwrap()
}

fn local(s: &Sandbox) -> Option<String> {
    s.read(&s.sys.paths.config.join("local.toml"))
}

/// tools/theme, tools/nvim (requires it, with a link and a package) and an
/// unrelated tools/other.
fn machine(s: &Sandbox) {
    s.put(&s.repo().join("modules/tools/theme/module.json"), r#"{"label":"Theme","description":"d"}"#);
    s.put(
        &s.repo().join("modules/tools/nvim/module.json"),
        r#"{"label":"Editor","description":"d","requires":["theme"],"install":[{"kind":"pkg","arch":["neovim"]}]}"#,
    );
    s.put(&s.repo().join("modules/tools/nvim/home/.config/nvim/init.lua"), "-- init\n");
    s.put(&s.repo().join("modules/tools/other/module.json"), r#"{"label":"Other","description":"d"}"#);
}

#[test]
fn setup_has_eleven_steps_and_each_module_gates_its_own() {
    let names: Vec<&str> = ORDER.iter().map(|s| s.name()).collect();
    assert_eq!(
        names,
        [
            "checkout",
            "modules",
            "assets",
            "index",
            "layout",
            "theme",
            "plugins",
            "shell",
            "services",
            "defaults",
            "login-shell"
        ]
    );
    let s = arch();
    let ctx = s.ctx("othala setup");
    assert_eq!(gate(&ctx, Step::Index).unwrap(), Some("theme"));
    assert_eq!(gate(&ctx, Step::Plugins).unwrap(), Some("nvim"));
    assert_eq!(gate(&ctx, Step::Layout).unwrap(), Some("plasma"));
    assert_eq!(gate(&ctx, Step::Defaults).unwrap(), Some("hyprland"));
    assert_eq!(gate(&ctx, Step::Modules).unwrap(), None);
}

#[test]
fn services_and_defaults_follow_hyprland_while_plasma_is_not_a_module() {
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    let s = arch();
    machine(&s);
    s.put(&s.repo().join("modules/tools/plasma/module.json"), r#"{"label":"Plasma","description":"d"}"#);
    s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"theme\"]\n");
    let ctx = s.ctx("othala setup");
    assert_eq!(gate(&ctx, Step::Services).unwrap(), Some("hyprland"));
    s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"theme\", \"plasma\"]\n");
    assert_eq!(gate(&ctx, Step::Services).unwrap(), Some("plasma"));
    assert_eq!(gate(&ctx, Step::Defaults).unwrap(), Some("plasma"));
}

#[test]
fn modules_enables_the_choice_and_what_it_requires() {
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    let s = arch();
    machine(&s);
    let o = Options { modules: vec![mn("nvim")], ..opts(None) };
    run_step(&s.ctx("othala setup"), &o, Step::Modules).unwrap();
    let text = local(&s).unwrap();
    assert!(text.contains(r#"enabled = ["theme", "nvim"]"#), "{text}");
    assert!(s.home().join(".config/nvim/init.lua").is_symlink());
    assert!(s.commands().iter().any(|c| c.contains("pacman") && c.contains("neovim")), "{:?}", s.commands());
}

#[test]
fn what_is_enabled_and_not_chosen_is_disabled() {
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    let s = arch();
    machine(&s);
    s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"other\"]\n");
    let o = Options { modules: vec![mn("theme")], ..opts(None) };
    run_step(&s.ctx("othala setup"), &o, Step::Modules).unwrap();
    let text = local(&s).unwrap();
    assert!(text.contains(r#"enabled = ["theme"]"#), "{text}");
}

#[test]
fn without_a_choice_the_enabled_list_stands() {
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    let s = arch();
    machine(&s);
    s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"theme\"]\n");
    run_step(&s.ctx("othala setup"), &opts(None), Step::Modules).unwrap();
    assert_eq!(local(&s).unwrap(), "[modules]\nenabled = [\"theme\"]\n");
    assert!(s.commands().is_empty());
}

#[test]
fn steps_run_only_for_the_modules_they_serve() {
    if paths::var("OTHALA_OS_ID").is_some() {
        return;
    }
    let s = arch();
    machine(&s);
    s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"theme\", \"nvim\"]\n");
    let ctx = s.ctx("othala setup");
    let off: Vec<&str> = ORDER.iter().filter(|st| gated_off(&ctx, **st).unwrap()).map(|st| st.name()).collect();
    assert_eq!(off, ["layout", "shell", "services", "defaults", "login-shell"]);
    assert_eq!(runs(&ctx, &ORDER), 6);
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
    run_step(&s.ctx("othala setup"), &opts(Some(Step::Services)), Step::Services).unwrap();
    let enabled: Vec<_> = s.fake.commands().into_iter().filter(|c| c.contains(" enable ")).collect();
    assert_eq!(enabled, ["systemctl --user enable pipewire.socket"]);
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
    run_step(&s.ctx("othala setup"), &opts(Some(Step::Defaults)), Step::Defaults).unwrap();
    let once = s.read(&file).unwrap();
    assert!(once.starts_with("[Added Associations]\nimage/png=gimp.desktop;\n\n[Default Applications]\n"), "{once}");
    assert!(once.contains("image/png=astral-images.desktop;swayimg.desktop;\n"), "{once}");
    assert!(once.contains("video/mp4=mpv.desktop;\n"), "{once}");
    assert!(once.contains("text/html=librewolf.desktop;\n"), "{once}");
    assert!(!once.contains("feh"), "{once}");
    assert_eq!(with_defaults(&once, &["astral-images.desktop".to_owned()], IMAGE_FALLBACK), once);
}

#[test]
fn a_missing_mimeapps_gets_the_section() {
    let fresh = with_defaults("", &[], IMAGE_FALLBACK);
    assert!(fresh.starts_with("[Default Applications]\nimage/png="), "{fresh}");
    assert_eq!(fresh.lines().count(), 1 + IMAGE_TYPES.len() + VIDEO_TYPES.len());
    assert_eq!(with_defaults(&fresh, &[], IMAGE_FALLBACK), fresh);
    let plasma = with_defaults("", &[], IMAGE_PLASMA);
    assert!(plasma.contains("image/png=org.kde.gwenview.desktop;\n"), "{plasma}");
}

const APPLY: &str = "plasma-apply-lookandfeel -a dev.othala.desktop --resetLayout";

/// A Plasma session and the plasma module, with its look-and-feel package.
fn plasma() -> Sandbox {
    let s = arch();
    s.fake.on("pgrep -x plasmashell", FakeRunner::stdout(0, "123\n"));
    s.put(&s.repo().join("modules/desktop/plasma/module.json"), r#"{"label":"Plasma","description":"d"}"#);
    s.put(&s.repo().join("modules/desktop/plasma/look-and-feel/dev.othala.desktop/metadata.json"), "{}");
    s
}

fn install(s: &Sandbox, verb: &str) -> String {
    let src = s.repo().join("modules/desktop/plasma/look-and-feel/dev.othala.desktop");
    format!("kpackagetool6 -t Plasma/LookAndFeel {verb} {}", src.display())
}

#[test]
fn the_layout_installs_the_package_then_applies_it() {
    let s = plasma();
    assert!(layout(&s.ctx("othala setup")));
    let cmds = s.commands();
    let at = |c: &str| cmds.iter().position(|x| x == c);
    assert!(at(&install(&s, "-i")) < at(APPLY) && at(APPLY).is_some(), "{cmds:?}");

    let s = plasma();
    s.put(&s.home().join(".local/share/plasma/look-and-feel/dev.othala.desktop/metadata.json"), "{}");
    assert!(layout(&s.ctx("othala setup")));
    assert!(s.commands().contains(&install(&s, "-u")), "{:?}", s.commands());
}

#[test]
fn the_layout_waits_for_a_session_tools_and_a_working_install() {
    let s = arch();
    assert!(!layout(&s.ctx("othala setup")));
    assert!(!s.commands().iter().any(|c| c == APPLY));

    for tool in ["kpackagetool6", "plasma-apply-lookandfeel"] {
        let s = plasma();
        s.missing(&[tool]);
        assert!(!layout(&s.ctx("othala setup")));
    }

    let s = plasma();
    s.fake.on(&install(&s, "-i"), FakeRunner::fail(2, "Error: bad package"));
    assert!(!layout(&s.ctx("othala setup")));
    assert!(!s.commands().iter().any(|c| c == APPLY), "nothing applied after a failed install");

    let s = plasma();
    s.fake.on(APPLY, FakeRunner::fail(1, "Could not find theme"));
    assert!(!layout(&s.ctx("othala setup")));
}
