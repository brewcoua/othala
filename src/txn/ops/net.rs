//! Downloads: a wallpaper from its manifest entry.

use std::time::Duration;

use anyhow::{Context, Result, bail};
use serde::{Deserialize, Serialize};

use crate::sys::fs::sha256_hex;
use crate::sys::net::{self, Expect};
use crate::sys::{Loc, Sys};
use crate::txn::op::{Action, Precheck, Prev, Stash, Undo};
use crate::txn::ops::fs::{missing_dirs, remove_made};

const TIMEOUT: Duration = Duration::from_secs(120);

/// Fetch `url` to `dest`, which must hash to `sha256`.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Fetch {
    pub id: String,
    pub url: String,
    pub dest: Loc,
    pub sha256: String,
    pub bytes: u64,
}

/// What a file on disk is, against its manifest entry.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Local {
    Missing,
    Ok,
    Corrupt,
}

pub fn local(sys: &Sys, dest: &Loc, sha256: &str) -> Result<Local> {
    Ok(match sys.fs.sha256(dest)? {
        None => Local::Missing,
        Some(d) if sha256_hex(&d).eq_ignore_ascii_case(sha256) => Local::Ok,
        Some(_) => Local::Corrupt,
    })
}

impl Fetch {
    /// The wallpaper directory does not exist on a fresh machine, and
    /// `write_stream` opens the parent rather than creating it. `prepare`
    /// has already recorded these in `Undo::Path`, so `revert` removes
    /// whatever this made.
    fn ensure_dest_dir(&self, sys: &Sys) -> Result<()> {
        if let Some(p) = self.dest.parent() {
            sys.fs.create_dir_all(&p, 0o755)?;
        }
        Ok(())
    }
}

impl Action for Fetch {
    fn describe(&self, _: &Sys) -> String {
        format!("fetch {} from {}", self.id, self.url)
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        missing_dirs(sys, &self.dest)?;
        Ok(match local(sys, &self.dest, &self.sha256)? {
            Local::Ok => Precheck::AlreadyDone,
            Local::Missing => Precheck::Ready,
            Local::Corrupt => Precheck::blocked(format!(
                "{}: the local file does not match its checksum; delete it and fetch again, or fix the manifest",
                self.id
            )),
        })
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Path { prev: Prev::Absent, made: missing_dirs(sys, &self.dest)? })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        self.ensure_dest_dir(sys)?;
        let expect = Expect { sha256: Some(&self.sha256), bytes: Some(self.bytes) };
        net::fetch(&sys.fs, &self.url, &self.dest, self.bytes, 0o644, &expect, TIMEOUT)
            .with_context(|| format!("{}: download failed ({})", self.id, self.url))?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if local(sys, &self.dest, &self.sha256)? != Local::Ok {
            bail!("{}: the fetched file does not match its checksum", self.id);
        }
        Ok(())
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        if sys.fs.lstat(&self.dest)?.is_some() {
            sys.fs.remove_file(&self.dest)?;
        }
        if let Undo::Path { made, .. } = undo {
            remove_made(sys, made)?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::Root;
    use crate::sys::fs::sha256;
    use crate::testing::Sandbox;

    fn op(content: &[u8]) -> Fetch {
        Fetch {
            id: "wallhaven-x".into(),
            url: "https://w.wallhaven.cc/full/x/wallhaven-x.png".into(),
            dest: Loc::new(Root::Data, "wallpapers/wallhaven-x.png").unwrap(),
            sha256: sha256_hex(&sha256(content)),
            bytes: content.len() as u64,
        }
    }

    #[test]
    fn states() {
        let s = Sandbox::new();
        let f = op(b"png");
        assert_eq!(f.precheck(&s.sys).unwrap(), Precheck::Ready);
        s.put(&s.home().join(".local/share/othala/wallpapers/wallhaven-x.png"), "png");
        assert_eq!(f.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        s.put(&s.home().join(".local/share/othala/wallpapers/wallhaven-x.png"), "gif");
        assert!(
            matches!(f.precheck(&s.sys).unwrap(), Precheck::Blocked { reason, .. } if reason.contains("does not match"))
        );
    }

    #[test]
    fn apply_creates_the_wallpaper_directory() {
        let s = Sandbox::new();
        let dir = s.home().join(".local/share/othala/wallpapers");
        assert!(!dir.exists());
        op(b"png").ensure_dest_dir(&s.sys).unwrap();
        assert!(dir.is_dir());
    }

    #[test]
    fn revert_removes_what_was_fetched() {
        let s = Sandbox::new();
        let f = op(b"png");
        let undo = f.prepare(&s.sys, &Stash { dir: Loc::new(Root::State, "txn/t").unwrap(), index: 0 }).unwrap();
        s.put(&s.home().join(".local/share/othala/wallpapers/wallhaven-x.png"), "png");
        f.revert(&s.sys, &undo).unwrap();
        assert!(!s.home().join(".local/share/othala/wallpapers").exists());
    }
}
