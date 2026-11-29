//! Files under `/etc` and systemd units: the only ops that need root.
//!
//! `/etc` is read directly where it can be, and through `sudo cmp` where a
//! file is not readable by the user (snapper's configs). Every write goes
//! through `sudo install`/`cp`/`rm`, never through our own file handles.

use std::path::{Path, PathBuf};

use anyhow::{Result, bail};
use serde::{Deserialize, Serialize};

use crate::platform;
use crate::sys::proc::{Output, Stdin};
use crate::sys::{Cmd, Kind, Loc, Sys};
use crate::txn::op::{Action, Precheck, Prev, Stash, Undo};
use crate::txn::ops::fs::missing_dirs;

fn sudo(program: &str) -> Cmd {
    // sudo may ask for a password on the terminal.
    Cmd::new(program).privileged().stdin(Stdin::Inherit)
}

/// Install a file from the checkout's `system/` into `/etc`, keeping a
/// backup of what was there.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct InstallSystemFile {
    /// `system/<src>`.
    pub src: Loc,
    /// `/etc/…`.
    pub dest: Loc,
    /// Where the previous file is copied: `state/backup/<stamp>/etc/…`.
    pub backup: Loc,
}

/// Whether `a` (a file we can read) and `b` (in `/etc`) hold the same bytes.
pub fn same_content(sys: &Sys, a: &Loc, b: &Loc) -> Result<bool> {
    let Some(want) = sys.fs.read(a)? else { return Ok(false) };
    if sys.fs.lstat(b)?.is_none() {
        return Ok(false);
    }
    match sys.fs.read(b) {
        Ok(got) => Ok(got.as_deref() == Some(want.as_slice())),
        // Unreadable to us (0600 root): ask root to compare.
        Err(_) => Ok(sys.run.run(&sudo("cmp").arg("-s").arg(sys.fs.abs(a)).arg(sys.fs.abs(b)))?.ok()),
    }
}

impl InstallSystemFile {
    fn install(&self, sys: &Sys) -> Cmd {
        sudo("install")
            .args(["-D", "-m", "0644", "-o", "root", "-g", "root"])
            .arg(sys.fs.abs(&self.src))
            .arg(sys.fs.abs(&self.dest))
    }
}

impl Action for InstallSystemFile {
    fn describe(&self, sys: &Sys) -> String {
        format!("install {}", sys.fs.abs(&self.dest).display())
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        match sys.fs.lstat(&self.src)? {
            Some(m) if m.kind == Kind::File => {}
            _ => return Ok(Precheck::blocked(format!("{} is not a regular file", sys.show(&self.src)))),
        }
        match sys.fs.lstat(&self.dest)? {
            Some(m) if m.kind != Kind::File => {
                return Ok(Precheck::blocked(format!(
                    "{} is in the way: it is not a regular file",
                    sys.fs.abs(&self.dest).display()
                )));
            }
            _ => {}
        }
        missing_dirs(sys, &self.dest)?;
        Ok(if same_content(sys, &self.src, &self.dest)? { Precheck::AlreadyDone } else { Precheck::Ready })
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        let made = missing_dirs(sys, &self.dest)?;
        let prev = match sys.fs.lstat(&self.dest)? {
            None => Prev::Absent,
            Some(m) => {
                if let Some(p) = self.backup.parent() {
                    sys.fs.create_dir_all(&p, 0o700)?;
                }
                sys.run.check(&sudo("cp").arg("-p").arg(sys.fs.abs(&self.dest)).arg(sys.fs.abs(&self.backup)))?;
                Prev::File { stash: self.backup.clone(), mode: m.mode }
            }
        };
        Ok(Undo::Path { prev, made })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.run.check(&self.install(sys))?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if !same_content(sys, &self.src, &self.dest)? {
            bail!("{} does not match the repository after installing it", sys.fs.abs(&self.dest).display());
        }
        match sys.fs.lstat(&self.dest)? {
            Some(m) if m.mode & 0o7777 == 0o644 && m.uid == 0 => Ok(()),
            _ => bail!("{} is not a root-owned 0644 file", sys.fs.abs(&self.dest).display()),
        }
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Path { prev, made } = undo else { return Ok(()) };
        let dest = sys.fs.abs(&self.dest);
        if let Prev::File { stash, .. } = prev {
            sys.run.check(&sudo("cp").arg("-p").arg(sys.fs.abs(stash)).arg(&dest))?;
            return Ok(());
        }
        if sys.fs.lstat(&self.dest)?.is_some() {
            sys.run.check(&sudo("rm").arg("-f").arg("--").arg(&dest))?;
        }
        for dir in made.iter().rev() {
            // Only if empty; anything else is someone else's.
            let _ = sys.run.run(&sudo("rmdir").arg("--").arg(sys.fs.abs(dir)));
        }
        Ok(())
    }
}

/// `systemctl enable` a unit (not `--now`: it starts at the next boot, or
/// for a user unit, the next login).
///
/// Only a `disabled` unit has anything to enable. A unit with no
/// `[Install]` section reports `static` and `systemctl enable` on it is an
/// error, not a step — `gpg-agent.socket` is the one in othala's lists:
/// gpg launches its own agent, and the socket is activated by the path it
/// listens on. `indirect`, `alias`, `generated` and `enabled-runtime` are
/// each already as enabled as they can get (greetd reaches `enabled`
/// through its `display-manager.service` alias, config repo SPECS.md §2.4).
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct EnableUnit {
    pub unit: String,
    /// A user unit (`systemctl --user`), which needs no sudo.
    #[serde(default)]
    pub user: bool,
}

/// Whether a `systemctl is-enabled` state leaves othala nothing to do.
fn satisfied(state: &str) -> bool {
    matches!(state, "enabled" | "enabled-runtime" | "static" | "indirect" | "alias" | "generated")
}

/// What `systemctl is-enabled` says: `enabled`, `disabled`, `static`…
pub fn unit_state(sys: &Sys, unit: &str) -> Result<String> {
    unit_state_of(sys, unit, false)
}

fn unit_state_of(sys: &Sys, unit: &str, user: bool) -> Result<String> {
    let mut c = Cmd::new("systemctl");
    if user {
        c = c.arg("--user");
    }
    let out = sys.run.run(&c.args(["is-enabled", unit]))?;
    Ok(out.stdout_str().trim().to_owned())
}

/// Whether the user manager knows `unit`: `list-unit-files` exits zero
/// with no rows when nothing matches, so the output says.
pub fn user_unit_exists(sys: &Sys, unit: &str) -> Result<bool> {
    let out = sys.run.run(&Cmd::new("systemctl").args(["--user", "list-unit-files", "--no-legend", unit]))?;
    Ok(out.ok() && !out.stdout_str().trim().is_empty())
}

impl EnableUnit {
    pub fn system(unit: &str) -> Self {
        Self { unit: unit.to_owned(), user: false }
    }

    pub fn user(unit: &str) -> Self {
        Self { unit: unit.to_owned(), user: true }
    }

    fn state(&self, sys: &Sys) -> Result<String> {
        unit_state_of(sys, &self.unit, self.user)
    }

    fn systemctl(&self, verb: &str) -> Cmd {
        if self.user {
            Cmd::new("systemctl").args(["--user", verb, &self.unit])
        } else {
            sudo("systemctl").args([verb, &self.unit])
        }
    }
}

impl Action for EnableUnit {
    fn describe(&self, _: &Sys) -> String {
        if self.user { format!("enable the user unit {}", self.unit) } else { format!("enable {}", self.unit) }
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        let state = self.state(sys)?;
        Ok(match state.as_str() {
            s if satisfied(s) => Precheck::AlreadyDone,
            "masked" => Precheck::blocked(format!("{} is masked; unmask it first", self.unit)),
            _ => Precheck::Ready,
        })
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Value { prev: Some(self.state(sys)?) })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.run.check(&self.systemctl("enable"))?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        match self.state(sys)?.as_str() {
            s if satisfied(s) => Ok(()),
            s => bail!("{} is {s} after enabling it", self.unit),
        }
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let was_enabled = matches!(undo, Undo::Value { prev: Some(p) } if satisfied(p));
        if !was_enabled && self.state(sys)? == "enabled" {
            sys.run.check(&self.systemctl("disable"))?;
        }
        Ok(())
    }
}

/// Change the login shell with `chsh`, which asks for the password.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Chsh {
    pub shell: PathBuf,
}

impl Chsh {
    fn cmd(shell: &Path) -> Cmd {
        Cmd::new("chsh").arg("-s").arg(shell).stdin(Stdin::Inherit).output(Output::Inherit)
    }
}

impl Action for Chsh {
    fn describe(&self, _: &Sys) -> String {
        format!("make {} the login shell", self.shell.display())
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        if platform::login_shell(sys).as_deref() == Some(self.shell.as_path()) {
            return Ok(Precheck::AlreadyDone);
        }
        if !platform::is_listed_shell(sys, &self.shell) {
            return Ok(Precheck::blocked(format!(
                "{} is not listed in /etc/shells, so chsh would refuse it",
                self.shell.display()
            )));
        }
        if !sys.run.has("chsh") {
            return Ok(Precheck::blocked("chsh is missing; set the login shell by hand"));
        }
        Ok(Precheck::Ready)
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Value { prev: platform::login_shell(sys).map(|p| p.to_string_lossy().into_owned()) })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.run.check(&Self::cmd(&self.shell))?;
        Ok(Some("log out and back in for it to take effect".to_owned()))
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        match platform::login_shell(sys) {
            Some(s) if s == self.shell => Ok(()),
            Some(s) => bail!("the login shell is still {}", s.display()),
            None => bail!("the login shell cannot be read back"),
        }
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        if let Undo::Value { prev: Some(prev) } = undo
            && platform::login_shell(sys).as_deref() != Some(Path::new(prev))
        {
            sys.run.check(&Self::cmd(Path::new(prev)))?;
        }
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
    fn a_user_unit_needs_no_sudo() {
        let s = Sandbox::new();
        s.fake.on("systemctl --user is-enabled", FakeRunner::stdout(1, "disabled\n"));
        let u = EnableUnit::user("pipewire.socket");
        assert_eq!(u.precheck(&s.sys).unwrap(), Precheck::Ready);
        u.apply(&s.sys, &Undo::Nothing).unwrap();
        assert!(s.fake.commands().contains(&"systemctl --user enable pipewire.socket".to_owned()));
        u.revert(&s.sys, &Undo::Value { prev: Some("disabled".into()) }).unwrap();
        assert!(!s.fake.commands().iter().any(|c| c.contains("disable pipewire")), "it is still disabled");
    }

    #[test]
    fn a_static_unit_is_left_alone() {
        let s = Sandbox::new();
        s.fake.on("systemctl --user is-enabled", FakeRunner::stdout(0, "static\n"));
        let u = EnableUnit::user("gpg-agent.socket");
        assert_eq!(u.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        u.verify(&s.sys).unwrap();
        assert!(!s.fake.commands().iter().any(|c| c.contains("--user enable")));
    }

    #[test]
    fn a_masked_unit_is_blocked() {
        let s = Sandbox::new();
        s.fake.on("systemctl is-enabled", FakeRunner::stdout(1, "masked\n"));
        let u = EnableUnit::system("greetd.service");
        assert!(matches!(u.precheck(&s.sys).unwrap(), Precheck::Blocked { reason, .. } if reason.contains("masked")));
    }

    #[test]
    fn chsh_only_runs_when_it_changes_something() {
        let s = Sandbox::new();
        let uid = s.sys.paths.session.uid;
        let passwd = |shell: &str| FakeRunner::stdout(0, &format!("me:x:{uid}:{uid}::/home/me:{shell}\n"));
        s.fake.once("getent passwd", passwd("/usr/bin/zsh"));
        let op = Chsh { shell: PathBuf::from("/usr/bin/zsh") };
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);

        s.fake.once("getent passwd", passwd("/bin/bash"));
        assert!(matches!(op.precheck(&s.sys).unwrap(), Precheck::Blocked { .. }), "zsh is not in /etc/shells");

        s.put(&s.etc().join("shells"), "/bin/bash\n/usr/bin/zsh\n");
        s.fake.once("getent passwd", passwd("/bin/bash"));
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::Ready);
        s.fake.once("getent passwd", passwd("/bin/bash"));
        op.revert(&s.sys, &Undo::Value { prev: Some("/bin/bash".into()) }).unwrap();
        s.fake.once("getent passwd", passwd("/usr/bin/zsh"));
        op.revert(&s.sys, &Undo::Value { prev: Some("/bin/bash".into()) }).unwrap();
        let chsh: Vec<_> = s.fake.commands().into_iter().filter(|c| c.starts_with("chsh")).collect();
        assert_eq!(chsh, ["chsh -s /bin/bash"]);
    }

    fn op(s: &Sandbox) -> InstallSystemFile {
        s.put(&s.repo().join("system/etc/greetd/config.toml"), "[terminal]\n");
        InstallSystemFile {
            src: Loc::new(Root::Repo, "system/etc/greetd/config.toml").unwrap(),
            dest: Loc::new(Root::Etc, "greetd/config.toml").unwrap(),
            backup: Loc::new(Root::State, "backup/20260925-120000/etc/greetd/config.toml").unwrap(),
        }
    }

    #[test]
    fn a_current_file_is_already_done() {
        let s = Sandbox::new();
        let o = op(&s);
        s.put(&s.etc().join("greetd/config.toml"), "[terminal]\n");
        assert_eq!(o.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
    }

    #[test]
    fn a_new_file_is_installed_by_root() {
        let s = Sandbox::new();
        let o = op(&s);
        assert_eq!(o.precheck(&s.sys).unwrap(), Precheck::Ready);
        let undo = o.prepare(&s.sys, &stash()).unwrap();
        assert!(matches!(&undo, Undo::Path { prev: Prev::Absent, made } if made.len() == 1));
        o.apply(&s.sys, &undo).unwrap();
        let etc = s.etc();
        let repo = s.repo().display().to_string();
        assert_eq!(
            s.commands(),
            [format!(
                "sudo install -D -m 0644 -o root -g root {repo}/system/etc/greetd/config.toml {}/greetd/config.toml",
                etc.display()
            )]
        );
    }

    #[test]
    fn a_changed_file_is_backed_up_first_and_restored_on_revert() {
        let s = Sandbox::new();
        let o = op(&s);
        s.put(&s.etc().join("greetd/config.toml"), "old\n");
        assert_eq!(o.precheck(&s.sys).unwrap(), Precheck::Ready);
        let undo = o.prepare(&s.sys, &stash()).unwrap();
        o.revert(&s.sys, &undo).unwrap();
        let cmds = s.commands();
        assert!(cmds[0].starts_with("sudo cp -p ") && cmds[0].ends_with("etc/greetd/config.toml"), "{cmds:?}");
        assert!(cmds[0].contains("/greetd/config.toml ") && cmds[0].contains("backup/20260925-120000"));
        assert!(cmds[1].starts_with("sudo cp -p ") && cmds[1].contains("backup/20260925-120000"), "{cmds:?}");
    }

    #[test]
    fn a_symlinked_source_is_refused() {
        let s = Sandbox::new();
        let o = op(&s);
        s.symlink("/etc/shadow", &s.repo().join("system/etc/greetd/config.toml"));
        assert!(matches!(o.precheck(&s.sys).unwrap(), Precheck::Blocked { .. }));
    }

    #[test]
    fn enabling_a_unit_and_taking_it_back() {
        let s = Sandbox::new();
        let u = EnableUnit::system("greetd.service");
        s.fake.once("systemctl is-enabled", FakeRunner::stdout(1, "disabled\n"));
        assert_eq!(u.precheck(&s.sys).unwrap(), Precheck::Ready);
        s.fake.once("systemctl is-enabled", FakeRunner::stdout(1, "disabled\n"));
        let undo = u.prepare(&s.sys, &stash()).unwrap();
        u.apply(&s.sys, &undo).unwrap();
        s.fake.once("systemctl is-enabled", FakeRunner::stdout(0, "enabled\n"));
        u.revert(&s.sys, &undo).unwrap();
        assert_eq!(
            s.commands()[2..],
            [
                "sudo systemctl enable greetd.service",
                "systemctl is-enabled greetd.service",
                "sudo systemctl disable greetd.service"
            ]
        );
        s.fake.once("systemctl is-enabled", FakeRunner::stdout(0, "enabled\n"));
        assert_eq!(u.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
    }

    fn stash() -> Stash {
        Stash { dir: Loc::new(Root::State, "txn/t").unwrap(), index: 0 }
    }
}
