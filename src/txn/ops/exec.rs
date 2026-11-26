//! Running a program for its side effect: restoring editor plugins.
//!
//! Like a reload, there is nothing to undo and nothing to check: a failure
//! is a warning, never the transaction's.

use std::path::PathBuf;

use anyhow::{Result, bail};
use serde::{Deserialize, Serialize};

use crate::sys::proc::{Output, Stdin};
use crate::sys::{Cmd, Sys};
use crate::txn::op::{Action, Precheck, Reversibility, Stash, Undo};

/// A command as data, so a journal can say what ran.
#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Argv {
    pub program: String,
    #[serde(default)]
    pub args: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub env: Vec<(String, String)>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cwd: Option<PathBuf>,
    /// Through sudo, which may ask for a password on the terminal.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub privileged: bool,
}

impl Argv {
    pub fn new<I, S>(program: &str, args: I) -> Self
    where
        I: IntoIterator<Item = S>,
        S: Into<String>,
    {
        Self { program: program.to_owned(), args: args.into_iter().map(Into::into).collect(), ..Self::default() }
    }

    #[must_use]
    pub fn env(mut self, k: &str, v: impl Into<String>) -> Self {
        self.env.push((k.to_owned(), v.into()));
        self
    }

    #[must_use]
    pub fn arg(mut self, a: impl Into<String>) -> Self {
        self.args.push(a.into());
        self
    }

    #[must_use]
    pub fn privileged(mut self) -> Self {
        self.privileged = true;
        self
    }

    #[must_use]
    pub fn cwd(mut self, d: impl Into<PathBuf>) -> Self {
        self.cwd = Some(d.into());
        self
    }

    pub fn cmd(&self) -> Cmd {
        let mut c = Cmd::new(&self.program).args(&self.args);
        if self.privileged {
            c = c.privileged().stdin(Stdin::Inherit);
        }
        for (k, v) in &self.env {
            c = c.env(k, v);
        }
        if let Some(d) = &self.cwd {
            c = c.cwd(d);
        }
        c
    }

    /// As a person would type it.
    pub fn display(&self) -> String {
        self.cmd().display()
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Exec {
    /// What it is for, shown before the command: "nvim: plugins".
    pub what: String,
    pub argv: Argv,
    /// Show its output: long work the user wants to follow.
    #[serde(default)]
    pub visible: bool,
    /// On the terminal, input included: a build that asks for sudo.
    #[serde(default)]
    pub tty: bool,
}

impl Exec {
    /// Long work with its output shown: plugin installs.
    pub fn visible(what: impl Into<String>, argv: Argv) -> Self {
        Self { what: what.into(), argv, visible: true, tty: false }
    }

    /// Long work on the terminal, which may ask questions: `makepkg -si`.
    pub fn interactive(what: impl Into<String>, argv: Argv) -> Self {
        Self { tty: true, ..Self::visible(what, argv) }
    }

    fn cmd(&self) -> Cmd {
        self.argv.cmd().stdin(if self.tty { Stdin::Inherit } else { Stdin::Null }).output(if self.visible {
            Output::Inherit
        } else {
            Output::Null
        })
    }
}

impl Action for Exec {
    fn describe(&self, _: &Sys) -> String {
        format!("{}: {}", self.what, self.argv.display())
    }

    fn reversibility(&self) -> Reversibility {
        Reversibility::None
    }

    fn precheck(&self, _: &Sys) -> Result<Precheck> {
        Ok(Precheck::Ready)
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        let c = self.cmd();
        let failed = match sys.run.run(&c) {
            Ok(o) if o.ok() => return Ok(None),
            Ok(o) => format!("status {}", o.status()),
            Err(e) => format!("{e:#}"),
        };
        bail!("failed ({failed})")
    }

    fn verify(&self, _: &Sys) -> Result<()> {
        Ok(())
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    #[test]
    fn a_failing_step_fails() {
        let s = Sandbox::new();
        s.fake.on("nvim", FakeRunner::fail(1, ""));
        let e = Exec::visible("nvim: plugins", Argv::new("nvim", ["--headless", "+qa"]));
        assert!(e.apply(&s.sys, &Undo::Nothing).is_err());
    }

    #[test]
    fn describes_itself_with_the_command() {
        let s = Sandbox::new();
        let e = Exec::visible("nvim: plugins", Argv::new("nvim", ["--headless", "+qa"]));
        assert_eq!(e.describe(&s.sys), "nvim: plugins: nvim --headless +qa");
    }
}
