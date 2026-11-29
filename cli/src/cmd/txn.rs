//! `othala txn` and `othala history`.

use std::fmt::Write as _;
use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;

use crate::cli::TxnCmd;
use crate::context::Ctx;
use crate::txn::journal::{Journal, OpStatus};
use crate::txn::{self, TxnStatus};
use crate::ui::style::{Mark, dim, paint};

pub fn run(ctx: &Ctx, c: TxnCmd) -> Result<ExitCode> {
    match c {
        TxnCmd::List { json } => list(ctx, json),
        TxnCmd::Show { id, json } => show(ctx, &id, json),
        TxnCmd::Rollback { id } => rollback(ctx, &id),
    }
}

fn status_mark(s: TxnStatus) -> Mark {
    match s {
        TxnStatus::Committed => Mark::Ok,
        TxnStatus::RolledBack => Mark::Reverted,
        TxnStatus::InProgress => Mark::Warn,
        TxnStatus::RevertFailed => Mark::RevertFailed,
    }
}

pub fn list(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let all = Journal::all(&ctx.sys)?;
    let mut out = std::io::stdout().lock();
    if json {
        let rows: Vec<_> = all
            .iter()
            .map(|j| {
                let (ok, skipped, failed) = j.counts();
                serde_json::json!({
                    "id": j.id, "scope": j.scope, "command": j.command, "started": j.started,
                    "status": j.status.label(), "ok": ok, "skipped": skipped, "failed": failed,
                })
            })
            .collect();
        writeln!(out, "{}", serde_json::to_string_pretty(&rows)?)?;
        return Ok(ExitCode::SUCCESS);
    }
    if all.is_empty() {
        tracing::info!("no transactions yet");
        return Ok(ExitCode::SUCCESS);
    }
    // Stdout may be a pipe while stderr is the terminal; colour follows stdout.
    let caps = crate::ui::Caps::detect_stdout(ctx.caps);
    for j in &all {
        let m = status_mark(j.status);
        let changes = j.entries.iter().filter(|e| e.status != OpStatus::Skipped).count();
        writeln!(
            out,
            "{} {}  {:<13} {:<8} {}  {}",
            paint(caps, m.style(), m.glyph(caps.utf8)),
            j.id,
            j.status.label(),
            j.scope,
            dim(caps, &format!("{changes} change(s)")),
            j.command
        )?;
    }
    Ok(ExitCode::SUCCESS)
}

fn op_mark(s: OpStatus) -> Mark {
    match s {
        OpStatus::Pending => Mark::Plan,
        OpStatus::Skipped => Mark::Skip,
        OpStatus::Applying | OpStatus::Reverting => Mark::Warn,
        OpStatus::Applied => Mark::Ok,
        OpStatus::Failed => Mark::Failed,
        OpStatus::Reverted => Mark::Reverted,
        OpStatus::RevertFailed => Mark::RevertFailed,
    }
}

fn show(ctx: &Ctx, id: &str, json: bool) -> Result<ExitCode> {
    let j = Journal::load(&ctx.sys, id)?;
    let mut out = std::io::stdout().lock();
    if json {
        writeln!(out, "{}", serde_json::to_string_pretty(&j)?)?;
        return Ok(ExitCode::SUCCESS);
    }
    let caps = crate::ui::Caps::detect_stdout(ctx.caps);
    writeln!(out, "{}  {}  {}", j.id, j.status.label(), j.command)?;
    writeln!(out, "{}", dim(caps, &format!("started {}", j.started)))?;
    for e in &j.entries {
        let m = op_mark(e.status);
        let mut line = format!("{} {}", paint(caps, m.style(), m.glyph(caps.utf8)), e.what);
        if let Some(n) = &e.note {
            let _ = write!(line, " ({n})");
        }
        if let Some(err) = &e.error {
            line.push_str(&dim(caps, &format!(" — {err}")));
        }
        writeln!(out, "{line}")?;
    }
    Ok(ExitCode::SUCCESS)
}

fn rollback(ctx: &Ctx, id: &str) -> Result<ExitCode> {
    let _lock = crate::sys::lock::Lock::acquire(&ctx.sys.paths.state, std::time::Duration::from_secs(10))?;
    let j = Journal::load(&ctx.sys, id)?;
    if j.status == TxnStatus::Committed && !ctx.prompt.confirm_destructive(&format!("undo {} ({})", j.id, j.command))? {
        return Ok(ExitCode::FAILURE);
    }
    if ctx.dry_run {
        for e in j.entries.iter().rev().filter(|e| e.status.touched()) {
            crate::status!(Mark::Plan, "revert {}", e.what);
        }
        return Ok(ExitCode::SUCCESS);
    }
    txn::rollback(&ctx.sys, id)?;
    Ok(ExitCode::SUCCESS)
}

/// Roll back every unfinished transaction, oldest first. Takes the lock
/// itself rather than `Ctx::mutating`, which refuses while one is left.
pub fn heal(ctx: &Ctx) -> Result<ExitCode> {
    let _lock = crate::sys::lock::Lock::acquire(&ctx.sys.paths.state, std::time::Duration::from_secs(10))?;
    let pending = Journal::pending(&ctx.sys)?;
    if pending.is_empty() {
        tracing::info!("no unfinished transactions");
        return Ok(ExitCode::SUCCESS);
    }
    let mut failed = 0;
    for j in &pending {
        if ctx.dry_run {
            crate::status!(Mark::Plan, "roll back {} ({})", j.id, j.command);
        } else if let Err(e) = txn::rollback(&ctx.sys, &j.id) {
            crate::status!(Mark::Failed, "{}: {}", j.id, crate::error::render(&e));
            failed += 1;
        }
    }
    Ok(if failed == 0 { ExitCode::SUCCESS } else { ExitCode::FAILURE })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::{Loc, Root};
    use crate::testing::Sandbox;
    use crate::txn::journal::Journal;
    use crate::txn::ops::fs::WriteFile;
    use crate::txn::{Txn, TxnStatus};

    /// A committed transaction made to look killed.
    fn killed(s: &Sandbox, name: &str) -> String {
        let loc = Loc::new(Root::Home, name).unwrap();
        let mut t = Txn::new(&s.sys, "test", name, false);
        t.push(WriteFile::new(loc, "x", 0o644));
        let id = t.run().unwrap().id.unwrap();
        let mut j = Journal::load(&s.sys, &id).unwrap();
        j.status = TxnStatus::InProgress;
        j.save(&s.sys).unwrap();
        id
    }

    #[test]
    fn heal_with_nothing_unfinished_succeeds() {
        let s = Sandbox::new();
        assert_eq!(heal(&s.ctx("othala heal")).unwrap(), ExitCode::SUCCESS);
    }

    #[test]
    fn heal_rolls_back_every_unfinished_transaction_oldest_first() {
        let s = Sandbox::new();
        let a = killed(&s, "a");
        std::thread::sleep(std::time::Duration::from_millis(1100));
        let b = killed(&s, "b");
        assert_eq!(Journal::pending(&s.sys).unwrap().len(), 2);
        assert_eq!(heal(&s.ctx("othala heal")).unwrap(), ExitCode::SUCCESS);
        assert!(Journal::pending(&s.sys).unwrap().is_empty());
        for id in [a, b] {
            assert_eq!(Journal::load(&s.sys, &id).unwrap().status, TxnStatus::RolledBack);
        }
        assert!(!s.home().join("a").exists() && !s.home().join("b").exists());
    }
}
