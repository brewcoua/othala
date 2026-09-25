//! The checkout, through `git`.
//!
//! Every call is an argv with `-c core.hooksPath=/dev/null`: a hook in the
//! repository (or one a pull brings) never runs as a side effect of othala
//! looking at it or updating it. Updates are fetch plus fast-forward only;
//! local commits, a dirty tree or diverged history stop them with a hint.

use anyhow::Result;

use crate::error::hinted;
use crate::sys::fs::ambient_stat;
use crate::sys::proc::{Output, Stdin};
use crate::sys::{Cmd, Root, Sys};

/// Where `bootstrap` clones from when `OTHALA_REPO` does not say.
pub const DEFAULT_URL: &str = "https://gitlab.com/brewcoua/othala.git";

/// `git` against the checkout, hooks off.
pub fn git(sys: &Sys) -> Cmd {
    Cmd::new("git").args(["-c", "core.hooksPath=/dev/null", "-C"]).arg(sys.fs.root_path(Root::Repo))
}

/// Whether the checkout is a git work tree.
pub fn is_checkout(sys: &Sys) -> bool {
    ambient_stat(&sys.fs.root_path(Root::Repo).join(".git")).found().is_some()
}

pub fn rev(sys: &Sys, what: &str) -> Result<String> {
    sys.run.stdout(&git(sys).args(["rev-parse", "--verify", "--quiet"]).arg(format!("{what}^{{commit}}")))
}

pub fn head(sys: &Sys) -> Result<String> {
    rev(sys, "HEAD")
}

/// Tracked files with changes, as `git status --porcelain` lists them.
/// Untracked files do not stop a fast-forward and are not counted.
pub fn dirty(sys: &Sys, paths: &[&str]) -> Result<Vec<String>> {
    let mut c = git(sys).args(["status", "--porcelain", "--untracked-files=no"]);
    if !paths.is_empty() {
        c = c.arg("--").args(paths);
    }
    Ok(sys.run.stdout(&c)?.lines().filter(|l| !l.trim().is_empty()).map(str::to_owned).collect())
}

/// Every file under `paths` that differs from HEAD, untracked ones included:
/// what an installer may have written through a symlink.
pub fn changes(sys: &Sys, paths: &[&str]) -> Result<Vec<String>> {
    let c = git(sys).args(["status", "--porcelain", "--"]).args(paths);
    Ok(sys.run.stdout(&c)?.lines().filter(|l| !l.trim().is_empty()).map(str::to_owned).collect())
}

/// Fetch the upstream. It may ask for an SSH passphrase, so it keeps the
/// terminal.
pub fn fetch(sys: &Sys) -> Result<()> {
    sys.run.check(&git(sys).args(["fetch", "--quiet"]).stdin(Stdin::Inherit).output(Output::Inherit))?;
    Ok(())
}

/// The commit the current branch tracks.
pub fn upstream(sys: &Sys) -> Result<String> {
    rev(sys, "@{upstream}").map_err(|_| {
        hinted(
            "the checkout's branch tracks no upstream",
            format!("set one with git -C {} branch --set-upstream-to origin/master", sys.paths.root.display()),
        )
    })
}

pub fn is_ancestor(sys: &Sys, ancestor: &str, of: &str) -> Result<bool> {
    Ok(sys.run.run(&git(sys).args(["merge-base", "--is-ancestor", ancestor, of]))?.ok())
}

/// `git verify-commit`: a good signature from a key the user's gpg trusts.
pub fn verify_commit(sys: &Sys, commit: &str) -> Result<()> {
    let out = sys.run.run(&git(sys).args(["verify-commit", commit]))?;
    if out.ok() {
        return Ok(());
    }
    Err(hinted(
        format!("{} is not signed by a key you trust: {}", short(commit), out.stderr_line()),
        "import the signing key, or drop [update] require_signed from local.toml",
    ))
}

/// The current branch's name, or `None` on a detached HEAD.
pub fn branch(sys: &Sys) -> Option<String> {
    sys.run.stdout(&git(sys).args(["symbolic-ref", "--quiet", "--short", "HEAD"])).ok().filter(|b| !b.is_empty())
}

/// How many commits HEAD is behind and ahead of its upstream, as of the
/// last fetch.
pub fn behind_ahead(sys: &Sys) -> Result<(u32, u32)> {
    let out = sys.run.stdout(&git(sys).args(["rev-list", "--left-right", "--count", "@{upstream}...HEAD"]))?;
    let mut it = out.split_whitespace().map(str::parse::<u32>);
    match (it.next(), it.next()) {
        (Some(Ok(behind)), Some(Ok(ahead))) => Ok((behind, ahead)),
        _ => anyhow::bail!("unexpected git rev-list output: {out}"),
    }
}

pub fn short(commit: &str) -> &str {
    commit.get(..12).unwrap_or(commit)
}

/// What a pull would do.
#[derive(Debug, PartialEq, Eq)]
pub enum Pull {
    UpToDate,
    /// Local commits the upstream does not have; nothing to pull.
    Ahead,
    FastForward {
        from: String,
        to: String,
    },
}

/// Fetch, then decide. Refuses a dirty tree and diverged history: both are
/// decisions to make by hand (docs/90-maintenance.md).
pub fn plan_pull(sys: &Sys, fetch_first: bool) -> Result<Pull> {
    if !is_checkout(sys) {
        return Err(hinted(
            format!("{} is not a git checkout", sys.paths.root.display()),
            "run othala bootstrap to clone it, or set OTHALA_ROOT",
        ));
    }
    let dirty = dirty(sys, &[])?;
    if !dirty.is_empty() {
        return Err(hinted(
            format!("the checkout has {} uncommitted change(s)", dirty.len()),
            format!("commit or stash them (git -C {} status), then pull again", sys.paths.root.display()),
        ));
    }
    if fetch_first {
        fetch(sys)?;
    }
    let from = head(sys)?;
    let to = upstream(sys)?;
    if from == to {
        return Ok(Pull::UpToDate);
    }
    if is_ancestor(sys, &from, &to)? {
        return Ok(Pull::FastForward { from, to });
    }
    if is_ancestor(sys, &to, &from)? {
        return Ok(Pull::Ahead);
    }
    Err(hinted(
        "the checkout and its upstream have diverged",
        format!("rebase or merge by hand in {}", sys.paths.root.display()),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    fn checkout(s: &Sandbox) {
        s.put(&s.repo().join(".git/HEAD"), "ref: refs/heads/master\n");
    }

    #[test]
    fn every_call_turns_hooks_off() {
        let s = Sandbox::new();
        let _ = head(&s.sys);
        let c = &s.commands()[0];
        assert!(c.starts_with("git -c core.hooksPath=/dev/null -C "), "{c}");
        assert!(c.ends_with("rev-parse --verify --quiet 'HEAD^{commit}'"), "{c}");
    }

    #[test]
    fn plans_follow_the_history() {
        let s = Sandbox::new();
        checkout(&s);
        let g = git(&s.sys).display();
        s.fake.on(&format!("{g} rev-parse --verify --quiet 'HEAD"), FakeRunner::stdout(0, "aaa\n"));
        s.fake.on(&format!("{g} rev-parse --verify --quiet '@"), FakeRunner::stdout(0, "bbb\n"));
        s.fake.once(&format!("{g} merge-base --is-ancestor aaa bbb"), FakeRunner::stdout(0, ""));
        assert_eq!(plan_pull(&s.sys, false).unwrap(), Pull::FastForward { from: "aaa".into(), to: "bbb".into() });
        s.fake.once(&format!("{g} merge-base --is-ancestor aaa bbb"), FakeRunner::stdout(1, ""));
        s.fake.once(&format!("{g} merge-base --is-ancestor bbb aaa"), FakeRunner::stdout(0, ""));
        assert_eq!(plan_pull(&s.sys, false).unwrap(), Pull::Ahead);
        s.fake.on(&format!("{g} merge-base"), FakeRunner::stdout(1, ""));
        let e = plan_pull(&s.sys, false).unwrap_err();
        assert!(e.to_string().contains("diverged"));
    }

    #[test]
    fn a_dirty_tree_is_refused() {
        let s = Sandbox::new();
        checkout(&s);
        s.fake.on(&format!("{} status", git(&s.sys).display()), FakeRunner::stdout(0, " M lib/x.sh\n"));
        let e = plan_pull(&s.sys, true).unwrap_err();
        assert!(e.to_string().contains("1 uncommitted change"));
        assert!(!s.commands().iter().any(|c| c.contains(" fetch")));
    }

    #[test]
    fn not_a_checkout_says_so() {
        let s = Sandbox::new();
        assert!(plan_pull(&s.sys, true).unwrap_err().to_string().contains("not a git checkout"));
    }
}
