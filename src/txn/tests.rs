//! The transaction contract, checked for every op kind: applying and
//! reverting leaves the tree byte for byte as it was, reverts are
//! idempotent, a failure unwinds everything before it, and an unfinished
//! journal can be rolled back after the fact.
#![allow(clippy::disallowed_methods)]

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::Arc;

use super::journal::{Journal, OpStatus, TxnStatus};
use super::ops::fault::{Fail, Fault};
use super::ops::fs::{Mkdir, Move, Remove, Symlink, WriteFile};
use super::transaction::revert_all;
use super::*;
use crate::paths::Paths;
use crate::sys::proc::FakeRunner;
use crate::sys::{Kind, Loc, Root, Sys};

struct Fixture {
    _t: tempfile::TempDir,
    sys: Sys,
}

fn fixture() -> Fixture {
    crate::ui::log::init_for_tests();
    let t = tempfile::tempdir().unwrap();
    let home = t.path().join("home");
    let repo = t.path().join("repo");
    // Where othala keeps its state; outside what `tree` compares.
    for d in [&home.join(".local/state"), &repo] {
        std::fs::create_dir_all(d).unwrap();
    }
    let sys = Sys::new(Paths::under(&home, &repo), Arc::new(FakeRunner::new()));
    Fixture { _t: t, sys }
}

fn home(rel: &str) -> Loc {
    Loc::new(Root::Home, rel).unwrap()
}

/// Everything under HOME except othala's own state: kind, mode, and the
/// bytes or link target.
fn tree(sys: &Sys) -> BTreeMap<String, String> {
    let mut out = BTreeMap::new();
    for (loc, m) in sys.fs.walk(&Loc::root_of(Root::Home)).unwrap() {
        if loc.rel_str().starts_with(".local/state") {
            continue;
        }
        let what = match m.kind {
            Kind::File => format!("file {:o} {:?}", m.mode, sys.fs.read_string(&loc).unwrap()),
            Kind::Symlink => format!("link {:?}", sys.fs.read_link(&loc).unwrap()),
            Kind::Dir => format!("dir {:o}", m.mode),
            Kind::Other => "other".to_owned(),
        };
        out.insert(loc.rel_str().to_owned(), what);
    }
    out
}

fn write(sys: &Sys, rel: &str, s: &str) {
    let loc = home(rel);
    if let Some(p) = loc.parent() {
        sys.fs.create_dir_all(&p, 0o755).unwrap();
    }
    sys.fs.write_atomic(&loc, s.as_bytes(), 0o644).unwrap();
}

/// A starting tree with a bit of everything.
fn seed(sys: &Sys) {
    write(sys, ".config/foot/foot.ini", "old foot\n");
    write(sys, ".config/keep/me", "keep\n");
    write(sys, ".zshrc", "zsh\n");
    sys.fs.symlink(&PathBuf::from("/nowhere/old"), &home(".config/stale")).unwrap();
}

/// One op per kind and situation.
fn cases() -> Vec<(&'static str, Op)> {
    vec![
        ("write new, with parents", WriteFile::new(home(".config/new/deep/file"), "hi\n", 0o644).into()),
        ("overwrite", WriteFile::new(home(".config/foot/foot.ini"), "new foot\n", 0o600).into()),
        ("mkdir", Mkdir { loc: home(".cache/a/b"), mode: 0o700 }.into()),
        (
            "symlink new",
            Symlink { link: home(".config/x/link"), target: "/repo/x".into(), backup: None, replace_link: false }
                .into(),
        ),
        (
            "symlink replacing a stale link",
            Symlink { link: home(".config/stale"), target: "/repo/y".into(), backup: None, replace_link: true }.into(),
        ),
        (
            "symlink backing up a file",
            Symlink {
                link: home(".zshrc"),
                target: "/repo/zshrc".into(),
                backup: Some(home(".local/share/othala/backup/.zshrc")),
                replace_link: false,
            }
            .into(),
        ),
        ("remove", Remove { loc: home(".config/keep/me"), prune_up_to: Some(home(".config")) }.into()),
        ("move", Move { from: home(".zshrc"), to: home(".config/zsh/zshrc") }.into()),
    ]
}

#[test]
fn every_op_applies_verifies_and_reverts_to_the_same_bytes() {
    for (name, op) in cases() {
        let f = fixture();
        seed(&f.sys);
        let before = tree(&f.sys);

        let mut t = Txn::new(&f.sys, "test", name, false);
        t.push(op.clone());
        let s = t.run().unwrap_or_else(|e| panic!("{name}: {e:#}"));
        assert_eq!(s.ok, 1, "{name}");
        assert_ne!(tree(&f.sys), before, "{name}: nothing changed");

        // The same op again is already done.
        let mut again = Txn::new(&f.sys, "test", name, false);
        again.push(op.clone());
        assert_eq!(again.run().unwrap().skipped, 1, "{name}: not idempotent");

        // Roll the committed transaction back.
        let id = s.id.unwrap();
        rollback(&f.sys, &id).unwrap_or_else(|e| panic!("{name}: {e:#}"));
        assert_eq!(tree(&f.sys), before, "{name}: rollback left a difference");

        // A second revert of the same journal changes nothing.
        let mut j = Journal::load(&f.sys, &id).unwrap();
        assert_eq!(j.status, TxnStatus::RolledBack);
        for e in &mut j.entries {
            e.status = OpStatus::Applied;
        }
        revert_all(&f.sys, &mut j).unwrap_or_else(|e| panic!("{name}: second revert: {e:#}"));
        assert_eq!(tree(&f.sys), before, "{name}: second revert changed something");
    }
}

#[test]
fn a_failure_reverts_everything_before_it() {
    let f = fixture();
    seed(&f.sys);
    let before = tree(&f.sys);

    let mut t = Txn::new(&f.sys, "test", "all then fail", false);
    for (_, op) in cases().into_iter().filter(|(n, _)| *n != "move") {
        t.push(op);
    }
    t.push(Fault { fail: Fail::Apply, ..Fault::default() });
    t.push(WriteFile::new(home("never"), "x", 0o644));
    let err = t.run().unwrap_err();
    assert!(format!("{err:#}").contains("told to fail"), "{err:#}");
    assert_eq!(tree(&f.sys), before);

    let j = &Journal::all(&f.sys).unwrap()[0];
    assert_eq!(j.status, TxnStatus::RolledBack);
    let statuses: Vec<_> = j.entries.iter().map(|e| e.status).collect();
    let n = statuses.len();
    assert!(statuses[..n - 2].iter().all(|s| *s == OpStatus::Reverted), "{statuses:?}");
    assert_eq!(statuses[n - 2], OpStatus::Reverted, "the failed op is reverted too");
    assert_eq!(statuses[n - 1], OpStatus::Pending, "ops after the failure never start");
}

#[test]
fn a_failed_verify_reverts_too() {
    let f = fixture();
    seed(&f.sys);
    let before = tree(&f.sys);
    let mut t = Txn::new(&f.sys, "test", "verify", false);
    t.push(WriteFile::new(home("a/b"), "x", 0o644));
    t.push(Fault { fail: Fail::Verify, ..Fault::default() });
    assert!(t.run().is_err());
    assert_eq!(tree(&f.sys), before);
}

#[test]
fn a_failed_revert_is_reported_with_the_journal() {
    let f = fixture();
    let mut t = Txn::new(&f.sys, "test", "revert fails", false);
    t.push(Fault { fail: Fail::Revert, ..Fault::default() });
    t.push(Fault { fail: Fail::Apply, ..Fault::default() });
    let err = t.run().unwrap_err();
    let hint = crate::error::find_hint(&err).unwrap();
    assert!(hint.contains("othala txn rollback"), "{hint}");
    assert_eq!(Journal::all(&f.sys).unwrap()[0].status, TxnStatus::RevertFailed);
}

#[test]
fn best_effort_ops_warn_instead_of_failing() {
    let f = fixture();
    let mut t = Txn::new(&f.sys, "test", "reload", false);
    t.push(WriteFile::new(home("a"), "x", 0o644));
    t.push(Fault { fail: Fail::Apply, reversibility: Some(Reversibility::None) });
    let s = t.run().unwrap();
    assert_eq!(s.ok, 2);
    assert!(f.sys.fs.exists(&home("a")).unwrap());
}

#[test]
fn a_blocked_op_stops_everything_before_it_starts() {
    let f = fixture();
    seed(&f.sys);
    let before = tree(&f.sys);
    let mut t = Txn::new(&f.sys, "test", "blocked", false);
    t.push(WriteFile::new(home("a"), "x", 0o644));
    t.push(Symlink { link: home(".zshrc"), target: "/r".into(), backup: None, replace_link: false });
    let err = t.run().unwrap_err();
    assert!(format!("{err:#}").contains("nothing was changed"), "{err:#}");
    assert_eq!(tree(&f.sys), before);
    assert!(Journal::all(&f.sys).unwrap().is_empty(), "a blocked run leaves no journal");
}

#[test]
fn dry_run_changes_nothing() {
    let f = fixture();
    seed(&f.sys);
    let before = tree(&f.sys);
    let mut t = Txn::new(&f.sys, "test", "dry", true);
    for (_, op) in cases() {
        t.push(op);
    }
    t.run().unwrap();
    assert_eq!(tree(&f.sys), before);
    assert!(Journal::all(&f.sys).unwrap().is_empty());
}

/// A run killed part way: some ops applied, one mid-apply, the journal
/// still in progress.
fn killed_run(f: &Fixture) -> String {
    let mut t = Txn::new(&f.sys, "test", "killed", false);
    t.push(WriteFile::new(home(".config/foot/foot.ini"), "new\n", 0o644));
    t.push(Mkdir { loc: home("made"), mode: 0o755 });
    t.push(Remove { loc: home(".config/keep/me"), prune_up_to: None });
    let id = t.run().unwrap().id.unwrap();
    let mut j = Journal::load(&f.sys, &id).unwrap();
    j.status = TxnStatus::InProgress;
    j.entries[2].status = OpStatus::Applying;
    j.save(&f.sys).unwrap();
    id
}

#[test]
fn a_killed_run_is_found_and_rolled_back() {
    let f = fixture();
    seed(&f.sys);
    let before = tree(&f.sys);
    let id = killed_run(&f);

    let pending = Journal::pending(&f.sys).unwrap();
    assert_eq!(pending.len(), 1);
    assert_eq!(pending[0].id, id);
    rollback(&f.sys, &id).unwrap();
    assert_eq!(tree(&f.sys), before);
    assert!(Journal::pending(&f.sys).unwrap().is_empty());
}

#[test]
fn a_rollback_killed_part_way_resumes() {
    let f = fixture();
    seed(&f.sys);
    let before = tree(&f.sys);
    let id = killed_run(&f);

    // The first revert got through the last op and was killed in the next.
    let mut j = Journal::load(&f.sys, &id).unwrap();
    let last = j.entries[2].op.clone();
    last.action().revert(&f.sys, &j.entries[2].undo).unwrap();
    j.entries[2].status = OpStatus::Reverted;
    j.entries[1].status = OpStatus::Reverting;
    j.save(&f.sys).unwrap();

    rollback(&f.sys, &id).unwrap();
    assert_eq!(tree(&f.sys), before);
}

#[test]
fn only_the_latest_committed_transaction_rolls_back() {
    let f = fixture();
    let mut ids = Vec::new();
    for n in 0..2 {
        let mut t = Txn::new(&f.sys, "test", "n", false);
        t.push(WriteFile::new(home(&format!("f{n}")), "x", 0o644));
        ids.push(t.run().unwrap().id.unwrap());
        // Ids are ordered by time; keep them distinct.
        std::thread::sleep(std::time::Duration::from_millis(1100));
    }
    let err = rollback(&f.sys, &ids[0]).unwrap_err();
    assert!(format!("{err:#}").contains("not the latest"), "{err:#}");
    rollback(&f.sys, &ids[1]).unwrap();
    rollback(&f.sys, &ids[0]).unwrap();
    assert!(!f.sys.fs.exists(&home("f0")).unwrap());
}

#[test]
fn nothing_to_do_writes_no_journal() {
    let f = fixture();
    seed(&f.sys);
    let mut t = Txn::new(&f.sys, "test", "noop", false);
    t.push(Mkdir { loc: home(".config"), mode: 0o755 });
    let s = t.run().unwrap();
    assert_eq!((s.ok, s.skipped, s.id), (0, 1, None));
    assert!(Journal::all(&f.sys).unwrap().is_empty());
}
