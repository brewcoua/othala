//! Tests for `GuardFiles`, and the op that stands in for an installer.
#![allow(clippy::disallowed_methods, clippy::disallowed_types)]

use std::sync::{Arc, Mutex};

use tracing_subscriber::layer::SubscriberExt;

use super::*;
use crate::txn::journal::Journal;
use crate::txn::ops::fault::{Fail, Fault};
use crate::txn::{Txn, rollback};

/// Appends a line to a file, following links: what an installer does to
/// `~/.zshrc`. Not undone by itself.
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct Append {
    pub path: std::path::PathBuf,
    pub line: String,
    /// Replace the path (a link, say) with a new file, as `sed -i` does.
    pub replace: bool,
}

impl Action for Append {
    fn describe(&self, _: &Sys) -> String {
        format!("append to {}", self.path.display())
    }

    fn reversibility(&self) -> crate::txn::Reversibility {
        crate::txn::Reversibility::None
    }

    fn precheck(&self, _: &Sys) -> Result<Precheck> {
        Ok(Precheck::Ready)
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, _: &Sys, _: &Undo) -> Result<Option<String>> {
        use std::io::Write;
        if self.replace {
            std::fs::remove_file(&self.path)?;
        }
        let mut f = std::fs::OpenOptions::new().append(true).create(true).open(&self.path)?;
        writeln!(f, "{}", self.line)?;
        Ok(None)
    }

    fn verify(&self, _: &Sys) -> Result<()> {
        Ok(())
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        Ok(())
    }
}

/// Collects the messages logged while `f` runs.
struct Collect(Arc<Mutex<Vec<String>>>);

struct Msg<'a>(&'a mut String);

impl tracing::field::Visit for Msg<'_> {
    fn record_debug(&mut self, f: &tracing::field::Field, v: &dyn std::fmt::Debug) {
        if f.name() == "message" {
            *self.0 = format!("{v:?}");
        }
    }
}

impl<S: tracing::Subscriber> tracing_subscriber::Layer<S> for Collect {
    fn on_event(&self, e: &tracing::Event<'_>, _: tracing_subscriber::layer::Context<'_, S>) {
        let mut m = String::new();
        e.record(&mut Msg(&mut m));
        self.0.lock().unwrap_or_else(std::sync::PoisonError::into_inner).push(m);
    }
}

fn logged<T>(f: impl FnOnce() -> T) -> (T, Vec<String>) {
    let log = Arc::new(Mutex::new(Vec::new()));
    let sub = tracing_subscriber::registry().with(Collect(log.clone()));
    let out = tracing::subscriber::with_default(sub, f);
    let lines = log.lock().unwrap_or_else(std::sync::PoisonError::into_inner).clone();
    (out, lines)
}

use crate::testing::Sandbox;

/// `~/.zshrc` and `~/.config/fish/config.fish` link into the checkout.
fn machine() -> Sandbox {
    let s = Sandbox::new();
    s.put(&s.repo().join("zsh/zshrc"), "export A=1\n");
    s.put(&s.repo().join("fish/config.fish"), "set A 1\n");
    s.symlink(&s.repo().join("zsh/zshrc").to_string_lossy(), &s.home().join(".zshrc"));
    std::fs::create_dir_all(s.home().join(".config/fish")).unwrap();
    s.symlink(&s.repo().join("fish/config.fish").to_string_lossy(), &s.home().join(".config/fish/config.fish"));
    s.put(&s.home().join(".bashrc"), "plain\n");
    s
}

fn install(s: &Sandbox) -> Vec<crate::txn::Op> {
    let zshrc = s.home().join(".zshrc");
    let fish = s.home().join(".config/fish/config.fish");
    vec![
        GuardFiles::begin().into(),
        Append { path: zshrc, line: "export PATH=$HOME/.tool/bin:$PATH".into(), replace: false }.into(),
        Append { path: fish, line: "fish_add_path ~/.tool/bin".into(), replace: false }.into(),
        Append { path: s.home().join(".bashrc"), line: "source ~/.tool/env".into(), replace: false }.into(),
        Append { path: s.home().join(".config/fish/conf.d-new.fish"), line: "new".into(), replace: false }.into(),
        Append { path: s.home().join(".profile"), line: "made".into(), replace: false }.into(),
        GuardFiles::end().into(),
    ]
}

#[test]
#[allow(clippy::many_single_char_names)]
fn guard_end_leaves_the_checkout_byte_identical_and_logs_the_added_lines() {
    let s = machine();
    let z = s.repo().join("zsh/zshrc");
    let f = s.repo().join("fish/config.fish");
    let mut t = Txn::new(&s.sys, "test", "install", false);
    t.extend(install(&s));
    let (r, log) = logged(|| t.run());
    let sum = r.unwrap();
    assert_eq!(sum.ok, 7);
    assert_eq!(s.read(&z).unwrap(), "export A=1\n");
    assert_eq!(s.read(&f).unwrap(), "set A 1\n");
    assert_eq!(s.read(&s.home().join(".bashrc")).unwrap(), "plain\n");
    assert!(!s.home().join(".profile").exists());
    assert!(!s.home().join(".config/fish/conf.d-new.fish").exists());
    assert!(std::fs::symlink_metadata(s.home().join(".zshrc")).unwrap().is_symlink());
    let log = log.join("\n");
    for line in ["export PATH=$HOME/.tool/bin:$PATH", "fish_add_path ~/.tool/bin", "source ~/.tool/env", "made"] {
        assert!(log.contains(line), "{line} not logged:\n{log}");
    }
}

#[test]
fn guard_end_puts_back_a_link_the_installer_replaced() {
    let s = machine();
    let zshrc = s.home().join(".zshrc");
    let target = std::fs::read_link(&zshrc).unwrap();
    let mut t = Txn::new(&s.sys, "test", "replace", false);
    t.push(GuardFiles::begin());
    t.push(Append { path: zshrc.clone(), line: "x".into(), replace: true });
    t.push(GuardFiles::end());
    t.run().unwrap();
    assert_eq!(std::fs::read_link(&zshrc).unwrap(), target);
    assert_eq!(s.read(&s.repo().join("zsh/zshrc")).unwrap(), "export A=1\n");
}

#[test]
fn guard_rollback_after_begin_restores() {
    let s = machine();
    let mut t = Txn::new(&s.sys, "test", "install", false);
    // The last op fails after the installer ran; `end` never does.
    t.extend(install(&s).into_iter().take(6));
    t.push(Fault { fail: Fail::Apply, ..Fault::default() });
    assert!(t.run().is_err());
    assert_eq!(s.read(&s.repo().join("zsh/zshrc")).unwrap(), "export A=1\n");
    assert_eq!(s.read(&s.repo().join("fish/config.fish")).unwrap(), "set A 1\n");
    assert_eq!(s.read(&s.home().join(".bashrc")).unwrap(), "plain\n");
    assert!(!s.home().join(".profile").exists());
    assert!(!s.home().join(".config/fish/conf.d-new.fish").exists());
}

#[test]
fn guard_unfinished_run_rolls_back_from_the_journal() {
    let s = machine();
    let mut t = Txn::new(&s.sys, "test", "install", false);
    t.extend(install(&s).into_iter().take(4));
    let id = t.run().unwrap().id.unwrap();
    assert_ne!(s.read(&s.repo().join("zsh/zshrc")).unwrap(), "export A=1\n");
    // Killed after the installer: no `end`, journal in progress.
    let mut j = Journal::load(&s.sys, &id).unwrap();
    j.status = crate::txn::TxnStatus::InProgress;
    j.save(&s.sys).unwrap();
    rollback(&s.sys, &id).unwrap();
    assert_eq!(s.read(&s.repo().join("zsh/zshrc")).unwrap(), "export A=1\n");
    assert_eq!(s.read(&s.home().join(".bashrc")).unwrap(), "plain\n");
}

#[test]
fn guard_end_without_begin_is_refused() {
    let s = machine();
    let mut t = Txn::new(&s.sys, "test", "x", false);
    t.push(GuardFiles::end());
    assert!(t.run().is_err());
}

#[test]
fn added_lines_are_the_new_ones() {
    assert_eq!(added_lines("a\nb\n", "a\nb\n\nc\n"), vec!["c".to_owned()]);
    assert!(added_lines("a\n", "a\n").is_empty());
}
