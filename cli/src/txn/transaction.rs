//! Running ops as one transaction.
//!
//! 1. `precheck` every op before anything changes. `AlreadyDone` ops are
//!    skipped; one `Blocked` op stops the transaction with nothing changed.
//! 2. Under `--dry-run`, print the plan and stop.
//! 3. For each op: `prepare` and journal the undo record, `apply`, `verify`,
//!    journal the result.
//! 4. On a failure or Ctrl-C, revert what was applied, newest first, and
//!    journal each revert. A second Ctrl-C abandons the revert and leaves
//!    the journal for `othala txn rollback`.
//!
//! Ops with [`Reversibility::None`] (reloads) are best effort: their failure
//! is a warning and the transaction goes on.

use anyhow::{Result, anyhow};

use super::journal::{Entry, Journal, OpStatus, TxnStatus};
use super::op::{Op, Precheck, Reversibility, Stash, Undo};
use super::{interrupted, interrupts};
use crate::error::{UserError, hinted, render};
use crate::status;
use crate::sys::Sys;
use crate::ui::Mark;

/// What a transaction did.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Summary {
    pub ok: usize,
    pub skipped: usize,
    pub failed: usize,
    /// The journal, when anything was applied.
    pub id: Option<String>,
}

impl Summary {
    pub fn changed(&self) -> bool {
        self.ok > 0
    }
}

pub struct Txn<'a> {
    sys: &'a Sys,
    scope: String,
    command: String,
    dry_run: bool,
    ops: Vec<Op>,
}

impl<'a> Txn<'a> {
    pub fn new(sys: &'a Sys, scope: &str, command: &str, dry_run: bool) -> Self {
        Self { sys, scope: scope.to_owned(), command: command.to_owned(), dry_run, ops: Vec::new() }
    }

    pub fn push(&mut self, op: impl Into<Op>) -> &mut Self {
        self.ops.push(op.into());
        self
    }

    pub fn extend(&mut self, ops: impl IntoIterator<Item = Op>) -> &mut Self {
        self.ops.extend(ops);
        self
    }

    pub fn is_empty(&self) -> bool {
        self.ops.is_empty()
    }

    /// Run it. An error means nothing is left half done: either every
    /// applied op was reverted, or the error says which journal to roll back.
    pub fn run(self) -> Result<Summary> {
        let span = tracing::info_span!("txn", scope = %self.scope);
        let _g = span.enter();
        let Txn { sys, scope, command, dry_run, ops } = self;

        // 1. Precheck everything.
        let entries = precheck_all(sys, &scope, ops)?;
        for e in entries.iter().filter(|e| e.status == OpStatus::Skipped) {
            status!(Mark::Skip, "{}", e.what);
        }
        let todo = entries.iter().filter(|e| e.status == OpStatus::Pending).count();
        let skipped = entries.len() - todo;
        if todo == 0 {
            tracing::debug!("{scope}: nothing to do");
            return Ok(Summary { skipped, ..Summary::default() });
        }

        // 2. Dry run.
        if dry_run {
            for e in entries.iter().filter(|e| e.status == OpStatus::Pending) {
                status!(Mark::Plan, "{}", e.what);
            }
            tracing::info!("{scope}: {todo} to change, {skipped} already done (dry run)");
            return Ok(Summary { skipped, ..Summary::default() });
        }

        // 3. Apply.
        let _active = super::Active::enter();
        let mut j = Journal::new(&scope, &command, entries);
        j.save(sys)?;
        let failure = apply_all(sys, &mut j)?;

        let Some(err) = failure else {
            j.status = TxnStatus::Committed;
            j.save(sys)?;
            let (ok, skipped, failed) = j.counts();
            tracing::info!("{scope}: {ok} ok, {skipped} skipped, {failed} failed (txn {})", j.id);
            if let Err(e) = Journal::prune(sys) {
                tracing::warn!("could not prune old transactions: {}", render(&e));
            }
            return Ok(Summary { ok, skipped, failed, id: Some(j.id) });
        };

        // 4. Revert.
        let (ok, skipped, failed) = j.counts();
        let reverted = revert_all(sys, &mut j);
        tracing::info!("{scope}: {ok} ok, {skipped} skipped, {failed} failed (txn {})", j.id);
        match reverted {
            Ok(()) => Err(err.context(format!("{scope} failed, changes reverted"))),
            Err(rev) => Err(hinted(
                format!("{scope} failed ({}) and could not be fully reverted: {}", render(&err), render(&rev)),
                format!("run othala txn show {id} and othala txn rollback {id}", id = j.id),
            )),
        }
    }
}

/// Precheck every op; one blocked op refuses the lot, with nothing changed.
fn precheck_all(sys: &Sys, scope: &str, ops: Vec<Op>) -> Result<Vec<Entry>> {
    let mut entries = Vec::with_capacity(ops.len());
    let mut blocked = Vec::new();
    for op in ops {
        let what = op.action().describe(sys);
        let status = match op.action().precheck(sys) {
            Ok(Precheck::AlreadyDone) => OpStatus::Skipped,
            Ok(Precheck::Ready) => OpStatus::Pending,
            Ok(Precheck::Blocked { reason, hint }) => {
                status!(Mark::Blocked, "{what}: {reason}");
                blocked.push((reason, hint));
                OpStatus::Pending
            }
            Err(e) => {
                let reason = render(&e);
                status!(Mark::Blocked, "{what}: {reason}");
                blocked.push((reason, crate::error::find_hint(&e)));
                OpStatus::Pending
            }
        };
        entries.push(Entry { op, what, status, undo: Undo::Nothing, note: None, error: None });
    }
    if !blocked.is_empty() {
        let n = blocked.len();
        let (first, hint) = blocked.swap_remove(0);
        let msg = if n == 1 { format!("{scope}: {first}") } else { format!("{scope}: {first} (and {} more)", n - 1) };
        return Err(UserError { msg: format!("{msg}; nothing was changed"), hint }.into());
    }
    Ok(entries)
}

/// Apply the pending ops in order; the first failure (or Ctrl-C) stops it.
fn apply_all(sys: &Sys, j: &mut Journal) -> Result<Option<anyhow::Error>> {
    let dir = j.dir()?;
    for i in 0..j.entries.len() {
        if j.entries[i].status != OpStatus::Pending {
            continue;
        }
        if interrupted() {
            return Ok(Some(anyhow!("interrupted")));
        }
        if let Err(e) = apply_one(sys, j, i, &Stash { dir: dir.clone(), index: i }) {
            return Ok(Some(e));
        }
    }
    Ok(None)
}

/// Prepare, apply and verify op `i`, journalling each stage.
fn apply_one(sys: &Sys, j: &mut Journal, i: usize, stash: &Stash) -> Result<()> {
    let action = j.entries[i].op.action();
    let what = j.entries[i].what.clone();
    let best_effort = action.reversibility() == Reversibility::None;

    let undo = match action.prepare(sys, stash) {
        Ok(u) => u,
        Err(e) => {
            // Nothing was applied, so there is nothing to revert.
            j.entries[i].error = Some(render(&e));
            j.entries[i].status = OpStatus::Reverted;
            status!(Mark::Failed, "{what}: {}", render(&e));
            return Err(e.context(what));
        }
    };
    j.entries[i].undo = undo;
    j.entries[i].status = OpStatus::Applying;
    j.save(sys)?;

    let action = j.entries[i].op.action();
    let result = action.apply(sys, &j.entries[i].undo).and_then(|note| action.verify(sys).map(|()| note));
    match result {
        Ok(note) => {
            let mark = match action.reversibility() {
                Reversibility::Full => Mark::Ok,
                Reversibility::Snapshot => Mark::Irreversible,
                Reversibility::None => Mark::Unverified,
            };
            if let Some(n) = &note {
                status!(mark, "{what} ({n})");
            } else {
                status!(mark, "{what}");
            }
            j.entries[i].note = note;
            j.entries[i].status = OpStatus::Applied;
            j.save(sys)?;
            Ok(())
        }
        Err(e) if best_effort => {
            status!(Mark::Unverified, "{what}: {}", render(&e));
            j.entries[i].error = Some(render(&e));
            j.entries[i].status = OpStatus::Applied;
            j.save(sys)?;
            Ok(())
        }
        Err(e) => {
            status!(Mark::Failed, "{what}: {}", render(&e));
            j.entries[i].error = Some(render(&e));
            j.entries[i].status = OpStatus::Failed;
            j.save(sys)?;
            Err(e.context(what))
        }
    }
}

/// Revert every op that may have changed something, newest first. Stops
/// early, leaving the journal in progress, on a second Ctrl-C.
pub fn revert_all(sys: &Sys, j: &mut Journal) -> Result<()> {
    let mut first_err: Option<anyhow::Error> = None;
    for i in (0..j.entries.len()).rev() {
        if !j.entries[i].status.touched() {
            continue;
        }
        if interrupts() >= 2 {
            let _ = j.save(sys);
            return Err(hinted(
                "revert abandoned (second Ctrl-C)",
                format!("run othala txn rollback {} to finish putting things back", j.id),
            ));
        }
        let what = j.entries[i].what.clone();
        let op = j.entries[i].op.clone();
        let action = op.action();
        if action.reversibility() == Reversibility::None {
            j.entries[i].status = OpStatus::Reverted;
            continue;
        }
        j.entries[i].status = OpStatus::Reverting;
        j.save(sys)?;
        match action.revert(sys, &j.entries[i].undo) {
            Ok(()) => {
                if action.reversibility() == Reversibility::Snapshot {
                    status!(Mark::Warn, "{what}: not undone by othala; use the snapper pre/post pair");
                } else {
                    status!(Mark::Reverted, "reverted: {what}");
                }
                j.entries[i].status = OpStatus::Reverted;
            }
            Err(e) => {
                status!(Mark::RevertFailed, "{what}: revert failed: {}", render(&e));
                j.entries[i].status = OpStatus::RevertFailed;
                j.entries[i].error = Some(render(&e));
                first_err.get_or_insert(e);
            }
        }
        j.save(sys)?;
    }
    j.status = if first_err.is_some() { TxnStatus::RevertFailed } else { TxnStatus::RolledBack };
    j.save(sys)?;
    first_err.map_or(Ok(()), Err)
}
