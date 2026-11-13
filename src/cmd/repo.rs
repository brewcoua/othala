//! `othala repo pull` and `othala repo status`.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;

use crate::cli::RepoCmd;
use crate::compat;
use crate::context::Ctx;
use crate::link::{Change, normalize, resolve};
use crate::repo::{self, Checkout, Pull, short};
use crate::sys::{Loc, Root, Sys};
use crate::theme::local_toml::LocalToml;
use crate::txn::op::Op;
use crate::txn::ops::git::FastForward;

pub fn run(ctx: &Ctx, cmd: RepoCmd) -> Result<ExitCode> {
    match cmd {
        RepoCmd::Pull => pull(ctx).map(|_| ExitCode::SUCCESS),
        RepoCmd::Status => status(ctx),
    }
}

/// Fetch and fast-forward the checkouts. Returns whether one moved.
pub fn pull(ctx: &Ctx) -> Result<bool> {
    let _span = tracing::info_span!("repo").entered();
    let _lock = ctx.mutating()?;
    let mut moved = false;
    for c in Checkout::all(&ctx.sys.paths) {
        moved |= pull_one(ctx, c)?;
    }
    Ok(moved)
}

fn pull_one(ctx: &Ctx, c: Checkout) -> Result<bool> {
    let sys = &ctx.sys;
    let label = c.label();
    tracing::info!("fetching {}", sys.paths.tilde(c.path(&sys.paths)));
    let (from, to) = match repo::plan_pull(sys, c, !ctx.dry_run)? {
        Pull::UpToDate => {
            tracing::info!("the {label} checkout is up to date");
            return Ok(false);
        }
        Pull::Ahead => {
            tracing::info!("the {label} checkout has commits its upstream does not; nothing to pull");
            return Ok(false);
        }
        Pull::FastForward { from, to } => (from, to),
    };
    if LocalToml::read(sys)?.require_signed() {
        repo::verify_commit(sys, c, &to)?;
        tracing::info!("{} has a good signature", short(&to));
    }
    let deleted = deleted_links(sys, c, &from, &to)?;
    let mut txn = ctx.txn("repo");
    txn.push(FastForward { checkout: c, from, to });
    txn.extend(deleted);
    txn.run()?;
    Ok(!ctx.dry_run)
}

/// Removals of the links to files of a module's `home/` that the pull
/// deletes. `link` plans only the files that are there, so a removed module
/// would leave its links dangling.
fn deleted_links(sys: &Sys, c: Checkout, from: &str, to: &str) -> Result<Vec<Op>> {
    if c != Checkout::Config {
        return Ok(Vec::new());
    }
    let diff = repo::git(sys, c).args([
        "diff",
        "-z",
        "--name-only",
        "--no-renames",
        "--diff-filter=D",
        from,
        to,
        "--",
        "modules",
    ]);
    let out = sys.run.stdout(&diff)?;
    let mut ops = Vec::new();
    for path in out.split('\0') {
        let parts: Vec<&str> = path.splitn(5, '/').collect();
        let ["modules", _, _, "home", rel] = parts[..] else { continue };
        let link = Loc::new(Root::Home, rel)?;
        let Some(was) = sys.fs.read_link(&link)? else { continue };
        if resolve(&normalize(&sys.fs.abs(&link)), &was) == normalize(&sys.paths.root.join(path)) {
            ops.push(Change::Stale { link, was, prune: Some(Loc::root_of(Root::Home)) }.op());
        }
    }
    Ok(ops)
}

fn status(ctx: &Ctx) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let mut out = std::io::stdout().lock();
    let mut code = ExitCode::SUCCESS;
    for c in Checkout::all(&sys.paths) {
        if status_one(sys, c, &mut out)? == ExitCode::FAILURE {
            code = ExitCode::FAILURE;
        }
    }
    Ok(code)
}

fn status_one(sys: &Sys, c: Checkout, out: &mut impl Write) -> Result<ExitCode> {
    writeln!(out, "{:<9} {}", c.label(), sys.paths.tilde(c.path(&sys.paths)))?;
    if !repo::is_checkout(sys, c) {
        writeln!(out, "          not a git checkout; run othala bootstrap")?;
        return Ok(ExitCode::FAILURE);
    }
    let head = repo::head(sys, c)?;
    let branch = repo::branch(sys, c).unwrap_or_else(|| "detached".to_owned());
    writeln!(out, "head      {} ({branch})", short(&head))?;
    match repo::upstream(sys, c) {
        Ok(up) => {
            let (behind, ahead) = repo::behind_ahead(sys, c)?;
            writeln!(out, "upstream  {}: {behind} behind, {ahead} ahead (as of the last fetch)", short(&up))?;
        }
        Err(_) => writeln!(out, "upstream  none")?,
    }
    let dirty = repo::dirty(sys, c, &[])?;
    if dirty.is_empty() {
        writeln!(out, "changes   none")?;
    } else {
        writeln!(out, "changes   {} uncommitted", dirty.len())?;
        for l in &dirty {
            writeln!(out, "          {l}")?;
        }
    }
    match compat::read(sys, c) {
        Ok(Some(m)) => match compat::check_manifest(c, &m) {
            None => writeln!(out, "compat    othala {} fits (needs {}, schema {})", compat::VERSION, m.cli, m.schema)?,
            Some(mm) => writeln!(out, "compat    {}; {}", mm.message(), mm.hint())?,
        },
        Ok(None) => writeln!(out, "compat    no othala.toml")?,
        Err(e) => writeln!(out, "compat    {e:#}")?,
    }
    Ok(ExitCode::SUCCESS)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    #[test]
    fn links_to_files_the_pull_deletes_are_removed() {
        let s = Sandbox::new();
        let home = s.home();
        let old = "modules/tools/old/home/.config/old/a.json";
        s.put(&home.join(".config/old/.keep"), "");
        s.symlink(&format!("../../../repo/{old}"), &home.join(".config/old/a.json"));
        // Repointed elsewhere by hand: not ours to remove.
        s.symlink("/elsewhere", &home.join(".config/old/b.json"));
        let g = repo::git(&s.sys, Checkout::Config).display();
        let out = format!("{old}\0modules/tools/old/home/.config/old/b.json\0modules/tools/old/module.json\0");
        s.fake.once(&format!("{g} diff"), FakeRunner::stdout(0, &out));
        let ops = deleted_links(&s.sys, Checkout::Config, "aaa", "bbb").unwrap();
        let shown: Vec<String> = ops.iter().map(|o| o.action().describe(&s.sys)).collect();
        assert_eq!(shown, ["remove ~/.config/old/a.json"]);
        assert_eq!(
            s.commands()[0].replacen(&g, "git", 1),
            "git diff -z --name-only --no-renames --diff-filter=D aaa bbb -- modules"
        );
        assert!(deleted_links(&s.sys, Checkout::Shell, "aaa", "bbb").unwrap().is_empty());
    }
}
