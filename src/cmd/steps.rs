//! What `bootstrap` and `update` share: numbered steps, and a plain copy of
//! everything they print, kept under `$XDG_STATE_HOME/othala/logs`.

use std::path::PathBuf;

use anyhow::Result;

use crate::context::Ctx;
use crate::error::WithHint;
use crate::sys::{Loc, Root};
use crate::ui::log;

/// How many logs of each command are kept.
const KEEP: usize = 10;

/// Start copying the log of `cmd` (`update`, `bootstrap`) to a new file, and
/// drop the oldest beyond [`KEEP`]. Returns the file, or `None` on a dry run.
pub fn open_log(ctx: &Ctx, cmd: &str) -> Result<Option<PathBuf>> {
    if ctx.dry_run {
        return Ok(None);
    }
    let fs = &ctx.sys.fs;
    let dir = Loc::new(Root::State, "logs")?;
    let prefix = format!("{cmd}-");
    let mut old: Vec<String> = fs
        .list(&dir)?
        .into_iter()
        .filter(|n| n.starts_with(&prefix) && std::path::Path::new(n).extension().is_some_and(|e| e == "log"))
        .collect();
    old.sort();
    let excess = (old.len() + 1).saturating_sub(KEEP);
    for name in old.iter().take(excess) {
        fs.remove_file(&dir.join(name)?)?;
    }
    let loc = dir.join(&format!("{prefix}{}.log", super::link::stamp()))?;
    log::tee_to(fs.create_log(&loc)?);
    Ok(Some(fs.abs(&loc)))
}

/// Numbered steps: `[2/7] repo`.
pub struct Steps {
    n: usize,
    total: usize,
    log: Option<PathBuf>,
}

impl Steps {
    pub fn new(total: usize, log: Option<PathBuf>) -> Self {
        Self { n: 0, total, log }
    }

    /// Say how many steps are left after those announced so far, once that
    /// is known.
    pub fn set_remaining(&mut self, left: usize) {
        self.total = self.n + left;
    }

    /// Announce the next step.
    pub fn next(&mut self, name: &str) {
        self.n += 1;
        tracing::info!(step = format!("{}/{}", self.n, self.total), "{name}");
    }

    /// Run a step that must succeed; on failure say where the log is, and
    /// how to go on.
    pub fn must<T>(&self, resume: &str, r: Result<T>) -> Result<T> {
        if r.is_err()
            && let Some(p) = &self.log
        {
            tracing::info!("{}", log::tee_path_hint(p));
        }
        r.hint(resume)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Sandbox;

    #[test]
    fn old_logs_are_dropped() {
        let s = Sandbox::new();
        let logs = s.sys.paths.state.join("logs");
        for i in 0..12 {
            s.put(&logs.join(format!("update-2026010{i:02}.log")), "x");
        }
        s.put(&logs.join("bootstrap-1.log"), "x");
        let p = open_log(&s.ctx("othala update"), "update").unwrap().unwrap();
        log::tee_to(Box::new(std::io::sink()));
        assert!(p.exists());
        let mut left: Vec<_> = s.sys.fs.list(&Loc::new(Root::State, "logs").unwrap()).unwrap();
        left.sort();
        assert_eq!(left.iter().filter(|n| n.starts_with("update-")).count(), KEEP);
        assert!(left.contains(&"bootstrap-1.log".to_owned()));
        assert!(!left.contains(&"update-20260100.log".to_owned()));
    }
}
