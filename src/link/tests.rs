//! The linker against a fixture HOME and checkout, and against GNU stow
//! itself when it is installed: both must leave the same tree.
#![allow(clippy::disallowed_methods, clippy::disallowed_types)]

use std::collections::BTreeMap;
use std::os::unix::fs::symlink;
use std::path::{Path, PathBuf};
use std::sync::Arc;

use super::plan::{self, Change};
use super::{StowDir, ignored, normalize, relative, stow_target};
use crate::names::PackageName;
use crate::paths::Paths;
use crate::sys::proc::FakeRunner;
use crate::sys::{Kind, Loc, Root, Sys};
use crate::txn::{self, Journal, Txn};

struct Fixture {
    t: tempfile::TempDir,
    sys: Sys,
}

impl Fixture {
    fn home(&self) -> PathBuf {
        self.sys.paths.home.clone()
    }
    fn stow(&self) -> PathBuf {
        self.sys.paths.stow()
    }
}

/// Where the checkout is, relative to HOME's parent.
const BESIDE: &str = "repo";
const INSIDE: &str = "home/.local/share/othala/repo";

fn put(path: &Path, content: &str) {
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    std::fs::write(path, content).unwrap();
}

/// A checkout with two packages covering stow's corner cases, and an empty
/// HOME (but for othala's state directory).
fn fixture_at(checkout: &str) -> Fixture {
    crate::ui::log::init_for_tests();
    let t = tempfile::tempdir().unwrap();
    let root = t.path().join(checkout);
    let stow = root.join("stow");
    put(&stow.join("zsh/.zshenv"), "env\n");
    put(&stow.join("zsh/.config/zsh/.zshrc"), "rc\n");
    put(&stow.join("zsh/.config/zsh/conf.d/10-a.zsh"), "a\n");
    put(&stow.join("zsh/README.md"), "ignored: top-level README\n");
    put(&stow.join("zsh/.config/zsh/README.md"), "linked: README below the top\n");
    put(&stow.join("zsh/.config/zsh/old.zsh~"), "ignored: backup\n");
    put(&stow.join("zsh/.git/HEAD"), "ignored: .git\n");
    put(&stow.join("zsh/.gitignore"), "ignored\n");
    put(&stow.join("bin/.local/bin/tool"), "#!/bin/sh\n");
    symlink("tool", stow.join("bin/.local/bin/t")).unwrap();
    let home = t.path().join("home");
    std::fs::create_dir_all(home.join(".local/state")).unwrap();
    let sys = Sys::new(Paths::under(&home, &root), Arc::new(FakeRunner::new()));
    Fixture { t, sys }
}

fn fixture() -> Fixture {
    fixture_at(BESIDE)
}

fn pkgs(names: &[&str]) -> Vec<PackageName> {
    names.iter().map(|n| PackageName::try_from(*n).unwrap()).collect()
}

fn all(f: &Fixture) -> Vec<PackageName> {
    StowDir::main().packages(&f.sys).unwrap()
}

fn run_link(f: &Fixture) -> txn::Summary {
    let plan = plan::link(&f.sys, &StowDir::main(), &all(f), "stamp").unwrap();
    let mut t = Txn::new(&f.sys, "link", "test", false);
    t.extend(plan.ops());
    t.run().unwrap()
}

fn run_unlink(f: &Fixture, names: &[&str]) -> txn::Summary {
    let plan = plan::unlink(&f.sys, &StowDir::main(), &pkgs(names)).unwrap();
    let mut t = Txn::new(&f.sys, "unlink", "test", false);
    t.extend(plan.ops());
    t.run().unwrap()
}

/// HOME without othala's state: kind and link contents.
fn tree(home: &Path) -> BTreeMap<String, String> {
    let sys = Sys::new(Paths::under(home, Path::new("/nonexistent")), Arc::new(FakeRunner::new()));
    let mut out = BTreeMap::new();
    for (loc, m) in sys.fs.walk(&Loc::root_of(Root::Home)).unwrap() {
        let rel = loc.rel_str();
        if rel == ".local" || rel.starts_with(".local/state") || rel.starts_with(".local/share") {
            continue;
        }
        let what = match m.kind {
            Kind::Symlink => format!("-> {}", sys.fs.read_link(&loc).unwrap().unwrap().display()),
            Kind::Dir => "dir".to_owned(),
            Kind::File => format!("file {:?}", sys.fs.read_string(&loc).unwrap().unwrap()),
            Kind::Other => "other".to_owned(),
        };
        out.insert(loc.rel_str().to_owned(), what);
    }
    out
}

#[test]
fn stow_ignore_list() {
    for yes in
        [".git", ".git/HEAD", "a/.git/x", "README.md", "LICENSE", "COPYING", "a/b~", "x,v", ".#lock", "#x#", "CVS"]
    {
        assert!(ignored(yes), "{yes}");
    }
    for no in [".config/README.md", "a/LICENSE", ".gitconfig", "~", ".zshrc", ".config/git/ignore"] {
        assert!(!ignored(no), "{no}");
    }
}

#[test]
fn relative_targets_are_stows() {
    let to = Path::new("/h/.local/share/othala/repo/stow/othala/.local/bin/othala");
    // What stow wrote on the machine this was ported on.
    assert_eq!(
        stow_target(Path::new("/h"), ".local/bin/othala", to),
        Path::new("../../.local/share/othala/repo/stow/othala/.local/bin/othala")
    );
    assert_eq!(stow_target(Path::new("/h"), ".zshenv", Path::new("/h/r/.zshenv")), Path::new("r/.zshenv"));
    assert_eq!(stow_target(Path::new("/h"), ".a/b", Path::new("/r/s/.a/b")), Path::new("../../r/s/.a/b"));
    assert_eq!(
        relative(Path::new("/h/.local/bin"), to),
        Path::new("../share/othala/repo/stow/othala/.local/bin/othala")
    );
    assert_eq!(normalize(Path::new("/a/./b/../c")), Path::new("/a/c"));
}

#[test]
fn links_everything_then_nothing_to_do() {
    let f = fixture();
    let s = run_link(&f);
    assert_eq!((s.ok, s.failed), (6, 0));
    insta::assert_debug_snapshot!(tree(&f.home()), @r#"
    {
        ".config": "dir",
        ".config/zsh": "dir",
        ".config/zsh/.zshrc": "-> ../../../repo/stow/zsh/.config/zsh/.zshrc",
        ".config/zsh/README.md": "-> ../../../repo/stow/zsh/.config/zsh/README.md",
        ".config/zsh/conf.d": "dir",
        ".config/zsh/conf.d/10-a.zsh": "-> ../../../../repo/stow/zsh/.config/zsh/conf.d/10-a.zsh",
        ".local/bin": "dir",
        ".local/bin/t": "-> ../../../repo/stow/bin/.local/bin/t",
        ".local/bin/tool": "-> ../../../repo/stow/bin/.local/bin/tool",
        ".zshenv": "-> ../repo/stow/zsh/.zshenv",
    }
    "#);
    let again = run_link(&f);
    assert_eq!((again.ok, again.skipped, again.id), (0, 6, None));
}

#[test]
fn a_link_spelled_differently_is_in_place() {
    let f = fixture();
    // Absolute, as another tool might have written it.
    symlink(f.stow().join("zsh/.zshenv"), f.home().join(".zshenv")).unwrap();
    let plan = plan::link(&f.sys, &StowDir::main(), &pkgs(&["zsh"]), "s").unwrap();
    let c = plan.changes.iter().find(|c| c.link().rel_str() == ".zshenv").unwrap();
    assert!(matches!(c, Change::InPlace { .. }), "{c:?}");
}

#[test]
fn conflicts_are_backed_up_and_rolled_back() {
    let f = fixture();
    put(&f.home().join(".zshenv"), "mine\n");
    std::fs::create_dir_all(f.home().join(".local/bin")).unwrap();
    symlink("/elsewhere", f.home().join(".local/bin/tool")).unwrap();
    let before = tree(&f.home());
    let s = run_link(&f);
    assert_eq!(s.ok, 6);
    let backup = f.home().join(".local/state/othala/backup/stamp");
    assert_eq!(std::fs::read_to_string(backup.join(".zshenv")).unwrap(), "mine\n");
    assert_eq!(std::fs::read_link(backup.join(".local/bin/tool")).unwrap(), Path::new("/elsewhere"));

    txn::rollback(&f.sys, &s.id.unwrap()).unwrap();
    assert_eq!(tree(&f.home()), before);
}

#[test]
fn stale_links_of_ours_are_relinked_and_dangling_ones_removed() {
    let f = fixture();
    run_link(&f);
    // Ours, pointing at the wrong file of the checkout.
    std::fs::remove_file(f.home().join(".zshenv")).unwrap();
    symlink("../repo/stow/zsh/.config/zsh/.zshrc", f.home().join(".zshenv")).unwrap();
    // The file behind a link left the package.
    std::fs::remove_file(f.stow().join("zsh/.config/zsh/conf.d/10-a.zsh")).unwrap();
    let plan = plan::link(&f.sys, &StowDir::main(), &all(&f), "s").unwrap();
    let kinds: Vec<_> = plan.pending().map(|c| (c.kind(), c.link().rel_str().to_owned())).collect();
    assert_eq!(kinds, [("relink", ".zshenv".to_owned()), ("stale", ".config/zsh/conf.d/10-a.zsh".to_owned())]);
    run_link(&f);
    let t = tree(&f.home());
    assert_eq!(t[".zshenv"], "-> ../repo/stow/zsh/.zshenv");
    assert!(!t.contains_key(".config/zsh/conf.d/10-a.zsh"));
}

#[test]
fn a_folded_directory_is_refused() {
    let f = fixture();
    std::fs::create_dir_all(f.home().join(".config")).unwrap();
    symlink("../../repo/stow/zsh/.config/zsh", f.home().join(".config/zsh")).unwrap();
    let err = plan::link(&f.sys, &StowDir::main(), &pkgs(&["zsh"]), "s").unwrap_err();
    assert!(err.to_string().contains("folded stow directory"), "{err}");
    assert!(crate::error::find_hint(&err).unwrap().contains("rm ~/.config/zsh"));
}

#[test]
fn a_path_in_two_packages_is_refused() {
    let f = fixture();
    put(&f.stow().join("bin/.zshenv"), "dup\n");
    let err = plan::link(&f.sys, &StowDir::main(), &all(&f), "s").unwrap_err();
    assert_eq!(err.to_string(), "~/.zshenv is in two stow packages: bin and zsh");
}

#[test]
fn unknown_package_names_the_known_ones() {
    let f = fixture();
    let err = StowDir::main().require(&f.sys, &pkgs(&["nope"])).unwrap_err();
    assert!(err.to_string().starts_with("unknown stow package: nope (in "), "{err}");
    assert_eq!(crate::error::find_hint(&err).unwrap(), "the packages are: bin, zsh");
}

#[test]
fn unlink_removes_only_its_own_links_and_keeps_directories() {
    let f = fixture();
    run_link(&f);
    std::fs::remove_file(f.home().join(".local/bin/tool")).unwrap();
    put(&f.home().join(".local/bin/tool"), "not a link\n");
    let s = run_unlink(&f, &["bin", "zsh"]);
    assert_eq!(s.ok, 5);
    insta::assert_debug_snapshot!(tree(&f.home()), @r#"
    {
        ".config": "dir",
        ".config/zsh": "dir",
        ".config/zsh/conf.d": "dir",
        ".local/bin": "dir",
        ".local/bin/tool": "file \"not a link\\n\"",
    }
    "#);
    assert_eq!(Journal::all(&f.sys).unwrap().len(), 2);
}

/// Where GNU stow is installed, it and the linker must leave the same tree:
/// the same links, spelled the same, and the same directories. Then both
/// unlink back to the same tree too.
#[test]
fn same_tree_as_gnu_stow_with_the_checkout_beside_home() {
    same_tree_as_gnu_stow(BESIDE);
}

/// The layout of a real machine, where stow's links are not the shortest.
#[test]
fn same_tree_as_gnu_stow_with_the_checkout_inside_home() {
    same_tree_as_gnu_stow(INSIDE);
}

fn same_tree_as_gnu_stow(checkout: &str) {
    let Ok(stow) = which::which("stow") else {
        eprintln!("stow is not installed; skipping the parity check");
        return;
    };
    let f = fixture_at(checkout);
    // Stow's twin: a copy of HOME, checkout included, so the links it
    // writes can be compared byte for byte with the linker's.
    let twin = f.t.path().join("twin");
    let cp = std::process::Command::new("cp").arg("-a").arg(f.home()).arg(&twin).status().unwrap();
    assert!(cp.success());
    let twin_stow = if checkout == INSIDE { twin.join(".local/share/othala/repo/stow") } else { f.stow() };
    // A dangling link into the stow directory, which a restow cleans up.
    for (home, stow_dir) in [(f.home(), f.stow()), (twin.clone(), twin_stow.clone())] {
        std::fs::create_dir_all(home.join(".config/zsh")).unwrap();
        let rel = relative(&home.join(".config/zsh"), &stow_dir.join("zsh/.config/zsh/gone.zsh"));
        symlink(rel, home.join(".config/zsh/gone.zsh")).unwrap();
    }

    let stow_run = |flag: &str| {
        let st = std::process::Command::new(&stow)
            .args(["--dir", twin_stow.to_str().unwrap(), "--target", twin.to_str().unwrap(), "--no-folding", flag])
            .args(["bin", "zsh"])
            .status()
            .unwrap();
        assert!(st.success());
    };

    run_link(&f);
    stow_run("--restow");
    assert_eq!(tree(&f.home()), tree(&twin));

    run_unlink(&f, &["bin", "zsh"]);
    stow_run("--delete");
    assert_eq!(tree(&f.home()), tree(&twin));
}
