//! Downloads: a release binary, installed only if it hashes to what was
//! verified.

use std::time::Duration;

use anyhow::{Context, Result, bail};
use serde::{Deserialize, Serialize};

use crate::sys::net::{self, Expect};
use crate::sys::{Loc, Sys};
use crate::txn::op::{Action, Precheck, Prev, Stash, Undo};
use crate::txn::ops::fs::{missing_dirs, remove_made};
use crate::txn::ops::net::{Local, local};

const TIMEOUT: Duration = Duration::from_secs(1800);
const CAP: u64 = 1 << 30;

/// Download `url` to `dest` (mode 0755), which must hash to `sha256`.
///
/// The body streams into a `.part` file beside `dest` and is renamed into
/// place only once its hash is accepted, so `dest` is either absent or the
/// verified binary. With no `sha256` (verification `none`) nothing is checked.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct ReleaseFetch {
    pub name: String,
    pub version: String,
    pub url: String,
    pub dest: Loc,
    pub sha256: Option<String>,
}

impl Action for ReleaseFetch {
    fn describe(&self, sys: &Sys) -> String {
        format!("download {} {} to {}", self.name, self.version, sys.show(&self.dest))
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        missing_dirs(sys, &self.dest)?;
        let Some(sha) = &self.sha256 else {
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
        net::fetch(&sys.fs, &self.url, &self.dest, CAP, 0o755, &expect, TIMEOUT)
            .with_context(|| format!("downloading {} {} from {}", self.name, self.version, self.url))?;
        Ok(self.sha256.as_ref().map(|s| format!("sha256 {s} verified")))
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        match &self.sha256 {
            Some(sha) if local(sys, &self.dest, sha)? != Local::Ok => {
                bail!("{} does not match its checksum", sys.show(&self.dest))
            }
            None if sys.fs.lstat(&self.dest)?.is_none() => bail!("{} is missing", sys.show(&self.dest)),
            _ => Ok(()),
        }
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Path { made, .. } = undo else { return Ok(()) };
        if sys.fs.lstat(&self.dest)?.is_some() {
            sys.fs.remove_file(&self.dest)?;
        }
        remove_made(sys, made)
    }
}
