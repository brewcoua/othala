//! Transactional changes to the machine.
//!
//! Domain code plans [`Op`]s, a [`Txn`] runs them: precheck, apply, verify,
//! and revert on failure, with a write-ahead [`journal`] so a crash can be
//! rolled back. See `transaction.rs` for the lifecycle and `op.rs` for the
//! contract each op keeps.

pub mod journal;
pub mod op;
pub mod ops;
pub mod transaction;

use std::sync::atomic::{AtomicUsize, Ordering};

use anyhow::{Result, bail};

pub use journal::{Journal, TxnStatus};
pub use op::{Action, Op, Precheck, Reversibility};
pub use transaction::{Summary, Txn};

use crate::error::hinted;
use crate::sys::Sys;

static INTERRUPTS: AtomicUsize = AtomicUsize::new(0);
/// Transactions applying right now. Outside one, Ctrl-C just exits.
static ACTIVE: AtomicUsize = AtomicUsize::new(0);

/// Count Ctrl-C presses while a transaction applies: the first stops it
/// after the current op and reverts, the second abandons the revert, the
/// third exits. Outside a transaction there is nothing to put back, so
/// Ctrl-C exits at once, as usual.
pub fn install_interrupt_handler() -> Result<()> {
    ctrlc::set_handler(|| {
        let n = INTERRUPTS.fetch_add(1, Ordering::SeqCst) + 1;
        if ACTIVE.load(Ordering::SeqCst) == 0 || n >= 3 {
            crate::sys::proc::exit_now(130);
        }
        if n == 1 {
            tracing::warn!("interrupted: stopping after this step and putting things back (Ctrl-C again to stop that)");
        }
    })?;
    Ok(())
}

/// Marks a transaction as applying for as long as it lives.
pub(crate) struct Active;

impl Active {
    pub(crate) fn enter() -> Self {
        ACTIVE.fetch_add(1, Ordering::SeqCst);
        Self
    }
}

impl Drop for Active {
    fn drop(&mut self) {
        ACTIVE.fetch_sub(1, Ordering::SeqCst);
    }
}

pub fn interrupts() -> usize {
    INTERRUPTS.load(Ordering::SeqCst)
}

pub fn interrupted() -> bool {
    interrupts() > 0
}

/// Roll back a transaction: an unfinished one, or the latest committed one.
pub fn rollback(sys: &Sys, id: &str) -> Result<()> {
    let span = tracing::info_span!("txn");
    let _g = span.enter();
    let mut j = Journal::load(sys, id)?;
    match j.status {
        TxnStatus::InProgress | TxnStatus::RevertFailed => {}
        TxnStatus::RolledBack => {
            tracing::info!("transaction {id} is already rolled back");
            return Ok(());
        }
        TxnStatus::Committed => {
            let latest =
                Journal::all(sys)?.into_iter().filter(|o| o.status != TxnStatus::RolledBack).map(|o| o.id).max();
            if latest.as_deref() != Some(id) {
                bail!(hinted(
                    format!("transaction {id} is not the latest; later changes build on it"),
                    "roll back the newer ones first (othala txn list)",
                ));
            }
        }
    }
    tracing::info!("rolling back {id} ({}: {})", j.scope, j.command);
    let _active = Active::enter();
    transaction::revert_all(sys, &mut j)?;
    tracing::info!("rolled back {id}");
    Ok(())
}

#[cfg(test)]
mod tests;
