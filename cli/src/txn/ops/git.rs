//! Moving the checkout: a fast-forward, and the first clone.

use anyhow::{Result, bail};
use serde::{Deserialize, Serialize};

use crate::repo::{self, Checkout, git, short};
use crate::sys::fs::ambient_stat;
use crate::sys::proc::{Output, Stdin};
use crate::sys::{Cmd, Sys};
use crate::txn::op::{Action, Precheck, Reversibility, Stash, Undo};

/// `git merge --ff-only` from one commit to a later one. Undone with
/// `git reset --keep`, which is safe here: the tree was clean before, and
/// `--keep` refuses rather than lose a change made since.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct FastForward {
    #[serde(default)]
    pub checkout: Checkout,
    pub from: String,
    pub to: String,
}

impl Action for FastForward {
    fn describe(&self, _: &Sys) -> String {
        format!("fast-forward the {} checkout {} → {}", self.checkout.label(), short(&self.from), short(&self.to))
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        let head = repo::head(sys, self.checkout)?;
        if head == self.to {
            return Ok(Precheck::AlreadyDone);
        }
        if head != self.from {
            return Ok(Precheck::blocked(format!(
                "the {} checkout moved to {} meanwhile",
                self.checkout.label(),
                short(&head)
            )));
        }
        Ok(Precheck::Ready)
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Value { prev: Some(self.from.clone()) })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.run.check(&git(sys, self.checkout).args(["merge", "--ff-only", "--quiet", &self.to]))?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        let head = repo::head(sys, self.checkout)?;
        if head != self.to {
            bail!(
                "the {} checkout is at {} after the fast-forward, not {}",
                self.checkout.label(),
                short(&head),
                short(&self.to)
            );
        }
        Ok(())
    }

    fn revert(&self, sys: &Sys, _: &Undo) -> Result<()> {
        if repo::head(sys, self.checkout)? != self.from {
            sys.run.check(&git(sys, self.checkout).args(["reset", "--keep", "--quiet", &self.from]))?;
        }
        Ok(())
    }
}

/// `git clone` into the checkout's place, which must not exist yet.
///
/// Not undone: git removes a clone that fails, and a clone that succeeded
/// is what every later step needs, whatever happens to them.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Clone {
    #[serde(default)]
    pub checkout: Checkout,
    pub url: String,
}

impl Action for Clone {
    fn describe(&self, sys: &Sys) -> String {
        format!("clone {} into {}", self.url, sys.paths.tilde(sys.fs.root_path(self.checkout.root())))
    }

    fn reversibility(&self) -> Reversibility {
        Reversibility::Snapshot
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        if repo::is_checkout(sys, self.checkout) {
            return Ok(Precheck::AlreadyDone);
        }
        if ambient_stat(sys.fs.root_path(self.checkout.root())).found().is_some() {
            return Ok(Precheck::Blocked {
                reason: format!(
                    "{} exists and is not a git checkout",
                    sys.fs.root_path(self.checkout.root()).display()
                ),
                hint: Some("move it aside, or point OTHALA_ROOT or OTHALA_SHELL_ROOT elsewhere".to_owned()),
            });
        }
        if !self.url.starts_with("https://") && !self.url.starts_with("git@") && !self.url.starts_with("ssh://") {
            return Ok(Precheck::blocked(format!("refusing to clone from {}: use https or ssh", self.url)));
        }
        Ok(Precheck::Ready)
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        let dest = sys.fs.root_path(self.checkout.root());
        sys.run.check(
            &Cmd::new("git")
                .args(["-c", "core.hooksPath=/dev/null", "clone", "--quiet", "--", &self.url])
                .arg(dest)
                .stdin(Stdin::Inherit)
                .output(Output::Inherit),
        )?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        repo::head(sys, self.checkout).map(|_| ())
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::Root;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    #[test]
    fn a_fast_forward_and_its_undo() {
        let s = Sandbox::new();
        let g = git(&s.sys, Checkout::Config).display();
        let ff = FastForward { checkout: Checkout::Config, from: "aaa".into(), to: "bbb".into() };
        s.fake.once(&format!("{g} rev-parse"), FakeRunner::stdout(0, "aaa\n"));
        assert_eq!(ff.precheck(&s.sys).unwrap(), Precheck::Ready);
        let undo = ff.prepare(&s.sys, &Stash { dir: crate::sys::Loc::root_of(Root::State), index: 0 }).unwrap();
        ff.apply(&s.sys, &undo).unwrap();
        s.fake.once(&format!("{g} rev-parse"), FakeRunner::stdout(0, "bbb\n"));
        ff.verify(&s.sys).unwrap();
        s.fake.once(&format!("{g} rev-parse"), FakeRunner::stdout(0, "bbb\n"));
        ff.revert(&s.sys, &undo).unwrap();
        let cmds: Vec<String> = s.commands().iter().map(|c| c.replacen(&g, "git", 1)).collect();
        assert_eq!(
            cmds,
            [
                "git rev-parse --verify --quiet 'HEAD^{commit}'",
                "git merge --ff-only --quiet bbb",
                "git rev-parse --verify --quiet 'HEAD^{commit}'",
                "git rev-parse --verify --quiet 'HEAD^{commit}'",
                "git reset --keep --quiet aaa",
            ]
        );
        // Undone already: nothing more to do.
        s.fake.once(&format!("{g} rev-parse"), FakeRunner::stdout(0, "aaa\n"));
        ff.revert(&s.sys, &undo).unwrap();
        assert_eq!(s.commands().len(), 6);
    }

    #[test]
    fn a_moved_head_blocks_it() {
        let s = Sandbox::new();
        s.fake.once("git", FakeRunner::stdout(0, "ccc\n"));
        let ff = FastForward { checkout: Checkout::Config, from: "aaa".into(), to: "bbb".into() };
        assert!(matches!(ff.precheck(&s.sys).unwrap(), Precheck::Blocked { .. }));
    }

    #[test]
    fn a_clone_needs_an_empty_place_and_a_safe_url() {
        let s = Sandbox::new();
        // The sandbox's checkout exists and is not a git work tree.
        let c = Clone { checkout: Checkout::Config, url: "https://gitlab.com/futharkd/othala/config.git".into() };
        assert!(matches!(c.precheck(&s.sys).unwrap(), Precheck::Blocked { .. }));
        s.put(&s.repo().join(".git/HEAD"), "ref: refs/heads/master\n");
        assert_eq!(c.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        let c = Clone { checkout: Checkout::Config, url: "file:///tmp/evil".into() };
        s.remove(s.repo());
        assert!(matches!(c.precheck(&s.sys).unwrap(), Precheck::Blocked { .. }));
        let c = Clone { checkout: Checkout::Config, url: "https://gitlab.com/futharkd/othala/config.git".into() };
        assert_eq!(c.precheck(&s.sys).unwrap(), Precheck::Ready);
        c.apply(&s.sys, &Undo::Nothing).unwrap();
        assert_eq!(
            s.commands(),
            [format!(
                "git -c core.hooksPath=/dev/null clone --quiet -- https://gitlab.com/futharkd/othala/config.git {}",
                s.repo().display()
            )]
        );
    }
}
