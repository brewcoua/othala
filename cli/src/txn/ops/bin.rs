//! Replacing the othala binary with a verified new one.

use anyhow::{Result, anyhow};
use serde::{Deserialize, Serialize};

use crate::selfupdate::self_test;
use crate::sys::{Loc, Sys};
use crate::txn::op::{Action, Precheck, Stash, Undo};

/// Swap `staged` in at `target`, keeping what was there as `old`.
///
/// `target` is replaced by a rename, so it is always a whole binary: the old
/// one or the new one. `old` is a copy made first, and is how the swap is
/// undone, now or by hand later.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct SelfReplace {
    pub target: Loc,
    pub staged: Loc,
    pub old: Loc,
    /// What the new binary says it is.
    pub version: String,
}

/// The largest binary copied aside.
const CAP: u64 = 64 * 1024 * 1024;

impl Action for SelfReplace {
    fn describe(&self, sys: &Sys) -> String {
        format!("install othala {} at {}", self.version, sys.show(&self.target))
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        if sys.fs.lstat(&self.staged)?.is_none() {
            return Ok(Precheck::blocked(format!("{} is gone; download it again", sys.show(&self.staged))));
        }
        Ok(Precheck::Ready)
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        let had = sys.fs.lstat(&self.target)?.is_some();
        Ok(Undo::Value { prev: had.then(|| "present".to_owned()) })
    }

    fn apply(&self, sys: &Sys, undo: &Undo) -> Result<Option<String>> {
        if matches!(undo, Undo::Value { prev: Some(_) }) {
            let bytes = sys
                .fs
                .read_capped(&self.target, CAP)?
                .ok_or_else(|| anyhow!("{} disappeared", sys.show(&self.target)))?;
            sys.fs.write_atomic(&self.old, &bytes, 0o755)?;
        }
        sys.fs.rename(&self.staged, &self.target)?;
        Ok(Some(format!("the previous binary is {}", sys.show(&self.old))))
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        self_test(sys, &sys.fs.abs(&self.target), &self.version)
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        match undo {
            Undo::Value { prev: Some(_) } if sys.fs.lstat(&self.old)?.is_some() => {
                sys.fs.rename(&self.old, &self.target)
            }
            Undo::Value { prev: None } if sys.fs.lstat(&self.target)?.is_some() => sys.fs.remove_file(&self.target),
            _ => Ok(()),
        }
    }
}
