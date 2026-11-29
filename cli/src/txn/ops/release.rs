//! Downloads: a release binary or archive, installed only if it hashes to
//! what was verified.

use std::time::Duration;

use anyhow::{Context, Result, bail};
use serde::{Deserialize, Serialize};

use crate::sys::archive::{self, Format};
use crate::sys::net::{self, Expect};
use crate::sys::{Kind, Loc, Root, Sys};
use crate::txn::op::{Action, Precheck, Prev, Stash, Undo};
use crate::txn::ops::fs::{missing_dirs, remove_made};
use crate::txn::ops::net::{Local, local};

const TIMEOUT: Duration = Duration::from_secs(1800);
const CAP: u64 = 1 << 30;

/// Download `url` to `dest`, which must hash to `sha256`.
///
/// A plain file (mode 0755) streams into a `.part` file beside `dest` and is
/// renamed into place only once its hash is accepted, so `dest` is either
/// absent or the verified binary. An archive (`format`) is downloaded and
/// hashed the same way into the cache, then unpacked into a staging directory
/// beside `dest` that is renamed into place when complete, so `dest` is
/// either absent or whole. With no `sha256` (nothing to check against)
/// nothing is checked. A `gunzip` download is hashed into the cache the same
/// way and then decompressed to `dest` (mode 0755). `needs` are paths inside `dest` that must exist
/// afterwards, the targets of the links that follow.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct ReleaseFetch {
    pub name: String,
    pub version: String,
    pub url: String,
    pub dest: Loc,
    pub sha256: Option<String>,
    pub format: Option<Format>,
    /// The download is a bare `.gz` of the binary; `sha256` covers the `.gz`.
    #[serde(default)]
    pub gunzip: bool,
    pub needs: Vec<String>,
}

impl ReleaseFetch {
    fn missing_need(&self, sys: &Sys, base: &Loc) -> Result<Option<&str>> {
        for n in &self.needs {
            if sys.fs.lstat(&base.join(n)?)?.is_none() {
                return Ok(Some(n));
            }
        }
        Ok(None)
    }

    fn gunzip(&self, sys: &Sys, expect: &Expect<'_>) -> Result<()> {
        let tmp = Loc::new(Root::Cache, &format!("release/download-{}", std::process::id()))?;
        let run = || -> Result<()> {
            if let Some(p) = tmp.parent() {
                sys.fs.create_dir_all(&p, 0o700)?;
            }
            net::fetch(&sys.fs, &self.url, &tmp, CAP, 0o600, expect, TIMEOUT)?;
            archive::gunzip(&sys.fs, &tmp, &self.dest, 0o755)
        };
        let done = run();
        let _ = sys.fs.remove_file(&tmp);
        done
    }

    fn unpack(&self, sys: &Sys, format: Format, expect: &Expect<'_>) -> Result<()> {
        let tmp = Loc::new(Root::Cache, &format!("release/download-{}", std::process::id()))?;
        let staging = self.dest.with_file_name(&format!(".{}.part-{}", self.name, std::process::id()))?;
        let run = || -> Result<()> {
            if let Some(p) = tmp.parent() {
                sys.fs.create_dir_all(&p, 0o700)?;
            }
            net::fetch(&sys.fs, &self.url, &tmp, CAP, 0o600, expect, TIMEOUT)?;
            archive::unpack(&sys.fs, &tmp, format, &staging)?;
            if let Some(n) = self.missing_need(sys, &staging)? {
                bail!("the archive has no {n}, which a link points at");
            }
            sys.fs.rename(&staging, &self.dest)
        };
        let done = run();
        let _ = sys.fs.remove_file(&tmp);
        if done.is_err() {
            let _ = sys.fs.remove_unpacked(&staging);
        }
        done
    }
}

impl Action for ReleaseFetch {
    fn describe(&self, sys: &Sys) -> String {
        format!("download {} {} to {}", self.name, self.version, sys.show(&self.dest))
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        missing_dirs(sys, &self.dest)?;
        if self.format.is_some() {
            return Ok(match sys.fs.lstat(&self.dest)? {
                None => Precheck::Ready,
                Some(m) if m.kind == Kind::Dir && self.missing_need(sys, &self.dest)?.is_none() => {
                    Precheck::AlreadyDone
                }
                Some(_) => Precheck::blocked(format!(
                    "{} exists but is not an unpacked {} {}; remove it and run again",
                    sys.show(&self.dest),
                    self.name,
                    self.version
                )),
            });
        }
        // The checksum covers the `.gz`, not the file placed from it.
        let Some(sha) = self.sha256.as_ref().filter(|_| !self.gunzip) else {
            return Ok(if sys.fs.lstat(&self.dest)?.is_some() { Precheck::AlreadyDone } else { Precheck::Ready });
        };
        Ok(match local(sys, &self.dest, sha)? {
            Local::Ok => Precheck::AlreadyDone,
            Local::Missing => Precheck::Ready,
            Local::Corrupt => Precheck::blocked(format!(
                "{} does not match the verified checksum of {} {}; remove it and run again",
                sys.show(&self.dest),
                self.name,
                self.version
            )),
        })
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        // A binary already in place is not ours to remove on rollback.
        if sys.fs.lstat(&self.dest)?.is_some() {
            return Ok(Undo::Value { prev: Some("present".to_owned()) });
        }
        Ok(Undo::Path { prev: Prev::Absent, made: missing_dirs(sys, &self.dest)? })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        if let Some(p) = self.dest.parent() {
            sys.fs.create_dir_all(&p, 0o755)?;
        }
        let expect = Expect { sha256: self.sha256.as_deref(), bytes: None };
        match self.format {
            Some(format) => self.unpack(sys, format, &expect),
            None if self.gunzip => self.gunzip(sys, &expect),
            None => net::fetch(&sys.fs, &self.url, &self.dest, CAP, 0o755, &expect, TIMEOUT).map(|_| ()),
        }
        .with_context(|| format!("downloading {} {} from {}", self.name, self.version, self.url))?;
        Ok(self.sha256.as_ref().map(|s| format!("sha256 {s} verified")))
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if let Some(n) = self.missing_need(sys, &self.dest)? {
            bail!("{} has no {n}", sys.show(&self.dest));
        }
        if self.format.is_some() {
            return match sys.fs.lstat(&self.dest)? {
                Some(m) if m.kind == Kind::Dir => Ok(()),
                _ => bail!("{} is missing", sys.show(&self.dest)),
            };
        }
        match self.sha256.as_ref().filter(|_| !self.gunzip) {
            Some(sha) if local(sys, &self.dest, sha)? != Local::Ok => {
                bail!("{} does not match its checksum", sys.show(&self.dest))
            }
            None if sys.fs.lstat(&self.dest)?.is_none() => bail!("{} is missing", sys.show(&self.dest)),
            _ => Ok(()),
        }
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Path { made, .. } = undo else { return Ok(()) };
        match sys.fs.lstat(&self.dest)? {
            Some(m) if m.kind == Kind::Dir => sys.fs.remove_unpacked(&self.dest)?,
            Some(_) => sys.fs.remove_file(&self.dest)?,
            None => {}
        }
        remove_made(sys, made)
    }
}

/// Remove the version directory (or file) that the links pointed at before
/// they moved to a newer one. It is moved into the transaction's trash, not
/// deleted, so a revert can move it back.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct ReleasePrune {
    pub old: Loc,
}

impl Action for ReleasePrune {
    fn describe(&self, sys: &Sys) -> String {
        format!("remove the previous version {}", sys.show(&self.old))
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        Ok(if sys.fs.lstat(&self.old)?.is_none() { Precheck::AlreadyDone } else { Precheck::Ready })
    }

    fn prepare(&self, _: &Sys, stash: &Stash) -> Result<Undo> {
        Ok(Undo::Trashed { trash: stash.trash_loc()? })
    }

    fn apply(&self, sys: &Sys, undo: &Undo) -> Result<Option<String>> {
        let Undo::Trashed { trash } = undo else { bail!("release prune: unexpected undo record") };
        if let Some(p) = trash.parent() {
            sys.fs.create_dir_all(&p, 0o700)?;
        }
        sys.fs.rename(&self.old, trash)?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if sys.fs.lstat(&self.old)?.is_some() {
            bail!("{} is still there", sys.show(&self.old));
        }
        Ok(())
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Trashed { trash } = undo else { bail!("release prune: unexpected undo record") };
        if sys.fs.lstat(trash)?.is_some() && sys.fs.lstat(&self.old)?.is_none() {
            sys.fs.rename(trash, &self.old)?;
        }
        Ok(())
    }
}
