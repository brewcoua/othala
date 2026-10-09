//! A throwaway machine for tests: a home, a checkout and an `/etc` under
//! one temporary directory, and a [`FakeRunner`] in place of every program.
#![allow(clippy::disallowed_methods, clippy::disallowed_types, clippy::missing_panics_doc)]

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::sync::Arc;

use crate::paths::Paths;
use crate::sys::proc::FakeRunner;
use crate::sys::{Fs, Root, Sys};

pub struct Sandbox {
    pub sys: Sys,
    pub fake: Arc<FakeRunner>,
    pub dir: tempfile::TempDir,
}

impl Default for Sandbox {
    fn default() -> Self {
        Self::new()
    }
}

impl Sandbox {
    pub fn new() -> Self {
        let dir = tempfile::tempdir().unwrap_or_else(|e| panic!("{e}"));
        let home = dir.path().join("home");
        let repo = dir.path().join("repo");
        let etc = dir.path().join("etc");
        let shell = dir.path().join("shell");
        for d in [&home, &repo, &shell, &etc] {
            std::fs::create_dir_all(d).unwrap_or_else(|e| panic!("{e}"));
        }
        let mut paths = Paths::under(&home, &repo);
        paths.shell_root = shell;
        let fs = Fs::new(BTreeMap::from([
            (Root::Home, paths.home.clone()),
            (Root::Repo, paths.root.clone()),
            (Root::Shell, paths.shell_root.clone()),
            (Root::State, paths.state.clone()),
            (Root::Cache, paths.cache.clone()),
            (Root::Config, paths.config.clone()),
            (Root::Data, paths.data.clone()),
            (Root::Etc, etc),
        ]));
        let fake = Arc::new(FakeRunner::new());
        let sys = Sys { paths, fs, run: fake.clone() };
        Self { sys, fake, dir }
    }

    /// A second system layer over the same directories and runner.
    pub fn sys(&self) -> Sys {
        Sys { paths: self.sys.paths.clone(), fs: Fs::new(self.roots()), run: self.fake.clone() }
    }

    fn roots(&self) -> BTreeMap<Root, PathBuf> {
        let p = &self.sys.paths;
        BTreeMap::from([
            (Root::Home, p.home.clone()),
            (Root::Repo, p.root.clone()),
            (Root::Shell, p.shell_root.clone()),
            (Root::State, p.state.clone()),
            (Root::Cache, p.cache.clone()),
            (Root::Config, p.config.clone()),
            (Root::Data, p.data.clone()),
            (Root::Etc, self.etc()),
        ])
    }

    /// A non-interactive command context over this sandbox.
    pub fn ctx(&self, command: &str) -> crate::context::Ctx {
        crate::context::Ctx {
            sys: self.sys(),
            dry_run: false,
            prompt: crate::ui::Prompter::non_interactive(false),
            caps: crate::ui::Caps::plain(),
            command: command.to_owned(),
            held: std::sync::Mutex::default(),
        }
    }

    pub fn home(&self) -> &Path {
        &self.sys.paths.home
    }

    pub fn repo(&self) -> &Path {
        &self.sys.paths.root
    }

    pub fn shell(&self) -> &Path {
        &self.sys.paths.shell_root
    }

    pub fn etc(&self) -> PathBuf {
        self.dir.path().join("etc")
    }

    /// Write a file, creating its parents.
    pub fn put(&self, path: &Path, content: &str) {
        if let Some(p) = path.parent() {
            std::fs::create_dir_all(p).unwrap_or_else(|e| panic!("{e}"));
        }
        std::fs::write(path, content).unwrap_or_else(|e| panic!("{e}"));
    }

    pub fn read(&self, path: &Path) -> Option<String> {
        std::fs::read_to_string(path).ok()
    }

    /// Replace whatever is at `link` with a symlink to `target`.
    pub fn symlink(&self, target: &str, link: &Path) {
        let _ = std::fs::remove_file(link);
        std::os::unix::fs::symlink(target, link).unwrap_or_else(|e| panic!("{e}"));
    }

    /// Copy a file from `tests/fixtures/` into the sandbox, at the same
    /// place: tests that representative data parses. `shells/` comes from
    /// the shell fixture and goes to the shell root, the rest from the
    /// config fixture to the config root.
    pub fn from_fixture(&self, rel: &str) {
        let (kind, root) = if rel.starts_with("shells/") { ("shell", self.shell()) } else { ("config", self.repo()) };
        let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures").join(kind).join(rel);
        let text = std::fs::read_to_string(&source).unwrap_or_else(|e| panic!("{}: {e}", source.display()));
        self.put(&root.join(rel), &text);
    }

    /// Remove a file or a whole tree.
    pub fn remove(&self, path: &Path) {
        let r = if path.is_dir() { std::fs::remove_dir_all(path) } else { std::fs::remove_file(path) };
        r.unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    }

    /// The commands run so far.
    pub fn commands(&self) -> Vec<String> {
        self.fake.commands()
    }

    /// Pretend these programs are not installed.
    pub fn missing(&self, programs: &[&str]) {
        let mut m = self.fake.missing.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
        m.extend(programs.iter().map(|p| (*p).to_owned()));
    }
}
