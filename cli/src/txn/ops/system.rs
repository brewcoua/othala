//! Files under `/etc` and systemd units: the only ops that need root.
//!
//! `/etc` is read directly where it can be, and through `sudo cmp` where a
//! file is not readable by the user (snapper's configs). Every write goes
//! through `sudo install`/`cp`/`rm`, never through our own file handles.

use anyhow::{Result, bail};
use serde::{Deserialize, Serialize};

use crate::sys::proc::Stdin;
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

/// `systemctl enable` a unit (not `--now`: it starts at the next boot).
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct EnableUnit {
    pub unit: String,
}

/// What `systemctl is-enabled` says: `enabled`, `disabled`, `static`…
pub fn unit_state(sys: &Sys, unit: &str) -> Result<String> {
    let out = sys.run.run(&Cmd::new("systemctl").args(["is-enabled", unit]))?;
    Ok(out.stdout_str().trim().to_owned())
}

impl Action for EnableUnit {
    fn describe(&self, _: &Sys) -> String {
        format!("enable {}", self.unit)
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        Ok(if unit_state(sys, &self.unit)? == "enabled" { Precheck::AlreadyDone } else { Precheck::Ready })
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Value { prev: Some(unit_state(sys, &self.unit)?) })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.run.check(&sudo("systemctl").args(["enable", &self.unit]))?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        match unit_state(sys, &self.unit)?.as_str() {
            "enabled" => Ok(()),
            s => bail!("{} is {s} after enabling it", self.unit),
        }
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let was_enabled = matches!(undo, Undo::Value { prev: Some(p) } if p == "enabled");
        if !was_enabled && unit_state(sys, &self.unit)? == "enabled" {
            sys.run.check(&sudo("systemctl").args(["disable", &self.unit]))?;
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
        let u = EnableUnit { unit: "greetd.service".into() };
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
