//! What machine this is: the distribution, and the user's login shell.

use std::path::PathBuf;

use serde::Deserialize;

use crate::sys::fs::ambient_read;
use crate::sys::{Cmd, Root, Sys};

/// `ID` from `/etc/os-release`, or `$OTHALA_OS_ID` when set; `unknown`
/// when neither says.
///
/// `/etc/os-release` is usually a symlink into `/usr/lib`, out of the `/etc`
/// root, so it is read as an ambient file.
pub fn os_id(sys: &Sys) -> String {
    if let Some(id) = crate::paths::var("OTHALA_OS_ID") {
        return id;
    }
    let path = sys.fs.root_path(Root::Etc).join("os-release");
    ambient_read(&path, 64 * 1024)
        .found()
        .and_then(|b| parse_os_release_id(&String::from_utf8_lossy(&b)))
        .unwrap_or_else(|| "unknown".to_owned())
}

fn parse_os_release_id(text: &str) -> Option<String> {
    text.lines()
        .filter_map(|l| l.trim().strip_prefix("ID="))
        .map(|v| v.trim().trim_matches(|c| c == '"' || c == '\'').to_owned())
        .find(|v| !v.is_empty())
}

/// A distribution othala has package lists for.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Distro {
    Arch,
    Fedora,
}

pub fn distro(sys: &Sys) -> Option<Distro> {
    match os_id(sys).as_str() {
        "arch" => Some(Distro::Arch),
        "fedora" => Some(Distro::Fedora),
        _ => None,
    }
}

pub fn is_arch(sys: &Sys) -> bool {
    os_id(sys) == "arch"
}

/// The user's login shell, from the password database.
pub fn login_shell(sys: &Sys) -> Option<PathBuf> {
    let uid = sys.paths.session.uid.to_string();
    let line = sys.run.stdout(&Cmd::new("getent").args(["passwd", &uid])).ok()?;
    line.lines().next()?.split(':').nth(6).filter(|s| !s.is_empty()).map(PathBuf::from)
}

/// Whether `/etc/shells` lists `shell`: chsh refuses one it does not.
pub fn is_listed_shell(sys: &Sys, shell: &std::path::Path) -> bool {
    let path = sys.fs.root_path(Root::Etc).join("shells");
    ambient_read(&path, 64 * 1024)
        .found()
        .is_some_and(|b| String::from_utf8_lossy(&b).lines().any(|l| std::path::Path::new(l.trim()) == shell))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    #[test]
    fn os_release_id_is_unquoted() {
        assert_eq!(parse_os_release_id("NAME=\"Arch Linux\"\nID=arch\n").as_deref(), Some("arch"));
        assert_eq!(parse_os_release_id("ID=\"fedora\"\nVERSION_ID=43\n").as_deref(), Some("fedora"));
        assert_eq!(parse_os_release_id("ID_LIKE=arch\n"), None);
    }

    #[test]
    fn os_release_is_read_from_etc() {
        let s = Sandbox::new();
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        assert_eq!(os_id(&s.sys), "unknown");
        s.put(&s.etc().join("os-release"), "ID=arch\n");
        assert!(is_arch(&s.sys));
    }

    #[test]
    fn distro_follows_os_release() {
        let s = Sandbox::new();
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        assert_eq!(distro(&s.sys), None);
        for (id, want) in [("arch", Some(Distro::Arch)), ("fedora", Some(Distro::Fedora)), ("debian", None)] {
            s.put(&s.etc().join("os-release"), &format!("ID={id}\n"));
            assert_eq!(distro(&s.sys), want, "{id}");
        }
    }

    #[test]
    fn login_shell_is_the_seventh_field() {
        let s = Sandbox::new();
        s.fake.on("getent passwd", FakeRunner::stdout(0, "me:x:1000:1000::/home/me:/usr/bin/bash\n"));
        assert_eq!(login_shell(&s.sys), Some(PathBuf::from("/usr/bin/bash")));
        s.put(&s.etc().join("shells"), "/bin/sh\n/usr/bin/zsh\n");
        assert!(is_listed_shell(&s.sys, std::path::Path::new("/usr/bin/zsh")));
        assert!(!is_listed_shell(&s.sys, std::path::Path::new("/usr/bin/fish")));
    }
}
