//! `othala repo pull` and `othala repo status`.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;

use crate::cli::RepoCmd;
use crate::context::Ctx;
use crate::repo::{self, Pull, short};
use crate::theme::local_toml::LocalToml;
use crate::txn::ops::git::FastForward;

pub fn run(ctx: &Ctx, cmd: RepoCmd) -> Result<ExitCode> {
    match cmd {
        RepoCmd::Pull => pull(ctx).map(|_| ExitCode::SUCCESS),
        RepoCmd::Status => status(ctx),
    }
}

/// Fetch and fast-forward the checkout. Returns whether it moved.
pub fn pull(ctx: &Ctx) -> Result<bool> {
    let _span = tracing::info_span!("repo").entered();
    let sys = &ctx.sys;
    let _lock = ctx.mutating()?;
    tracing::info!("fetching {}", sys.paths.tilde(&sys.paths.root));
    let (from, to) = match repo::plan_pull(sys, !ctx.dry_run)? {
        Pull::UpToDate => {
            tracing::info!("the checkout is up to date");
            return Ok(false);
        }
        Pull::Ahead => {
            tracing::info!("the checkout has commits its upstream does not; nothing to pull");
            return Ok(false);
        }
        Pull::FastForward { from, to } => (from, to),
    };
    if LocalToml::read(sys)?.require_signed() {
        repo::verify_commit(sys, &to)?;
        tracing::info!("{} has a good signature", short(&to));
    }
    let mut txn = ctx.txn("repo");
    txn.push(FastForward { from, to });
    txn.run()?;
    Ok(!ctx.dry_run)
}

fn status(ctx: &Ctx) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let mut out = std::io::stdout().lock();
    writeln!(out, "checkout  {}", sys.paths.tilde(&sys.paths.root))?;
    if !repo::is_checkout(sys) {
        writeln!(out, "          not a git checkout; run othala bootstrap")?;
        return Ok(ExitCode::FAILURE);
    }
    let head = repo::head(sys)?;
    let branch = repo::branch(sys).unwrap_or_else(|| "detached".to_owned());
    writeln!(out, "head      {} ({branch})", short(&head))?;
    match repo::upstream(sys) {
        Ok(up) => {
            let (behind, ahead) = repo::behind_ahead(sys)?;
            writeln!(out, "upstream  {}: {behind} behind, {ahead} ahead (as of the last fetch)", short(&up))?;
        }
        Err(_) => writeln!(out, "upstream  none")?,
    }
    let dirty = repo::dirty(sys, &[])?;
    if dirty.is_empty() {
        writeln!(out, "changes   none")?;
    } else {
        writeln!(out, "changes   {} uncommitted", dirty.len())?;
        for l in &dirty {
            writeln!(out, "          {l}")?;
        }
    }
    match crate::compat::read(sys) {
        Ok(Some(m)) => match crate::compat::check_manifest(&m) {
            None => writeln!(
                out,
                "compat    othala {} fits (needs {}, schema {})",
                crate::compat::VERSION,
                m.cli,
                m.schema
            )?,
            Some(mm) => writeln!(out, "compat    {}; {}", mm.message(), mm.hint())?,
        },
        Ok(None) => writeln!(out, "compat    no othala.toml")?,
        Err(e) => writeln!(out, "compat    {e:#}")?,
    }
    Ok(ExitCode::SUCCESS)
}
