//! What every command gets: the system layer, the global options, and the
//! way to ask questions.

use std::sync::{Arc, Mutex, PoisonError, Weak};
use std::time::Duration;

use anyhow::Result;

use crate::cli::Global;
use crate::error::hinted;
use crate::paths::Paths;
use crate::sys::Sys;
use crate::sys::lock::Lock;
use crate::sys::proc::RealRunner;
use crate::txn::{self, Journal, Txn};
use crate::ui::{Caps, Prompter};

/// How long a second othala waits for the first.
const LOCK_WAIT: Duration = Duration::from_secs(10);

pub struct Ctx {
    pub sys: Sys,
    pub dry_run: bool,
    pub prompt: Prompter,
    pub caps: Caps,
    /// The invocation, for journals: `othala theme use ember`.
    pub command: String,
    /// The lock while some command holds it, so that `update` and
    /// `bootstrap` can run other commands without waiting on themselves.
    pub held: Mutex<Weak<Lock>>,
}

impl Ctx {
    pub fn new(paths: Paths, global: &Global, caps: Caps, command: String) -> Self {
        Self {
            sys: Sys::new(paths, Arc::new(RealRunner::new())),
            dry_run: global.dry_run,
            prompt: Prompter::new(global.no_input, global.yes),
            caps,
            command,
            held: Mutex::new(Weak::new()),
        }
    }

    /// Before a command changes anything: take the lock, and deal with any
    /// transaction a crash left unfinished. A dry run takes no lock, and a
    /// command run by another one shares its lock.
    pub fn mutating(&self) -> Result<Option<Arc<Lock>>> {
        if self.dry_run {
            return Ok(None);
        }
        let mut held = self.held.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some(lock) = held.upgrade() {
            return Ok(Some(lock));
        }
        let lock = Arc::new(Lock::acquire(&self.sys.paths.state, LOCK_WAIT)?);
        self.recover()?;
        *held = Arc::downgrade(&lock);
        Ok(Some(lock))
    }

    /// Offer to roll back unfinished transactions; refuse to go on while
    /// one is left.
    fn recover(&self) -> Result<()> {
        for j in Journal::pending(&self.sys)? {
            tracing::warn!("transaction {} ({}) did not finish: {}", j.id, j.scope, j.command);
            let q = format!("roll back the unfinished transaction {}?", j.id);
            if self.prompt.is_interactive() && self.prompt.confirm(&q, true)? {
                txn::rollback(&self.sys, &j.id)?;
            } else {
                return Err(hinted(
                    format!("transaction {} did not finish, so its changes may be half made", j.id),
                    format!("run othala txn show {id}, then othala txn rollback {id}", id = j.id),
                ));
            }
        }
        Ok(())
    }

    pub fn txn(&self, scope: &str) -> Txn<'_> {
        Txn::new(&self.sys, scope, &self.command, self.dry_run)
    }
}
