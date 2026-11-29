//! Keep installers out of shell rc files.
//!
//! Installers append to `~/.zshrc` and friends, and here those are links
//! into the config checkout, so the write lands in the repository. A
//! transaction brackets the ops that run an installer with two
//! [`GuardFiles`] ops:
//!
//! ```text
//! GuardFiles::begin()   record ~/.zshrc, ~/.zshenv, ~/.bashrc, ~/.profile,
//!                       ~/.bash_profile and every file under ~/.config/fish/
//! ...the installer...
//! GuardFiles::end()     put back what changed, log the lines it added
//! ```
//!
//! - `begin` follows each link to the real file (usually in the checkout,
//!   outside `$HOME`) and records both the link and the file: the file's
//!   bytes and mode go to the transaction's stash, and a manifest naming
//!   every record goes next to them. The journalled undo is only the
//!   manifest's location, so a kill after `begin` still leaves everything
//!   `revert` needs on disk.
//! - `end` runs in the same transaction, so its stash directory is `begin`'s:
//!   it reads the manifest from there. Files that changed are written back,
//!   files that did not exist are removed, links that were replaced are
//!   relinked, and each added line is logged (a warning), so a needed line
//!   can go into the module's own zsh fragment.
//! - Reverting `begin` (a failure, Ctrl+C, `othala heal`) does the same
//!   restoring without the log, whether or not `end` ran. Reverting `end`
//!   does nothing: `begin`'s revert comes after it.
//!
//! Both ops are always `Ready`, so a transaction holding them is never
//! skipped as already done; push them only around ops that will run.
//! Directories an installer created under `~/.config/fish/` are left.

use std::collections::HashSet;

use anyhow::{Context, Result, bail};
use serde::{Deserialize, Serialize};

use super::fs::{capture, restore};
use crate::sys::{Kind, Loc, Root, Sys};
use crate::txn::op::{Action, Precheck, Prev, Stash, Undo};

const FILES: [&str; 5] = [".zshrc", ".zshenv", ".bashrc", ".profile", ".bash_profile"];
const DIRS: [&str; 1] = [".config/fish"];
/// Links followed before giving up on a loop.
const MAX_HOPS: usize = 8;
/// Stash slots for guarded files start here, clear of the ops' own.
const SLOT_BASE: usize = 1_000_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Phase {
    Begin,
    End,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct GuardFiles {
    pub phase: Phase,
}

impl GuardFiles {
    pub fn begin() -> Self {
        Self { phase: Phase::Begin }
    }

    pub fn end() -> Self {
        Self { phase: Phase::End }
    }
}

/// What one path held before: a file, a link, or nothing.
#[derive(Clone, Debug, Serialize, Deserialize)]
struct Record {
    loc: Loc,
    prev: Prev,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
struct Manifest {
    records: Vec<Record>,
    /// Real directories scanned; a regular file or link in one that has no
    /// record is new.
    dirs: Vec<Loc>,
}

/// Something that no longer matches its record.
struct Drift {
    loc: Loc,
    prev: Prev,
    added: Vec<String>,
}

fn manifest_loc(stash: &Stash) -> Result<Loc> {
    Ok(stash.dir.join("guard/manifest.json")?)
}

fn load(sys: &Sys, loc: &Loc) -> Result<Manifest> {
    let bytes = sys.fs.read(loc)?.with_context(|| format!("the guard record {} is gone", sys.show(loc)))?;
    serde_json::from_slice(&bytes).with_context(|| format!("reading {}", sys.show(loc)))
}

/// Where the link at `link` points, as a location, or `None` when that is
/// outside every directory othala manages.
fn hop(sys: &Sys, link: &Loc, target: &std::path::Path) -> Option<Loc> {
    let mut abs = if target.is_absolute() {
        std::path::PathBuf::new()
    } else {
        sys.fs.abs(&link.parent().unwrap_or_else(|| Loc::root_of(link.root())))
    };
    for c in target.components() {
        match c {
            std::path::Component::ParentDir => {
                abs.pop();
            }
            std::path::Component::CurDir => {}
            c => abs.push(c),
        }
    }
    sys.fs.locate(&abs)
}

/// `loc` and every link target after it, ending at a file, a missing path
/// or a directory.
fn chain(sys: &Sys, loc: &Loc) -> Result<Vec<Loc>> {
    let mut out = vec![loc.clone()];
    for _ in 0..MAX_HOPS {
        let cur = out.last().unwrap_or(loc);
        let Some(target) = sys.fs.read_link(cur)? else { return Ok(out) };
        let Some(next) = hop(sys, cur, &target) else {
            tracing::warn!("{} points outside what othala manages; its target is not guarded", sys.show(cur));
            return Ok(out);
        };
        out.push(next);
    }
    tracing::warn!("{}: too many links; the last is not guarded", sys.show(loc));
    Ok(out)
}

fn snapshot(sys: &Sys, stash: &Stash) -> Result<Manifest> {
    let mut m = Manifest::default();
    let mut paths: Vec<Loc> = Vec::new();
    for rel in FILES {
        paths.push(Loc::new(Root::Home, rel)?);
    }
    for rel in DIRS {
        let links = chain(sys, &Loc::new(Root::Home, rel)?)?;
        let Some(dir) = links.last().filter(|l| sys.fs.lstat(l).is_ok_and(|m| m.is_some_and(|m| m.kind == Kind::Dir)))
        else {
            continue;
        };
        for (child, meta) in sys.fs.walk(dir)? {
            if matches!(meta.kind, Kind::File | Kind::Symlink) {
                paths.push(child);
            }
        }
        m.dirs.push(dir.clone());
    }
    let mut seen = HashSet::new();
    for loc in paths.iter().map(|p| chain(sys, p)).collect::<Result<Vec<_>>>()?.into_iter().flatten() {
        if !seen.insert(loc.clone()) {
            continue;
        }
        if sys.fs.lstat(&loc)?.is_some_and(|meta| meta.kind == Kind::Dir) {
            continue;
        }
        let slot = Stash { dir: stash.dir.clone(), index: SLOT_BASE + stash.index * 1000 + m.records.len() };
        let prev = capture(sys, &loc, &slot)?;
        m.records.push(Record { loc, prev });
    }
    Ok(m)
}

/// Lines of `after` that `before` does not have.
fn added_lines(before: &str, after: &str) -> Vec<String> {
    let had: HashSet<&str> = before.lines().collect();
    after.lines().filter(|l| !l.trim().is_empty() && !had.contains(l)).map(str::to_owned).collect()
}

fn text(sys: &Sys, loc: &Loc) -> Result<String> {
    match sys.fs.lstat(loc)? {
        Some(m) if m.kind == Kind::File => {
            Ok(String::from_utf8_lossy(&sys.fs.read(loc)?.unwrap_or_default()).into_owned())
        }
        _ => Ok(String::new()),
    }
}

/// Everything that differs from the manifest.
fn drift(sys: &Sys, m: &Manifest) -> Result<Vec<Drift>> {
    let mut out = Vec::new();
    for r in &m.records {
        let now = sys.fs.lstat(&r.loc)?;
        let (changed, before) = match &r.prev {
            Prev::File { stash, mode } => {
                let bytes =
                    sys.fs.read(stash)?.with_context(|| format!("the saved copy of {} is gone", sys.show(&r.loc)))?;
                let same = now.is_some_and(|n| n.kind == Kind::File && n.mode == *mode)
                    && sys.fs.read(&r.loc)?.is_some_and(|b| b == bytes);
                (!same, String::from_utf8_lossy(&bytes).into_owned())
            }
            Prev::Link { target } => (sys.fs.read_link(&r.loc)?.as_ref() != Some(target), String::new()),
            Prev::Absent => (now.is_some(), String::new()),
            Prev::Dir => (false, String::new()),
        };
        if changed {
            let added = added_lines(&before, &text(sys, &r.loc)?);
            out.push(Drift { loc: r.loc.clone(), prev: r.prev.clone(), added });
        }
    }
    let known: HashSet<&Loc> = m.records.iter().map(|r| &r.loc).collect();
    for dir in &m.dirs {
        for (child, meta) in sys.fs.walk(dir)? {
            if matches!(meta.kind, Kind::File | Kind::Symlink) && !known.contains(&child) {
                let added = added_lines("", &text(sys, &child)?);
                out.push(Drift { loc: child, prev: Prev::Absent, added });
            }
        }
    }
    Ok(out)
}

/// Put every drifted path back; returns how many there were.
fn put_back(sys: &Sys, m: &Manifest, log: bool) -> Result<usize> {
    let drifted = drift(sys, m)?;
    for d in &drifted {
        if log {
            for line in &d.added {
                tracing::warn!("an installer added to {}: {line}", sys.show(&d.loc));
            }
        }
        restore(sys, &d.loc, &d.prev)?;
    }
    Ok(drifted.len())
}

impl Action for GuardFiles {
    fn describe(&self, _: &Sys) -> String {
        match self.phase {
            Phase::Begin => "guard the shell rc files".to_owned(),
            Phase::End => "put the shell rc files back".to_owned(),
        }
    }

    fn precheck(&self, _: &Sys) -> Result<Precheck> {
        Ok(Precheck::Ready)
    }

    fn prepare(&self, sys: &Sys, stash: &Stash) -> Result<Undo> {
        let loc = manifest_loc(stash)?;
        if self.phase == Phase::Begin {
            let m = snapshot(sys, stash)?;
            if let Some(p) = loc.parent() {
                sys.fs.create_dir_all(&p, 0o700)?;
            }
            // Written last: a manifest implies every copy it names exists.
            sys.fs.write_atomic(&loc, &serde_json::to_vec(&m)?, 0o600)?;
        } else if sys.fs.lstat(&loc)?.is_none() {
            bail!("no GuardFiles::begin earlier in this transaction");
        }
        Ok(Undo::Guard { manifest: loc })
    }

    fn apply(&self, sys: &Sys, undo: &Undo) -> Result<Option<String>> {
        let Undo::Guard { manifest } = undo else { bail!("guard: unexpected undo record") };
        if self.phase == Phase::Begin {
            return Ok(None);
        }
        let n = put_back(sys, &load(sys, manifest)?, true)?;
        Ok((n > 0).then(|| format!("{n} restored")))
    }

    fn verify(&self, _: &Sys) -> Result<()> {
        Ok(())
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Guard { manifest } = undo else { bail!("guard: unexpected undo record") };
        if self.phase == Phase::End {
            return Ok(());
        }
        put_back(sys, &load(sys, manifest)?, false).map(drop)
    }
}

#[cfg(test)]
pub mod tests;
