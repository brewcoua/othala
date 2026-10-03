//! Running a program for its side effect: a shell backend's start and stop
//! steps, restoring editor plugins.
//!
//! Like a reload, there is nothing to undo and nothing to check: a failure
//! is a warning, never the transaction's. A step marked `may_fail` (a
//! `pkill` with nothing to kill) does not even warn.

use std::path::PathBuf;
use std::time::Duration;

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
    /// What it is for, shown before the command: "astral: start".
    pub what: String,
    pub argv: Argv,
    /// A failure is expected and not worth a warning.
    #[serde(default)]
    pub may_fail: bool,
    /// Seconds before it is killed; none for work that takes as long as it
    /// takes (a plugin install).
    #[serde(default)]
    pub timeout: Option<u64>,
    /// Show its output: long work the user wants to follow.
    #[serde(default)]
    pub visible: bool,
    /// On the terminal, input included: a build that asks for sudo.
    #[serde(default)]
    pub tty: bool,
}

impl Exec {
    /// A quiet step with a timeout: a backend's start, stop or reload.
    /// Output is thrown away rather than captured, since a daemon that
    /// forks (`setsid -f`) would hold a capture pipe open forever.
    pub fn hook(what: impl Into<String>, argv: Argv, may_fail: bool) -> Self {
        Self { what: what.into(), argv, may_fail, timeout: Some(30), visible: false, tty: false }
    }

    /// Long work with its output shown: plugin installs.
    pub fn visible(what: impl Into<String>, argv: Argv) -> Self {
        Self { what: what.into(), argv, may_fail: false, timeout: None, visible: true, tty: false }
    }

    /// Long work on the terminal, which may ask questions: `makepkg -si`.
    pub fn interactive(what: impl Into<String>, argv: Argv) -> Self {
        Self { tty: true, ..Self::visible(what, argv) }
    }

    fn cmd(&self) -> Cmd {
        let mut c = self.argv.cmd().stdin(if self.tty { Stdin::Inherit } else { Stdin::Null });
        c = c.output(if self.visible { Output::Inherit } else { Output::Null });
        if let Some(t) = self.timeout {
            c = c.timeout(Duration::from_secs(t));
        }
        c
    }
}

impl Action for Exec {
    fn describe(&self, _: &Sys) -> String {
        format!("{}: {}", self.what, self.argv.display())
    }

    fn reversibility(&self) -> Reversibility {
        Reversibility::None
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        // Nothing to stop when the program is not even installed.
        Ok(if self.may_fail && !sys.run.has(&self.argv.program) { Precheck::AlreadyDone } else { Precheck::Ready })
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
        if self.may_fail {
            tracing::debug!("{} failed ({failed}); that is expected", c.display());
            return Ok(None);
        }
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
    fn a_failing_step_fails_unless_it_may() {
        let s = Sandbox::new();
        s.fake.on("pkill", FakeRunner::fail(1, ""));
        let argv = Argv::new("pkill", ["-x", "waybar"]);
        assert!(Exec::hook("minimal: stop", argv.clone(), false).apply(&s.sys, &Undo::Nothing).is_err());
        assert!(Exec::hook("minimal: stop", argv, true).apply(&s.sys, &Undo::Nothing).is_ok());
    }

    #[test]
    fn a_step_that_may_fail_is_skipped_without_its_program() {
        let s = Sandbox::new();
        s.missing(&["pkill"]);
        let e = Exec::hook("minimal: stop", Argv::new("pkill", ["-x", "mako"]), true);
        assert_eq!(e.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        let e = Exec::hook("minimal: start", Argv::new("pkill", ["-x", "mako"]), false);
        assert_eq!(e.precheck(&s.sys).unwrap(), Precheck::Ready);
    }

    #[test]
    fn describes_itself_with_the_command() {
        let s = Sandbox::new();
        let e = Exec::hook("astral: start", Argv::new("qs", ["-c", "astral", "-d", "-n"]), false);
        assert_eq!(e.describe(&s.sys), "astral: start: qs -c astral -d -n");
    }
}
