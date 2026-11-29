//! Files, directories and links.

use std::path::PathBuf;

use anyhow::{Context, Result, anyhow, bail};
use serde::{Deserialize, Serialize};

use crate::sys::fs::{sha256, sha256_hex};
use crate::sys::{Kind, Loc, Sys};
use crate::txn::op::{Action, Precheck, Prev, Stash, Undo};

/// The ancestors of `loc` that do not exist yet, outermost first. An
/// ancestor that exists and is not a directory is an error.
pub fn missing_dirs(sys: &Sys, loc: &Loc) -> Result<Vec<Loc>> {
    let mut missing = Vec::new();
    let mut cur = loc.parent();
    while let Some(dir) = cur {
        if dir.is_root() {
            break;
        }
        match sys.fs.lstat(&dir)? {
            None => missing.push(dir.clone()),
            Some(m) if m.kind == Kind::Dir => break,
            Some(m)
                if m.kind == Kind::Symlink && sys.fs.stat(&dir).ok().flatten().is_some_and(|t| t.kind == Kind::Dir) =>
            {
                break;
            }
            Some(_) => bail!("{} is in the way: it is not a directory", sys.show(&dir)),
        }
        cur = dir.parent();
    }
    missing.reverse();
    Ok(missing)
}

/// What is at `loc` now, saving a file's bytes to the stash.
pub(super) fn capture(sys: &Sys, loc: &Loc, stash: &Stash) -> Result<Prev> {
    Ok(match sys.fs.lstat(loc)? {
        None => Prev::Absent,
        Some(m) => match m.kind {
            Kind::File => {
                let bytes = sys.fs.read(loc)?.unwrap_or_default();
                Prev::File { stash: stash.save(sys, &bytes)?, mode: m.mode }
            }
            Kind::Symlink => Prev::Link { target: sys.fs.read_link(loc)?.unwrap_or_default() },
            Kind::Dir => Prev::Dir,
            Kind::Other => bail!("{} is a special file", sys.show(loc)),
        },
    })
}

/// Put back what `capture` saw. Idempotent.
pub(super) fn restore(sys: &Sys, loc: &Loc, prev: &Prev) -> Result<()> {
    let now = sys.fs.lstat(loc)?;
    match prev {
        Prev::Absent => {
            if let Some(m) = now {
                if m.kind == Kind::Dir {
                    bail!("{} is now a directory; leaving it", sys.show(loc));
                }
                sys.fs.remove_file(loc)?;
            }
        }
        Prev::File { stash, mode } => {
            let bytes = sys
                .fs
                .read(stash)?
                .ok_or_else(|| anyhow!("the saved copy of {} is gone ({})", sys.show(loc), sys.show(stash)))?;
            let same = now.is_some_and(|m| m.kind == Kind::File && m.mode == *mode)
                && sys.fs.sha256(loc)?.is_some_and(|d| d == sha256(&bytes));
            if !same {
                if let Some(p) = loc.parent() {
                    sys.fs.create_dir_all(&p, 0o755)?;
                }
                sys.fs.write_atomic(loc, &bytes, *mode)?;
            }
        }
        Prev::Link { target } => {
            if sys.fs.read_link(loc)?.as_ref() != Some(target) {
                if let Some(p) = loc.parent() {
                    sys.fs.create_dir_all(&p, 0o755)?;
                }
                sys.fs.symlink_replace(target, loc)?;
            }
        }
        Prev::Dir => {
            if now.is_none() {
                sys.fs.create_dir_all(loc, 0o755)?;
            }
        }
    }
    Ok(())
}

/// Remove the directories an op created, innermost first, if still empty.
pub fn remove_made(sys: &Sys, made: &[Loc]) -> Result<()> {
    for dir in made.iter().rev() {
        match sys.fs.lstat(dir)? {
            Some(m) if m.kind == Kind::Dir => {
                if sys.fs.list(dir)?.is_empty() {
                    sys.fs.remove_dir(dir)?;
                } else {
                    tracing::debug!("leaving {}: not empty", sys.show(dir));
                }
            }
            _ => {}
        }
    }
    Ok(())
}

// --- WriteFile --------------------------------------------------------------

/// Write a whole file, atomically.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct WriteFile {
    pub loc: Loc,
    /// Not journalled: a revert needs only what was there before.
    #[serde(skip)]
    pub content: Vec<u8>,
    pub sha256: String,
    pub mode: u32,
}

impl WriteFile {
    pub fn new(loc: Loc, content: impl Into<Vec<u8>>, mode: u32) -> Self {
        let content = content.into();
        Self { sha256: sha256_hex(&sha256(&content)), loc, content, mode }
    }
}

impl Action for WriteFile {
    fn describe(&self, sys: &Sys) -> String {
        format!("write {}", sys.show(&self.loc))
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        missing_dirs(sys, &self.loc)?;
        Ok(match sys.fs.lstat(&self.loc)? {
            Some(m) if m.kind == Kind::Dir => Precheck::blocked(format!("{} is a directory", sys.show(&self.loc))),
            Some(m) if m.kind == Kind::File && m.mode == self.mode => {
                if sys.fs.sha256(&self.loc)?.is_some_and(|d| sha256_hex(&d) == self.sha256) {
                    Precheck::AlreadyDone
                } else {
                    Precheck::Ready
                }
            }
            _ => Precheck::Ready,
        })
    }

    fn prepare(&self, sys: &Sys, stash: &Stash) -> Result<Undo> {
        Ok(Undo::Path { prev: capture(sys, &self.loc, stash)?, made: missing_dirs(sys, &self.loc)? })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        if let Some(p) = self.loc.parent() {
            sys.fs.create_dir_all(&p, 0o755)?;
        }
        sys.fs.write_atomic(&self.loc, &self.content, self.mode)?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        let m = sys.fs.lstat(&self.loc)?.ok_or_else(|| anyhow!("{} is missing", sys.show(&self.loc)))?;
        if m.kind != Kind::File || m.mode != self.mode {
            bail!("{} is not a file with mode {:o}", sys.show(&self.loc), self.mode);
        }
        let got = sys.fs.sha256(&self.loc)?.map(|d| sha256_hex(&d)).unwrap_or_default();
        if got != self.sha256 {
            bail!("{} does not hold what was written", sys.show(&self.loc));
        }
        Ok(())
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Path { prev, made } = undo else { bail!("write: unexpected undo record") };
        restore(sys, &self.loc, prev)?;
        remove_made(sys, made)
    }
}

// --- Mkdir ------------------------------------------------------------------

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Mkdir {
    pub loc: Loc,
    pub mode: u32,
}

impl Action for Mkdir {
    fn describe(&self, sys: &Sys) -> String {
        format!("create {}/", sys.show(&self.loc))
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        missing_dirs(sys, &self.loc)?;
        Ok(match sys.fs.lstat(&self.loc)? {
            Some(m) if m.kind == Kind::Dir => Precheck::AlreadyDone,
            Some(_) => Precheck::blocked(format!("{} exists and is not a directory", sys.show(&self.loc))),
            None => Precheck::Ready,
        })
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        let mut made = missing_dirs(sys, &self.loc)?;
        if sys.fs.lstat(&self.loc)?.is_none() {
            made.push(self.loc.clone());
        }
        Ok(Undo::Path { prev: Prev::Absent, made })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.fs.create_dir_all(&self.loc, self.mode)?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        match sys.fs.lstat(&self.loc)? {
            Some(m) if m.kind == Kind::Dir => Ok(()),
            _ => bail!("{} is not a directory", sys.show(&self.loc)),
        }
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Path { made, .. } = undo else { bail!("mkdir: unexpected undo record") };
        remove_made(sys, made)
    }
}

// --- Symlink ----------------------------------------------------------------

/// A symlink at `link` whose contents are `target`.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Symlink {
    pub link: Loc,
    pub target: PathBuf,
    /// Move whatever is in the way here first. Without it, anything in the
    /// way blocks the op, except a symlink when `replace_link` is set.
    pub backup: Option<Loc>,
    /// Replace an existing symlink (a stale link of ours).
    pub replace_link: bool,
}

impl Symlink {
    fn is_done(&self, sys: &Sys) -> Result<bool> {
        Ok(sys.fs.read_link(&self.link)?.as_ref() == Some(&self.target))
    }
}

impl Action for Symlink {
    fn describe(&self, sys: &Sys) -> String {
        match &self.backup {
            Some(b) if sys.fs.lstat(&self.link).ok().flatten().is_some() => {
                format!("link {} → {} (backing up to {})", sys.show(&self.link), self.target.display(), sys.show(b))
            }
            _ => format!("link {} → {}", sys.show(&self.link), self.target.display()),
        }
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        missing_dirs(sys, &self.link)?;
        if self.is_done(sys)? {
            return Ok(Precheck::AlreadyDone);
        }
        Ok(match sys.fs.lstat(&self.link)? {
            None => Precheck::Ready,
            Some(_) if self.backup.is_some() => Precheck::Ready,
            Some(m) if m.kind == Kind::Symlink && self.replace_link => Precheck::Ready,
            Some(_) => Precheck::blocked(format!("{} exists and is not ours", sys.show(&self.link))),
        })
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        let prev = match sys.fs.lstat(&self.link)? {
            Some(m) if m.kind == Kind::Symlink => {
                Prev::Link { target: sys.fs.read_link(&self.link)?.unwrap_or_default() }
            }
            // A file or directory is moved to `backup`, not copied; the
            // revert moves it back.
            Some(_) => Prev::Dir,
            None => Prev::Absent,
        };
        let mut made = missing_dirs(sys, &self.link)?;
        if prev != Prev::Absent
            && !matches!(prev, Prev::Link { .. } if self.replace_link)
            && let Some(b) = &self.backup
        {
            made.splice(0..0, missing_dirs(sys, b)?);
        }
        Ok(Undo::Path { prev, made })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        if let Some(p) = self.link.parent() {
            sys.fs.create_dir_all(&p, 0o755)?;
        }
        match sys.fs.lstat(&self.link)? {
            None => sys.fs.symlink(&self.target, &self.link),
            Some(m) if m.kind == Kind::Symlink && self.replace_link => sys.fs.symlink_replace(&self.target, &self.link),
            Some(_) => {
                let backup = self.backup.as_ref().ok_or_else(|| anyhow!("{} is in the way", sys.show(&self.link)))?;
                if sys.fs.lstat(backup)?.is_some() {
                    bail!("the backup {} already exists", sys.show(backup));
                }
                if let Some(p) = backup.parent() {
                    sys.fs.create_dir_all(&p, 0o700)?;
                }
                sys.fs.rename(&self.link, backup).context("backing up")?;
                sys.fs.symlink(&self.target, &self.link)
            }
        }?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if self.is_done(sys)? {
            Ok(())
        } else {
            bail!("{} does not point at {}", sys.show(&self.link), self.target.display())
        }
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Path { prev, made } = undo else { bail!("link: unexpected undo record") };
        if self.is_done(sys)? {
            sys.fs.remove_file(&self.link)?;
        }
        match prev {
            Prev::Link { target } => {
                if sys.fs.lstat(&self.link)?.is_none() {
                    sys.fs.symlink(target, &self.link)?;
                }
            }
            Prev::Dir | Prev::File { .. } => {
                if let Some(b) = &self.backup
                    && sys.fs.lstat(b)?.is_some()
                    && sys.fs.lstat(&self.link)?.is_none()
                {
                    sys.fs.rename(b, &self.link)?;
                }
            }
            Prev::Absent => {}
        }
        remove_made(sys, made)
    }
}

// --- Remove -----------------------------------------------------------------

/// Remove a file or a symlink. It is moved into the transaction's trash, not
/// deleted, so a revert can move it back; the trash goes when the journal is pruned.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Remove {
    pub loc: Loc,
    /// Remove the parent directories left empty, up to (not including) this.
    pub prune_up_to: Option<Loc>,
}

impl Action for Remove {
    fn describe(&self, sys: &Sys) -> String {
        format!("remove {}", sys.show(&self.loc))
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        Ok(match sys.fs.lstat(&self.loc)? {
            None => Precheck::AlreadyDone,
            Some(m) if m.kind == Kind::Dir => Precheck::blocked(format!("{} is a directory", sys.show(&self.loc))),
            Some(_) => Precheck::Ready,
        })
    }

    fn prepare(&self, _: &Sys, stash: &Stash) -> Result<Undo> {
        Ok(Undo::Trashed { trash: stash.trash_loc()? })
    }

    fn apply(&self, sys: &Sys, undo: &Undo) -> Result<Option<String>> {
        let Undo::Trashed { trash } = undo else { bail!("remove: unexpected undo record") };
        if let Some(p) = trash.parent() {
            sys.fs.create_dir_all(&p, 0o700)?;
        }
        sys.fs.rename(&self.loc, trash)?;
        if let Some(stop) = &self.prune_up_to {
            let mut cur = self.loc.parent();
            while let Some(dir) = cur {
                if !dir.starts_with(stop) || &dir == stop || !sys.fs.list(&dir)?.is_empty() {
                    break;
                }
                sys.fs.remove_dir(&dir)?;
                cur = dir.parent();
            }
        }
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if sys.fs.lstat(&self.loc)?.is_some() {
            bail!("{} is still there", sys.show(&self.loc));
        }
        Ok(())
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Trashed { trash } = undo else { bail!("remove: unexpected undo record") };
        if sys.fs.lstat(trash)?.is_some() && sys.fs.lstat(&self.loc)?.is_none() {
            if let Some(p) = self.loc.parent() {
                sys.fs.create_dir_all(&p, 0o755)?;
            }
            sys.fs.rename(trash, &self.loc)?;
        }
        Ok(())
    }
}

// --- Move -------------------------------------------------------------------

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Move {
    pub from: Loc,
    pub to: Loc,
}

impl Action for Move {
    fn describe(&self, sys: &Sys) -> String {
        format!("move {} → {}", sys.show(&self.from), sys.show(&self.to))
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        let from = sys.fs.lstat(&self.from)?;
        let to = sys.fs.lstat(&self.to)?;
        Ok(match (from, to) {
            (None, Some(_)) => Precheck::AlreadyDone,
            (None, None) => Precheck::blocked(format!("{} does not exist", sys.show(&self.from))),
            (Some(_), Some(_)) => Precheck::blocked(format!("{} already exists", sys.show(&self.to))),
            (Some(_), None) => Precheck::Ready,
        })
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Path { prev: Prev::Absent, made: missing_dirs(sys, &self.to)? })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        if let Some(p) = self.to.parent() {
            sys.fs.create_dir_all(&p, 0o755)?;
        }
        sys.fs.rename(&self.from, &self.to)?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if sys.fs.lstat(&self.from)?.is_none() && sys.fs.lstat(&self.to)?.is_some() {
            Ok(())
        } else {
            bail!("{} was not moved", sys.show(&self.from))
        }
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Path { made, .. } = undo else { bail!("move: unexpected undo record") };
        if sys.fs.lstat(&self.from)?.is_none() && sys.fs.lstat(&self.to)?.is_some() {
            sys.fs.rename(&self.to, &self.from)?;
        }
        remove_made(sys, made)
    }
}
