//! Installing packages.
//!
//! othala cannot take a package install back: removing what pacman added
//! could take a dependency something else relies on. The op is therefore
//! `Snapshot`-reversible, and snap-pac's pre/post pair is the way back.

use anyhow::Result;
use serde::{Deserialize, Serialize};

use crate::sys::proc::{Output, Stdin};
use crate::sys::{Cmd, Sys};
use crate::txn::op::{Action, Precheck, Reversibility, Stash, Undo};

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "tool", rename_all = "snake_case")]
pub enum Tool {
    /// `sudo pacman`, for the repositories.
    Pacman,
    /// An AUR helper (paru, yay), which calls sudo itself.
    Helper { name: String },
}

impl Tool {
    pub fn name(&self) -> &str {
        match self {
            Self::Pacman => "pacman",
            Self::Helper { name } => name,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct PackageInstall {
    pub tool: Tool,
    pub packages: Vec<String>,
    /// `--noconfirm`: take pacman's defaults instead of asking.
    pub noconfirm: bool,
}

impl PackageInstall {
    /// The install command, as it runs: on the terminal, since pacman asks
    /// questions and a build takes a while.
    pub fn cmd(&self) -> Cmd {
        let mut c = match &self.tool {
            Tool::Pacman => Cmd::new("pacman").privileged(),
            Tool::Helper { name } => Cmd::new(name.as_str()),
        };
        c = c.args(["-S", "--needed"]);
        if self.noconfirm {
            c = c.arg("--noconfirm");
        }
        c.args(&self.packages).stdin(Stdin::Inherit).output(Output::Inherit)
    }
}

/// Whether every one of `packages` is installed: `pacman -T` prints (and
/// fails on) the ones that are not.
pub fn installed(sys: &Sys, packages: &[String]) -> Result<bool> {
    Ok(sys.run.run(&Cmd::new("pacman").arg("-T").args(packages))?.ok())
}

impl Action for PackageInstall {
    fn describe(&self, _: &Sys) -> String {
        let n = self.packages.len();
        format!(
            "install {n} package{} with {}: {}",
            if n == 1 { "" } else { "s" },
            self.tool.name(),
            self.packages.join(" ")
        )
    }

    fn reversibility(&self) -> Reversibility {
        Reversibility::Snapshot
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        if !sys.run.has("pacman") {
            return Ok(Precheck::blocked("pacman is missing; package sets are Arch-only (config repo SPECS.md §9)"));
        }
        if !sys.run.has(self.tool.name()) {
            return Ok(Precheck::blocked(format!("{} is not installed", self.tool.name())));
        }
        Ok(if installed(sys, &self.packages)? { Precheck::AlreadyDone } else { Precheck::Ready })
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.run.check(&self.cmd())?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if installed(sys, &self.packages)? {
            Ok(())
        } else {
            anyhow::bail!("{} reported success, but some packages are still missing", self.tool.name())
        }
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        Ok(())
    }
}

/// `-Syu`: bring every installed package up to date. Like an install, it
/// cannot be taken back but through snap-pac's snapshots.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct SystemUpgrade {
    pub tool: Tool,
    pub noconfirm: bool,
}

impl SystemUpgrade {
    pub fn cmd(&self) -> Cmd {
        let mut c = match &self.tool {
            Tool::Pacman => Cmd::new("pacman").privileged(),
            Tool::Helper { name } => Cmd::new(name.as_str()),
        };
        c = c.arg("-Syu");
        if self.noconfirm {
            c = c.arg("--noconfirm");
        }
        c.stdin(Stdin::Inherit).output(Output::Inherit)
    }
}

/// What `pacman -Qu` still lists, leaving out what pacman.conf ignores.
fn outdated(sys: &Sys) -> Result<Vec<String>> {
    let out = sys.run.run(&Cmd::new("pacman").arg("-Qu"))?;
    Ok(out
        .stdout_str()
        .lines()
        .filter(|l| !l.trim().is_empty() && !l.contains("[ignored]"))
        .map(str::to_owned)
        .collect())
}

impl Action for SystemUpgrade {
    fn describe(&self, _: &Sys) -> String {
        format!("upgrade every package with {}", self.cmd().display())
    }

    fn reversibility(&self) -> Reversibility {
        Reversibility::Snapshot
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        if !sys.run.has("pacman") {
            return Ok(Precheck::blocked(
                "pacman is missing; the system upgrade is Arch-only (config repo SPECS.md §9)",
            ));
        }
        if !sys.run.has(self.tool.name()) {
            return Ok(Precheck::blocked(format!("{} is not installed", self.tool.name())));
        }
        Ok(Precheck::Ready)
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.run.check(&self.cmd())?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        let left = outdated(sys)?;
        if left.is_empty() {
            Ok(())
        } else {
            anyhow::bail!("{} reported success, but {} package(s) are still out of date", self.tool.name(), left.len())
        }
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn an_upgrade_goes_through_the_helper_or_sudo() {
        let a = SystemUpgrade { tool: Tool::Helper { name: "paru".into() }, noconfirm: true };
        assert_eq!(a.cmd().display(), "paru -Syu --noconfirm");
        let b = SystemUpgrade { tool: Tool::Pacman, noconfirm: false };
        assert_eq!(b.cmd().display(), "sudo pacman -Syu");
    }

    #[test]
    fn ignored_packages_do_not_fail_the_upgrade() {
        let s = Sandbox::new();
        let op = SystemUpgrade { tool: Tool::Pacman, noconfirm: false };
        s.fake.on("pacman -Qu", FakeRunner::stdout(0, "linux 6.1-1 -> 6.2-1 [ignored]\n"));
        op.verify(&s.sys).unwrap();
        let s = Sandbox::new();
        s.fake.on("pacman -Qu", FakeRunner::stdout(0, "foot 1.0-1 -> 1.1-1\n"));
        assert!(op.verify(&s.sys).is_err());
    }

    use super::*;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    fn op(tool: Tool, noconfirm: bool) -> PackageInstall {
        PackageInstall { tool, packages: vec!["git".into(), "foot".into()], noconfirm }
    }

    #[test]
    fn pacman_runs_through_sudo_with_needed() {
        assert_eq!(op(Tool::Pacman, false).cmd().display(), "sudo pacman -S --needed git foot");
        assert_eq!(op(Tool::Pacman, true).cmd().display(), "sudo pacman -S --needed --noconfirm git foot");
    }

    #[test]
    fn a_helper_runs_as_the_user() {
        let h = Tool::Helper { name: "paru".into() };
        assert_eq!(op(h.clone(), false).cmd().display(), "paru -S --needed git foot");
        assert_eq!(op(h, true).cmd().display(), "paru -S --needed --noconfirm git foot");
    }

    #[test]
    fn installed_packages_are_already_done() {
        let s = Sandbox::new();
        assert_eq!(op(Tool::Pacman, false).precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        s.fake.on("pacman -T", FakeRunner::stdout(127, "foot\n"));
        assert_eq!(op(Tool::Pacman, false).precheck(&s.sys).unwrap(), Precheck::Ready);
        assert_eq!(s.commands(), ["pacman -T git foot", "pacman -T git foot"]);
    }

    #[test]
    fn no_pacman_blocks() {
        let s = Sandbox::new();
        s.missing(&["pacman"]);
        assert!(matches!(op(Tool::Pacman, false).precheck(&s.sys).unwrap(), Precheck::Blocked { .. }));
    }
}
