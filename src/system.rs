//! Root-owned files and units: `othala system` (config repo SPECS.md §2.4).
//!
//! Everything else othala manages lives in `$HOME` and links into the
//! checkout. `system/` is the exception: the greeter, the boot loader and
//! the snapshot stack read their configuration as root, some before any
//! session exists, and must not take it (in greetd's and GRUB's case, a
//! command line) from a directory the user can write. Those files are
//! copied with sudo, never linked, and only into `/etc`.

use anyhow::{Result, bail};

use crate::sys::{Kind, Loc, Root, Sys};
use crate::txn::ops::system::{InstallSystemFile, same_content};

/// The system units othala enables, and what a missing one costs. None of
/// them can be left to the user instance, which only exists once a session
/// has started. `enable`, never `--now`: starting greetd from a TTY takes
/// that TTY away mid-bootstrap, and the rest wait for the next boot anyway.
pub const UNITS: &[(&str, &str)] = &[
    // What starts a session at all; it takes tty1 from the getty itself.
    ("greetd.service", "nothing will present a login prompt"),
    // Puts the snapshots in the boot menu.
    ("grub-btrfsd.service", "skipping it"),
    // The hourly snapshots the daily and weekly buckets are filled from.
    ("snapper-timeline.timer", "skipping it"),
    // The only thing that ever deletes a snap-pac pair.
    ("snapper-cleanup.timer", "snapshots would accumulate unbounded"),
    // Networks, Bluetooth and power profiles, which the shell's control
    // centre drives.
    ("NetworkManager.service", "nothing will bring a network up"),
    ("bluetooth.service", "skipping it"),
    ("power-profiles-daemon.service", "skipping it"),
    // NTP: what `timedatectl set-ntp true` enables. A clock left to drift
    // fails package signatures and TLS once it is far enough off.
    ("systemd-timesyncd.service", "the clock will drift"),
    // The zones config's system/etc/firewalld/ installs only apply once it runs.
    ("firewalld.service", "nothing will filter incoming connections"),
];

pub fn root() -> Loc {
    Loc::root_of(Root::Repo).join("system").unwrap_or_else(|_| Loc::root_of(Root::Repo))
}

/// One file under `system/`.
pub struct SystemFile {
    pub op: InstallSystemFile,
    /// `etc/greetd/config.toml`.
    pub rel: String,
    /// Whether it is installed as it is in the repository.
    pub current: bool,
    /// Whether something different is there now, and will be backed up.
    pub differs: bool,
}

/// Every file under `system/`, sorted, with what installing it takes.
/// Anything that would land outside `/etc` is refused.
pub fn plan(sys: &Sys, stamp: &str) -> Result<Vec<SystemFile>> {
    let root = root();
    if sys.fs.lstat(&root)?.is_none_or(|m| m.kind != Kind::Dir) {
        return Ok(Vec::new());
    }
    let mut out = Vec::new();
    for (src, meta) in sys.fs.walk(&root)? {
        if meta.kind == Kind::Dir {
            continue;
        }
        let rel = src.rel_str().trim_start_matches("system/").to_owned();
        let Some(under_etc) = rel.strip_prefix("etc/") else {
            bail!("system/{rel} would install outside /etc; only /etc is managed");
        };
        let dest = Loc::new(Root::Etc, under_etc)?;
        let backup = Loc::new(Root::State, &format!("backup/{stamp}/{rel}"))?;
        let current = same_content(sys, &src, &dest)?;
        let differs = !current && sys.fs.lstat(&dest)?.is_some();
        out.push(SystemFile { op: InstallSystemFile { src, dest, backup }, rel, current, differs });
    }
    Ok(out)
}

/// Whether systemd knows the unit at all. `list-unit-files` exits zero
/// with no rows when nothing matches, so the output is what tells.
pub fn unit_installed(sys: &Sys, unit: &str) -> bool {
    let c = crate::sys::Cmd::new("systemctl").args(["list-unit-files", "--no-legend", unit]);
    sys.run.run(&c).is_ok_and(|o| !o.stdout_str().trim().is_empty())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Sandbox;

    #[test]
    fn plans_each_file_under_etc() {
        let s = Sandbox::new();
        s.put(&s.repo().join("system/etc/default/grub"), "GRUB\n");
        s.put(&s.repo().join("system/etc/greetd/config.toml"), "new\n");
        s.put(&s.etc().join("greetd/config.toml"), "old\n");
        s.put(&s.etc().join("default/grub"), "GRUB\n");
        let p = plan(&s.sys, "20260925-120000").unwrap();
        let got: Vec<_> = p.iter().map(|f| (f.rel.as_str(), f.current, f.differs)).collect();
        assert_eq!(got, [("etc/default/grub", true, false), ("etc/greetd/config.toml", false, true)]);
        assert_eq!(p[1].op.backup.rel_str(), "backup/20260925-120000/etc/greetd/config.toml");
    }

    #[test]
    fn refuses_anything_outside_etc() {
        let s = Sandbox::new();
        s.put(&s.repo().join("system/usr/bin/evil"), "x");
        assert!(plan(&s.sys, "t").is_err());
    }

    #[test]
    fn no_system_dir_is_nothing_to_do() {
        let s = Sandbox::new();
        assert!(plan(&s.sys, "t").unwrap().is_empty());
    }
}
