//! The write-ahead journal.
//!
//! A transaction that changes anything keeps `state/txn/<id>/journal.json`:
//! every op, its status, and what its revert needs, saved (atomically,
//! fsynced) before each op starts and after it settles. Whatever kills
//! othala, the journal says which ops may have run, and `othala txn
//! rollback <id>` finishes the job. Saved copies of overwritten files live
//! beside it in `stash/`, removed files in `trash/`; both go when the
//! journal itself is pruned, so the latest transactions stay undoable.

use anyhow::{Context, Result, bail};
use serde::{Deserialize, Serialize};

use super::op::{Op, Undo};
use crate::error::hinted;
use crate::sys::{Kind, Loc, Root, Sys};

/// How many journals to keep.
pub const KEEP: usize = 20;
const FORMAT: u32 = 1;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum TxnStatus {
    InProgress,
    Committed,
    RolledBack,
    RevertFailed,
}

impl TxnStatus {
    pub fn label(self) -> &'static str {
        match self {
            Self::InProgress => "in-progress",
            Self::Committed => "committed",
            Self::RolledBack => "rolled-back",
            Self::RevertFailed => "revert-failed",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum OpStatus {
    Pending,
    Skipped,
    /// `prepare` ran and its undo record is saved; `apply` may have started.
    Applying,
    Applied,
    Failed,
    Reverting,
    Reverted,
    RevertFailed,
}

impl OpStatus {
    /// Whether the op may have changed something that a rollback undoes.
    pub fn touched(self) -> bool {
        matches!(self, Self::Applying | Self::Applied | Self::Failed | Self::Reverting | Self::RevertFailed)
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Entry {
    pub op: Op,
    pub what: String,
    pub status: OpStatus,
    #[serde(default)]
    pub undo: Undo,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub note: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Journal {
    pub format: u32,
    pub id: String,
    pub scope: String,
    pub command: String,
    pub started: String,
    pub status: TxnStatus,
    pub entries: Vec<Entry>,
}

/// Whether `s` has the shape of a transaction id: `YYYYMMDD-HHMMSS-xxxx`.
pub fn is_id(s: &str) -> bool {
    let b = s.as_bytes();
    b.len() == 20
        && b[..8].iter().all(u8::is_ascii_digit)
        && b[8] == b'-'
        && b[9..15].iter().all(u8::is_ascii_digit)
        && b[15] == b'-'
        && b[16..].iter().all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(c))
}

/// A new id: the local time, then four hex digits so two transactions in
/// the same second differ.
pub fn new_id() -> String {
    let now = jiff::Zoned::now();
    let salt = (u64::from(std::process::id()).wrapping_mul(0x9e37_79b9)
        ^ u64::from(now.subsec_nanosecond().unsigned_abs()))
        & 0xffff;
    format!("{}-{salt:04x}", now.strftime("%Y%m%d-%H%M%S"))
}

pub fn txn_dir() -> Loc {
    Loc::new(Root::State, "txn").unwrap_or_else(|_| Loc::root_of(Root::State))
}

fn dir_of(id: &str) -> Result<Loc> {
    if !is_id(id) {
        bail!(hinted(format!("{id:?} is not a transaction id"), "run othala txn list"));
    }
    Ok(txn_dir().join(id)?)
}

impl Journal {
    pub fn new(scope: &str, command: &str, entries: Vec<Entry>) -> Self {
        Self {
            format: FORMAT,
            id: new_id(),
            scope: scope.to_owned(),
            command: command.to_owned(),
            started: jiff::Timestamp::now().to_string(),
            status: TxnStatus::InProgress,
            entries,
        }
    }

    pub fn dir(&self) -> Result<Loc> {
        dir_of(&self.id)
    }

    fn file(id: &str) -> Result<Loc> {
        Ok(dir_of(id)?.join("journal.json")?)
    }

    pub fn save(&self, sys: &Sys) -> Result<()> {
        let dir = self.dir()?;
        sys.fs.create_dir_all(&dir, 0o700)?;
        let json = serde_json::to_vec_pretty(self)?;
        sys.fs.write_atomic(&Self::file(&self.id)?, &json, 0o600).context("saving the transaction journal")
    }

    pub fn load(sys: &Sys, id: &str) -> Result<Self> {
        let file = Self::file(id)?;
        let bytes = sys
            .fs
            .read_capped(&file, 16 << 20)?
            .ok_or_else(|| hinted(format!("no transaction {id}"), "run othala txn list"))?;
        let j: Self = serde_json::from_slice(&bytes).with_context(|| format!("reading {}", sys.show(&file)))?;
        if j.format != FORMAT {
            bail!("{} has journal format {}, this othala reads {FORMAT}", sys.show(&file), j.format);
        }
        Ok(j)
    }

    /// Every journal, oldest first. Unreadable ones are reported and skipped.
    pub fn all(sys: &Sys) -> Result<Vec<Self>> {
        let dir = txn_dir();
        if sys.fs.lstat(&dir)?.is_none_or(|m| m.kind != Kind::Dir) {
            return Ok(Vec::new());
        }
        let mut out = Vec::new();
        for name in sys.fs.list(&dir)? {
            if !is_id(&name) {
                continue;
            }
            match Self::load(sys, &name) {
                Ok(j) => out.push(j),
                Err(e) => {
                    tracing::warn!("skipping transaction {name}: {}", crate::error::render(&e));
                }
            }
        }
        Ok(out)
    }

    /// Journals a crash or a kill left unfinished.
    pub fn pending(sys: &Sys) -> Result<Vec<Self>> {
        Ok(Self::all(sys)?.into_iter().filter(|j| j.status == TxnStatus::InProgress).collect())
    }

    /// Remove all but the newest [`KEEP`] settled journals, with their saved
    /// files. Unfinished ones are never pruned.
    pub fn prune(sys: &Sys) -> Result<()> {
        let dir = txn_dir();
        if sys.fs.lstat(&dir)?.is_none() {
            return Ok(());
        }
        let ids: Vec<String> = sys.fs.list(&dir)?.into_iter().filter(|n| is_id(n)).collect();
        let excess = ids.len().saturating_sub(KEEP);
        for id in ids.into_iter().take(excess) {
            let settled = Self::load(sys, &id).map_or(true, |j| j.status != TxnStatus::InProgress);
            if settled {
                sys.fs.remove_tree(&dir_of(&id)?)?;
            }
        }
        Ok(())
    }

    pub fn counts(&self) -> (usize, usize, usize) {
        let mut c = (0, 0, 0);
        for e in &self.entries {
            match e.status {
                OpStatus::Applied => c.0 += 1,
                OpStatus::Skipped => c.1 += 1,
                _ if e.error.is_some() => c.2 += 1,
                _ => {}
            }
        }
        c
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids() {
        let id = new_id();
        assert!(is_id(&id), "{id}");
        assert!(!is_id("../../etc"));
        assert!(!is_id("20260925-104200-ABCD"));
    }
}
