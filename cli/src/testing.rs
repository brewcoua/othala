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
        for d in [&home, &repo, &etc] {
            std::fs::create_dir_all(d).unwrap_or_else(|e| panic!("{e}"));
        }
        let paths = Paths::under(&home, &repo);
        let fs = Fs::new(BTreeMap::from([
            (Root::Home, paths.home.clone()),
            (Root::Repo, paths.root.clone()),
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

    pub fn home(&self) -> &Path {
        &self.sys.paths.home
    }

    pub fn repo(&self) -> &Path {
        &self.sys.paths.root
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

    /// Copy a file from the real checkout into the sandbox's, at the same
    /// place: tests that the repository's own data parses.
    pub fn from_checkout(&self, rel: &str) {
        let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join(rel);
        let text = std::fs::read_to_string(&source).unwrap_or_else(|e| panic!("{}: {e}", source.display()));
        self.put(&self.repo().join(rel), &text);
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
