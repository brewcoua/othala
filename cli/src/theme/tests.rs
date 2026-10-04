//! End-to-end theme planning against this checkout's themes, schemes and
//! templates, in a throwaway HOME with a fake runner: what `theme use`
//! writes, in which order, and every emitter's output as a snapshot.
#![allow(clippy::disallowed_methods)]

use std::fmt::Write as _;
use std::path::Path;
use std::sync::Arc;

use super::apply::{self, Request, Wallpaper};
use super::model::State;
use crate::emit;
use crate::names::ThemeName;
use crate::paths::Paths;
use crate::sys::Sys;
use crate::sys::proc::FakeRunner;
use crate::txn::{Op, Txn};

struct Fixture {
    t: tempfile::TempDir,
    sys: Sys,
}

fn fixture() -> Fixture {
    crate::ui::log::init_for_tests();
    let t = tempfile::tempdir().unwrap();
    let home = t.path().join("home");
    let repo = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap();
    std::fs::create_dir_all(home.join(".local/state/othala")).unwrap();
    std::fs::create_dir_all(home.join(".librewolf/othala.default")).unwrap();
    std::fs::write(home.join(".local/state/othala/shell"), "minimal\n").unwrap();
    std::fs::write(
        home.join(".librewolf/profiles.ini"),
        "[Profile0]\nName=default\nIsRelative=1\nPath=othala.default\nDefault=1\n",
    )
    .unwrap();
    let sys = Sys::new(Paths::under(&home, repo), Arc::new(FakeRunner::new()));
    Fixture { t, sys }
}

fn theme(name: &str) -> ThemeName {
    ThemeName::try_from(name.to_owned()).unwrap()
}

fn plan(f: &Fixture, name: &str) -> apply::Plan {
    apply::plan(&f.sys, &Request { theme: theme(name), wallpaper: Wallpaper::Own, overrides: None }).unwrap()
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
fn switching_themes_rewrites_and_reloads() {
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
