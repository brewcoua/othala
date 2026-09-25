//! `othala self update`.

use std::io::Write;
use std::path::Path;
use std::process::ExitCode;

use anyhow::{Context, Result};

use crate::context::Ctx;
use crate::selfupdate::{self as su, Available, GitLab, Releases};

/// What an update did.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Outcome {
    UpToDate,
    /// Checked, and a newer release exists (dry run).
    Available,
    Updated,
}

pub fn run(ctx: &Ctx, check: bool, version: Option<&str>, json: bool) -> Result<ExitCode> {
    let rel = GitLab::from_env()?;
    let pinned = version.map(su::tag_version).transpose()?;
    if check {
        let avail = su::check(&rel, pinned.as_ref())?;
        print_check(&avail, json)?;
        return Ok(ExitCode::SUCCESS);
    }
    let exe = crate::sys::proc::current_exe()?;
    update(ctx, &rel, su::KEYS, &exe, pinned.as_ref())?;
    Ok(ExitCode::SUCCESS)
}

fn print_check(avail: &Available, json: bool) -> Result<()> {
    let mut out = std::io::stdout().lock();
    if json {
        writeln!(out, "{}", serde_json::to_string_pretty(avail)?)?;
    } else if avail.newer {
        writeln!(out, "othala {} is available (this is {}); run othala self update", avail.latest, avail.current)?;
    } else {
        writeln!(out, "othala {} is the latest", avail.current)?;
    }
    Ok(())
}

/// Install the latest release, or `pinned`, over the running binary `exe`.
pub fn update(
    ctx: &Ctx,
    rel: &dyn Releases,
    keys: &[&str],
    exe: &Path,
    pinned: Option<&semver::Version>,
) -> Result<Outcome> {
    let _span = tracing::info_span!("self").entered();
    let sys = &ctx.sys;
    su::check_owner(sys, exe)?;
    let avail = su::check(rel, pinned)?;
    if !avail.newer {
        if pinned.is_none() {
            tracing::info!("othala {} is the latest", avail.current);
            return Ok(Outcome::UpToDate);
        }
        if avail.latest == avail.current {
            tracing::info!("othala {} is already installed", avail.current);
            return Ok(Outcome::UpToDate);
        }
        tracing::warn!("installing othala {}, older than this {}", avail.latest, avail.current);
    }
    if ctx.dry_run {
        tracing::info!("would install othala {} (this is {})", avail.latest, avail.current);
        return Ok(Outcome::Available);
    }
    let _lock = ctx.mutating()?;
    tracing::info!("downloading othala {}", avail.latest);
    let op = su::stage(sys, rel, keys, &avail).with_context(|| format!("updating to othala {}", avail.latest))?;
    let mut txn = ctx.txn("self");
    txn.push(op);
    txn.run()?;
    tracing::info!("othala {} is installed", avail.latest);
    Ok(Outcome::Updated)
}
