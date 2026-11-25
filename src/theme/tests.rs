//! End-to-end theme planning against the themes, schemes and templates in
//! tests/fixtures/config, in a throwaway HOME with a fake runner: what `theme use`
//! writes, in which order, and every emitter's output as a snapshot.
#![allow(clippy::disallowed_methods)]

use std::fmt::Write as _;
use std::path::Path;
use std::sync::Arc;

use super::apply::{self, Request, Wallpaper};
use super::model::{Mode, State};
use super::{index, preset};
use crate::emit;
use crate::names::PresetName;
use crate::paths::Paths;
use crate::sys::Sys;
use crate::sys::proc::FakeRunner;
use crate::txn::{Op, Txn};

struct Fixture {
    t: tempfile::TempDir,
    sys: Sys,
    fake: Arc<FakeRunner>,
}

fn fixture() -> Fixture {
    crate::ui::log::init_for_tests();
    let t = tempfile::tempdir().unwrap();
    let home = t.path().join("home");
    let repo = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/config");
    std::fs::create_dir_all(home.join(".local/state/othala")).unwrap();
    std::fs::create_dir_all(home.join(".librewolf/othala.default")).unwrap();
    std::fs::write(
        home.join(".librewolf/profiles.ini"),
        "[Profile0]\nName=default\nIsRelative=1\nPath=othala.default\nDefault=1\n",
    )
    .unwrap();
    std::fs::create_dir_all(home.join(".config/othala")).unwrap();
    std::fs::write(
        home.join(".config/othala/local.toml"),
        "[modules]\nenabled = [\"hyprland\", \"bat\", \"btop\", \"foot\", \"librewolf\", \"mpv\", \"nvim\", \"starship\", \"task\", \"tmux\"]\n",
    )
    .unwrap();
    let fake = Arc::new(FakeRunner::new());
    let sys = Sys::new(Paths::under(&home, &repo), fake.clone());
    Fixture { t, sys, fake }
}

fn preset(name: &str) -> PresetName {
    PresetName::try_from(name.to_owned()).unwrap()
}

fn plan(f: &Fixture, name: &str) -> apply::Plan {
    apply::plan(&f.sys, &Request { preset: preset(name), wallpaper: Wallpaper::Own, overrides: None, pin: false })
        .unwrap()
}

fn run(f: &Fixture, ops: Vec<Op>) {
    let mut t = Txn::new(&f.sys, "theme", "test", false);
    t.extend(ops);
    t.run().unwrap();
}

#[test]
fn reloads_come_last_and_a_second_run_changes_nothing() {
    let f = fixture();
    let p = plan(&f, "ember");
    let first_reload = p.ops.iter().position(|o| matches!(o, Op::Reload(_))).unwrap();
    assert!(p.ops[first_reload..].iter().all(|o| matches!(o, Op::Reload(_))), "nothing reversible after a reload");
    assert!(p.pending.iter().all(|x| x.new), "a fresh HOME has nothing to update");
    run(&f, p.ops);

    let again = plan(&f, "ember");
    assert!(again.pending.is_empty(), "{:?}", again.pending.iter().map(|x| x.loc.rel_str()).collect::<Vec<_>>());
    assert!(!again.ops.iter().any(|o| matches!(o, Op::Reload(_))), "no reload when nothing changed");
}

#[test]
fn switching_presets_rewrites_and_reloads() {
    let f = fixture();
    run(&f, plan(&f, "ember").ops);
    let p = plan(&f, "nocturne");
    assert!(p.pending.iter().any(|x| x.loc.rel_str() == "theme.json" && !x.new));
    assert!(p.ops.iter().any(|o| matches!(o, Op::Reload(_))));
}

/// Every file every emitter writes for `name`, with the sandbox HOME
/// replaced by `~` and a fixed stamp.
fn rendered(f: &Fixture, name: &str) -> String {
    let mut state: State = plan(f, name).state;
    state.applied_at = "2026-01-01T00:00:00Z".into();
    let home = f.t.path().join("home");
    let mut out = String::new();
    for e in emit::all(&f.sys).unwrap() {
        for w in emit::render(&f.sys, &e, &state).unwrap().files {
            let text = String::from_utf8(w.content.clone()).unwrap();
            writeln!(out, "==> {} ({:o}) <==\n{}", f.sys.show(&w.loc), w.mode, text).unwrap();
        }
    }
    out.replace(&home.display().to_string(), "~")
}

#[test]
fn a_disabled_module_is_not_rendered() {
    let f = fixture();
    let has_foot =
        |p: &apply::Plan| p.ops.iter().any(|o| matches!(o, Op::WriteFile(w) if w.loc.rel_str().ends_with("foot.ini")));
    assert!(has_foot(&plan(&f, "ember")));
    std::fs::write(f.t.path().join("home/.config/othala/local.toml"), "[modules]\nenabled = [\"bat\"]\n").unwrap();
    assert!(!has_foot(&plan(&f, "ember")));
}

#[test]
fn emitters_ember() {
    insta::assert_snapshot!(rendered(&fixture(), "ember"));
}

#[test]
fn emitters_daybreak() {
    insta::assert_snapshot!(rendered(&fixture(), "daybreak"));
}

#[test]
fn emitters_nocturne() {
    insta::assert_snapshot!(rendered(&fixture(), "nocturne"));
}

/// Two 1000×500 monitors side by side, A the primary.
const MONITORS: &str = r#"[
    {"name": "A", "width": 1000, "height": 500, "refreshRate": 60, "x": 0, "y": 0, "scale": 1, "transform": 0},
    {"name": "B", "width": 1000, "height": 500, "refreshRate": 60, "x": 1000, "y": 0, "scale": 1, "transform": 0}
]"#;

/// A plain picture in the sandbox, by its path.
fn picture(f: &Fixture, name: &str, rgb: [u8; 3]) -> String {
    let p = f.t.path().join(name);
    // Square, so contain leaves bands on a wide canvas.
    image::RgbImage::from_pixel(200, 200, image::Rgb(rgb)).save(&p).unwrap();
    std::fs::canonicalize(&p).unwrap().display().to_string()
}

fn set(f: &Fixture, path: &str, screen: Option<&str>, overrides: Option<serde_json::Value>) -> State {
    let req = Request {
        preset: preset("ember"),
        wallpaper: Wallpaper::Force { path: path.into(), screen: screen.map(str::to_owned) },
        overrides: overrides.map(|v| v.as_object().unwrap().clone()),
        pin: false,
    };
    let p = apply::plan(&f.sys, &req).unwrap();
    run(f, p.ops);
    p.state
}

fn carry(f: &Fixture, overrides: &serde_json::Value) -> State {
    let req = Request {
        preset: preset("ember"),
        wallpaper: Wallpaper::Carry,
        overrides: Some(overrides.as_object().unwrap().clone()),
        pin: false,
    };
    let p = apply::plan(&f.sys, &req).unwrap();
    run(f, p.ops);
    p.state
}

fn screens(s: &State) -> Vec<(&str, &str)> {
    s.wallpaper.screens.iter().map(|(k, v)| (k.as_str(), v.as_str())).collect()
}

#[test]
fn split_starts_from_the_wallpaper_and_a_pick_changes_one_monitor() {
    let f = fixture();
    f.fake.on("hyprctl monitors all -j", FakeRunner::stdout(0, MONITORS));
    let (one, two, three) =
        (picture(&f, "1.png", [255, 0, 0]), picture(&f, "2.png", [0, 255, 0]), picture(&f, "3.png", [0, 0, 255]));

    let s = set(&f, &one, None, Some(serde_json::json!({ "wallpaper_mode": "split" })));
    assert_eq!(screens(&s), [("A", one.as_str()), ("B", one.as_str())]);

    let s = set(&f, &two, Some("B"), None);
    assert_eq!(screens(&s), [("A", one.as_str()), ("B", two.as_str())]);
    assert_eq!(s.wallpaper.path.as_deref(), Some(one.as_str()), "the primary's is the wallpaper");

    let s = set(&f, &three, Some("A"), None);
    assert_eq!(screens(&s), [("A", three.as_str()), ("B", two.as_str())]);
    assert_eq!(s.wallpaper.path.as_deref(), Some(three.as_str()));

    let conf = std::fs::read_to_string(f.t.path().join("home/.config/hypr/hyprpaper.conf")).unwrap();
    assert!(conf.contains(&format!("monitor = B\n    path = {two}")), "{conf}");

    let s = carry(&f, &serde_json::json!({}));
    assert_eq!(s.wallpaper.mode, Mode::Duplicate);
    assert!(s.wallpaper.screens.is_empty());
    assert_eq!(s.wallpaper.path.as_deref(), Some(three.as_str()));
}

#[test]
fn own_drops_the_wallpaper_set_by_hand_and_keeps_the_overrides() {
    let f = fixture();
    let own = plan(&f, "ember").state.wallpaper.path;
    let red = picture(&f, "red.png", [255, 0, 0]);
    let s = set(&f, &red, None, Some(serde_json::json!({ "shape": { "radius": 3 } })));
    assert!(s.wallpaper.forced);

    let p = plan(&f, "ember");
    run(&f, p.ops);
    assert!(!p.state.wallpaper.forced);
    assert_eq!(p.state.wallpaper.path, own);
    assert_eq!(p.state.shape.radius, 3, "the overrides stay");
}

#[test]
fn stretch_cuts_a_piece_per_monitor_and_duplicate_clears_them() {
    let f = fixture();
    f.fake.on("hyprctl monitors all -j", FakeRunner::stdout(0, MONITORS));
    let red = picture(&f, "red.png", [255, 0, 0]);

    let s = set(&f, &red, None, Some(serde_json::json!({ "wallpaper_mode": "stretch" })));
    assert_eq!(s.wallpaper.path.as_deref(), Some(red.as_str()));
    assert_eq!(s.wallpaper.screens.len(), 2);
    for piece in s.wallpaper.screens.values() {
        let img = image::open(piece).unwrap();
        assert_eq!((img.width(), img.height()), (1000, 500));
    }

    let s = carry(&f, &serde_json::json!({ "wallpaper_mode": "stretch", "stretch": { "fit": "contain" } }));
    assert_eq!(std::fs::read_dir(f.t.path().join("home/.cache/othala/stretch")).unwrap().count(), 2, "old pieces go");
    let a = image::open(&s.wallpaper.screens["A"]).unwrap().to_rgb8();
    assert_ne!(a.get_pixel(5, 250).0, [255, 0, 0], "contain leaves the outer edge to the base colour");
    assert_eq!(a.get_pixel(995, 250).0, [255, 0, 0]);

    carry(&f, &serde_json::json!({}));
    assert_eq!(std::fs::read_dir(f.t.path().join("home/.cache/othala/stretch")).unwrap().count(), 0);
}

#[test]
fn without_hyprland_split_warns_and_keeps_the_picks() {
    let f = fixture();
    f.fake.on("hyprctl monitors all -j", FakeRunner::fail(1, "HYPRLAND_INSTANCE_SIGNATURE not set"));
    let one = picture(&f, "1.png", [255, 0, 0]);
    let req = Request {
        preset: preset("ember"),
        wallpaper: Wallpaper::Force { path: one.clone().into(), screen: None },
        overrides: Some(serde_json::json!({ "wallpaper_mode": "split" }).as_object().unwrap().clone()),
        pin: false,
    };
    let p = apply::plan(&f.sys, &req).unwrap();
    assert!(p.warnings.iter().any(|w| w.contains("no monitors")), "{:?}", p.warnings);
    assert_eq!(p.state.wallpaper.path.as_deref(), Some(one.as_str()));
}

#[test]
fn a_state_file_from_before_the_modes_still_reads() {
    let f = fixture();
    let mut v = serde_json::to_value(plan(&f, "ember").state).unwrap();
    let w = v["wallpaper"].as_object_mut().unwrap();
    w.remove("mode");
    w.remove("screens");
    let s: State = serde_json::from_value(v).unwrap();
    assert_eq!(s.wallpaper.mode, Mode::Duplicate);
}

#[test]
fn a_preset_brings_back_the_base_the_overrides_and_every_pick() {
    let f = fixture();
    f.fake.on("hyprctl monitors all -j", FakeRunner::stdout(0, MONITORS));
    let (one, two) = (picture(&f, "1.png", [255, 0, 0]), picture(&f, "2.png", [0, 255, 0]));
    set(&f, &one, None, Some(serde_json::json!({ "wallpaper_mode": "split", "shape": { "radius": 3 } })));
    set(&f, &two, Some("B"), None);

    let saved = preset::capture(&f.sys).unwrap();
    assert_eq!(preset::Preset::parse(&saved.render()).unwrap(), saved, "{}", saved.render());
    let name = crate::names::PresetName::try_from("mine").unwrap();
    std::fs::create_dir_all(f.t.path().join("home/.config/othala/presets")).unwrap();
    std::fs::write(f.sys.fs.abs(&preset::loc(&name).unwrap()), saved.render()).unwrap();

    // Away from it: another base, no overrides.
    let req = Request {
        preset: preset("nocturne"),
        wallpaper: Wallpaper::Own,
        overrides: Some(serde_json::Map::new()),
        pin: false,
    };
    run(&f, apply::plan(&f.sys, &req).unwrap().ops);

    let p = preset::read(&f.sys, &name).unwrap();
    let req = Request {
        preset: p.base,
        wallpaper: Wallpaper::Preset { path: p.wallpaper, screens: p.screens },
        overrides: Some(p.overrides),
        pin: true,
    };
    let plan = apply::plan(&f.sys, &req).unwrap();
    run(&f, plan.ops);
    let s = plan.state;
    assert_eq!(s.preset.as_str(), "ember");
    assert_eq!(s.shape.radius, 3);
    assert_eq!(s.wallpaper.mode, Mode::Split);
    assert_eq!(screens(&s), [("A", one.as_str()), ("B", two.as_str())]);
    assert_eq!(preset::capture(&f.sys).unwrap(), saved, "applying it reproduces it");

    let idx = index::build(&f.sys, &serde_json::json!({})).unwrap();
    let doc: serde_json::Value = serde_json::from_slice(&idx.file.content).unwrap();
    let mine = doc["presets"].as_array().unwrap().iter().find(|p| p["preset"] == "mine").unwrap();
    assert_eq!(mine["shipped"], false);
    assert_eq!(mine["shape"]["radius"], 3);
    assert!(doc["presets"].as_array().unwrap().iter().any(|p| p["preset"] == "ember" && p["shipped"] == true));
    assert!(doc.get("themes").is_none());
}

#[test]
fn a_preset_whose_pictures_are_gone_falls_back_to_the_base() {
    let f = fixture();
    let one = picture(&f, "1.png", [255, 0, 0]);
    let mut p = preset::Preset::parse(&format!(
        "preset = \"ember\"\nwallpaper = \"{one}\"\n\n[screens]\nA = \"{one}\"\nB = \"/nowhere/2.png\"\n"
    ))
    .unwrap();
    std::fs::remove_file(&one).unwrap();
    let gone = p.prune();
    assert_eq!(gone.len(), 3, "{gone:?}");
    assert!(p.wallpaper.is_none() && p.screens.is_empty());
}

#[test]
fn state_files_carry_their_schema_and_a_file_without_one_is_rewritten_once() {
    let f = fixture();
    run(&f, plan(&f, "ember").ops);
    let file = f.t.path().join("home/.local/state/othala/theme.json");
    let mut doc: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&file).unwrap()).unwrap();
    assert_eq!(doc["schema"], super::model::SCHEMA);
    let idx = index::build(&f.sys, &serde_json::json!({})).unwrap();
    let cat: serde_json::Value = serde_json::from_slice(&idx.file.content).unwrap();
    assert_eq!(cat["schema"], super::model::SCHEMA);
    assert!(cat["presets"][0].get("schema").is_none(), "entries do not repeat it");

    doc.as_object_mut().unwrap().remove("schema");
    std::fs::write(&file, serde_json::to_string_pretty(&doc).unwrap() + "\n").unwrap();
    let p = plan(&f, "ember");
    assert!(p.pending.iter().any(|x| x.loc.rel_str() == "theme.json"), "the old file is brought up to date");
    run(&f, p.ops);
    assert!(plan(&f, "ember").pending.is_empty());
}

fn repo_with(files: &[(&str, &str)]) -> (tempfile::TempDir, Sys) {
    let t = tempfile::tempdir().unwrap();
    let repo = t.path().join("repo");
    for (path, text) in files {
        let p = repo.join(path);
        std::fs::create_dir_all(p.parent().unwrap()).unwrap();
        std::fs::write(p, text).unwrap();
    }
    let sys = Sys::new(Paths::under(&t.path().join("home"), &repo), Arc::new(FakeRunner::new()));
    (t, sys)
}

#[test]
fn defaults_sit_under_the_preset() {
    let (_t, sys) = repo_with(&[
        ("presets/defaults.json", r#"{"fonts":{"ui":"A","size":13},"shape":{"gap":4}}"#),
        ("presets/x/preset.json", r#"{"name":"X","fonts":{"ui":"B"}}"#),
    ]);
    let v = super::read_shipped(&sys, &preset("x")).unwrap().unwrap();
    assert_eq!(
        v,
        serde_json::json!({"name":"X","fonts":{"ui":"B","size":13},"shape":{"gap":4}}),
        "the preset wins key by key, the defaults fill the rest"
    );
}

#[test]
fn without_a_defaults_file_a_preset_reads_as_written() {
    let (_t, sys) = repo_with(&[("presets/x/preset.json", r#"{"name":"X"}"#)]);
    assert_eq!(super::read_shipped(&sys, &preset("x")).unwrap().unwrap(), serde_json::json!({"name":"X"}));
    assert!(super::read_shipped(&sys, &preset("y")).unwrap().is_none());
}

#[test]
fn defaults_that_are_not_an_object_are_refused() {
    let (_t, sys) = repo_with(&[("presets/defaults.json", "[]"), ("presets/x/preset.json", r#"{"name":"X"}"#)]);
    assert!(super::read_shipped(&sys, &preset("x")).is_err());
}

#[test]
fn the_state_has_a_preset_and_no_layout() {
    let f = fixture();
    let p = plan(&f, "ember");
    run(&f, p.ops);
    let doc: serde_json::Value =
        serde_json::from_str(&std::fs::read_to_string(f.t.path().join("home/.local/state/othala/theme.json")).unwrap())
            .unwrap();
    assert_eq!(doc["schema"], 2);
    assert_eq!(doc["preset"], "ember");
    assert!(doc.get("layout").is_none() && doc.get("theme").is_none(), "{doc}");
}

#[test]
fn overrides_layout_is_dropped_with_one_warning() {
    let f = fixture();
    let overrides = serde_json::json!({ "layout": { "bar": "top", "dock": true }, "shape": { "radius": 9 } });
    let req = Request {
        preset: preset("ember"),
        wallpaper: Wallpaper::Own,
        overrides: Some(overrides.as_object().unwrap().clone()),
        pin: false,
    };
    let p = apply::plan(&f.sys, &req).unwrap();
    let layout: Vec<_> = p.warnings.iter().filter(|w| w.contains("layout")).collect();
    assert_eq!(layout.len(), 1, "{:?}", p.warnings);
    assert_eq!(p.state.shape.radius, 9, "the rest of the overrides still apply");
    assert!(serde_json::to_value(&p.state).unwrap().get("layout").is_none());
}

#[test]
fn a_legacy_theme_key_in_local_toml_is_the_base_and_is_rewritten() {
    let f = fixture();
    let cfg = f.t.path().join("home/.config/othala");
    std::fs::create_dir_all(&cfg).unwrap();
    std::fs::write(cfg.join("local.toml"), "theme = \"nocturne\" # mine\n").unwrap();
    let local = super::local_toml::LocalToml::read(&f.sys).unwrap();
    assert_eq!(super::default_preset(&f.sys, &local).unwrap().as_str(), "nocturne");

    let req = Request {
        preset: preset("nocturne"),
        wallpaper: Wallpaper::Carry,
        overrides: Some(serde_json::json!({ "shape": { "radius": 2 } }).as_object().unwrap().clone()),
        pin: false,
    };
    run(&f, apply::plan(&f.sys, &req).unwrap().ops);
    let text = std::fs::read_to_string(cfg.join("local.toml")).unwrap();
    assert!(text.starts_with("preset = \"nocturne\" # mine\n"), "{text}");
    assert!(!text.contains("theme"), "{text}");

    // The same alias in a user preset file.
    let p = preset::Preset::parse("theme = \"ember\"\n").unwrap();
    assert_eq!(p.base.as_str(), "ember");
    assert!(p.render().contains("preset = \"ember\""));
}

#[test]
fn a_wallpaper_path_from_before_packages_reads_as_the_package_image() {
    let f = fixture();
    f.fake.on("hyprctl monitors all -j", FakeRunner::stdout(0, MONITORS));
    let home = f.t.path().join("home");
    std::fs::create_dir_all(home.join(".local/share/wallpapers/w/contents/images")).unwrap();
    let image = home.join(".local/share/wallpapers/w/contents/images/200x200.png");
    image::RgbImage::from_pixel(200, 200, image::Rgb([255, 0, 0])).save(&image).unwrap();
    let image = std::fs::canonicalize(&image).unwrap().display().to_string();
    set(&f, &image, None, Some(serde_json::json!({ "wallpaper_mode": "split" })));

    let state = home.join(".local/state/othala/theme.json");
    let old = home.join(".local/share/othala/wallpapers/w.png").display().to_string();
    let text = std::fs::read_to_string(&state).unwrap().replace(&image, &old);
    std::fs::write(&state, text).unwrap();

    let s = carry(&f, &serde_json::json!({}));
    assert_eq!(s.wallpaper.path.as_deref(), Some(image.as_str()));
    let s = carry(&f, &serde_json::json!({ "wallpaper_mode": "split" }));
    assert_eq!(screens(&s), [("A", image.as_str()), ("B", image.as_str())]);
}
