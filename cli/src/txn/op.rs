//! What an operation is.
//!
//! Every change othala makes to the machine is an [`Op`]: a value that can
//! describe itself, check whether it is needed, record how to undo itself,
//! do itself, check that it took, and undo itself. Ops are plain data
//! (serde), so a transaction's journal can rebuild them after a crash and
//! roll back what was half done.
//!
//! The contract every op keeps:
//!
//! - `precheck` changes nothing, and says `AlreadyDone`, `Ready` or
//!   `Blocked`. Running a command twice therefore changes nothing the second
//!   time.
//! - `prepare` runs before `apply` and captures everything `revert` needs,
//!   and the journal saves it before `apply` starts: a crash in the middle of
//!   `apply` can still be undone.
//! - `verify` re-checks the effect independently of `apply`'s own success.
//! - `revert` is idempotent: it looks at the machine first, and "already as
//!   it was" is success. It may run after a crash, twice, or after an
//!   `apply` that never started.

use std::path::PathBuf;

use anyhow::Result;
use serde::{Deserialize, Serialize};

use crate::sys::{Loc, Sys};

use super::ops;

/// What `precheck` found.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Precheck {
    /// Nothing to do: the machine is already as this op would leave it.
    AlreadyDone,
    /// Can be applied.
    Ready,
    /// Cannot be applied; nothing in the transaction will run.
    Blocked { reason: String, hint: Option<String> },
}

impl Precheck {
    pub fn blocked(reason: impl Into<String>) -> Self {
        Self::Blocked { reason: reason.into(), hint: None }
    }
}

/// How far back an op can be taken.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Reversibility {
    /// othala undoes it exactly.
    Full,
    /// othala cannot undo it; a snapper pre/post pair is the way back.
    Snapshot,
    /// A side effect with nothing to undo and nothing to verify: a reload.
    /// Its failure is a warning, never the transaction's.
    None,
}

/// What the machine looked like at a path before an op touched it.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "was", rename_all = "snake_case")]
pub enum Prev {
    Absent,
    /// A file, whose bytes were saved at `stash`.
    File {
        stash: Loc,
        mode: u32,
    },
    Link {
        target: PathBuf,
    },
    Dir,
}

/// What `revert` needs, saved in the journal before `apply` runs.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(tag = "undo", rename_all = "snake_case")]
pub enum Undo {
    #[default]
    Nothing,
    /// A path was written or created; `made` are the directories created
    /// for it, outermost first.
    Path { prev: Prev, made: Vec<Loc> },
    /// A path was moved into the transaction's trash.
    Trashed { trash: Loc },
    /// A setting was changed from `prev` (absent: it was unset).
    Value { prev: Option<String> },
    /// Shell rc files were recorded in the manifest at `manifest`
    /// (`GuardFiles`).
    Guard { manifest: Loc },
}

/// Where an op keeps what it saved: `state/txn/<id>/{stash,trash}/<n>`.
#[derive(Clone, Debug)]
pub struct Stash {
    pub dir: Loc,
    pub index: usize,
}

impl Stash {
    pub fn stash_loc(&self) -> Result<Loc> {
        Ok(self.dir.join(&format!("stash/{}", self.index))?)
    }

    pub fn trash_loc(&self) -> Result<Loc> {
        Ok(self.dir.join(&format!("trash/{}", self.index))?)
    }

    /// Save `bytes` for a later revert.
    pub fn save(&self, sys: &Sys, bytes: &[u8]) -> Result<Loc> {
        let loc = self.stash_loc()?;
        if let Some(p) = loc.parent() {
            sys.fs.create_dir_all(&p, 0o700)?;
        }
        sys.fs.write_atomic(&loc, bytes, 0o600)?;
        Ok(loc)
    }
}

pub trait Action {
    /// One line: what this does to what. Shown in logs, dry runs, history.
    fn describe(&self, sys: &Sys) -> String;
    fn reversibility(&self) -> Reversibility {
        Reversibility::Full
    }
    fn precheck(&self, sys: &Sys) -> Result<Precheck>;
    fn prepare(&self, sys: &Sys, stash: &Stash) -> Result<Undo>;
    /// Do it, given what `prepare` recorded. The returned note is appended
    /// to the log line (a snapshot number, a version).
    fn apply(&self, sys: &Sys, undo: &Undo) -> Result<Option<String>>;
    fn verify(&self, sys: &Sys) -> Result<()>;
    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()>;
}

macro_rules! ops_enum {
    ($($(#[$m:meta])* $v:ident($t:ty)),* $(,)?) => {
        /// Every kind of change othala can make.
        #[derive(Clone, Debug, Serialize, Deserialize)]
        #[serde(tag = "op", rename_all = "snake_case")]
        pub enum Op {
            $($(#[$m])* $v($t),)*
        }

        impl Op {
            pub fn action(&self) -> &dyn Action {
                match self {
                    $($(#[$m])* Op::$v(a) => a,)*
                }
            }
        }

        $($(#[$m])* impl From<$t> for Op {
            fn from(a: $t) -> Self {
                Op::$v(a)
            }
        })*
    };
}

ops_enum! {
    WriteFile(ops::fs::WriteFile),
    Mkdir(ops::fs::Mkdir),
    Symlink(ops::fs::Symlink),
    Remove(ops::fs::Remove),
    Move(ops::fs::Move),
    Reload(ops::reload::Reload),
    Exec(ops::exec::Exec),
    PackageInstall(ops::pkg::PackageInstall),
    SystemUpgrade(ops::pkg::SystemUpgrade),
    InstallSystemFile(ops::system::InstallSystemFile),
    EnableUnit(ops::system::EnableUnit),
    Chsh(ops::system::Chsh),
    GuardFiles(ops::guard::GuardFiles),
    Fetch(ops::net::Fetch),
    ReleaseFetch(ops::release::ReleaseFetch),
    ReleasePrune(ops::release::ReleasePrune),
    FastForward(ops::git::FastForward),
    Clone(ops::git::Clone),
    NpmInstall(ops::recipe::NpmInstall),
    CloneInto(ops::recipe::CloneInto),
    NpmUpdate(ops::recipe::NpmUpdate),
    PullIn(ops::recipe::PullIn),
    AddRepo(ops::recipe::AddRepo),
    SelfReplace(ops::bin::SelfReplace),
    #[cfg(test)]
    Fault(ops::fault::Fault),
    #[cfg(test)]
    Append(ops::guard::tests::Append),
}
