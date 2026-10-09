//! Confined locations.
//!
//! A [`Loc`] is a root and a path relative to it. It can only be built by
//! [`Loc::new`], which refuses anything that could leave the root or be read
//! two ways: an absolute path, `.` or `..`, an empty component (`a//b`), a
//! trailing `/`, NUL, or a name that is not UTF-8. The trailing slash is
//! refused on top of cap-std's own confinement: it is the shape of
//! GHSA-hp8f-xmx4-4qrg, which made the fallback resolver follow symlinks.

use std::fmt;
use std::path::Path;

use serde::{Deserialize, Serialize};

/// The directories othala may touch. Each is opened once as a cap-std `Dir`;
/// nothing below it can resolve outside it.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Root {
    /// `$HOME`: links, `~/.local/bin`, application configuration.
    Home,
    /// The config checkout, `$OTHALA_ROOT`. Read-only to everything but git.
    Repo,
    /// The shell checkout, `$OTHALA_SHELL_ROOT`. Read-only to everything but git.
    Shell,
    /// `$XDG_STATE_HOME/othala`, mode 0700.
    State,
    /// `$XDG_CACHE_HOME/othala`.
    Cache,
    /// `$XDG_CONFIG_HOME/othala`: `local.toml`.
    Config,
    /// `$XDG_DATA_HOME/othala`: wallpapers.
    Data,
    /// `/etc`, read-only: writes go through `sudo install`.
    Etc,
}

impl Root {
    pub fn label(self) -> &'static str {
        match self {
            Self::Home => "home",
            Self::Repo => "repo",
            Self::Shell => "shell",
            Self::State => "state",
            Self::Cache => "cache",
            Self::Config => "config",
            Self::Data => "data",
            Self::Etc => "etc",
        }
    }
}

#[derive(Debug, thiserror::Error, PartialEq, Eq)]
pub enum PathError {
    #[error("{0:?} is absolute; expected a path relative to its root")]
    Absolute(String),
    #[error("{0:?} contains '.' or '..'")]
    Dots(String),
    #[error("{0:?} has an empty component or a trailing '/'")]
    Empty(String),
    #[error("{0:?} contains NUL")]
    Nul(String),
    #[error("path is not valid UTF-8: {0}")]
    NotUtf8(String),
    #[error("{path} is not under {root}")]
    Outside { path: String, root: String },
}

/// A path confined to a [`Root`].
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(try_from = "RawLoc", into = "RawLoc")]
pub struct Loc {
    root: Root,
    /// Components joined by `/`; empty for the root itself.
    rel: String,
}

#[derive(Serialize, Deserialize)]
struct RawLoc {
    root: Root,
    rel: String,
}

impl TryFrom<RawLoc> for Loc {
    type Error = PathError;
    fn try_from(r: RawLoc) -> Result<Self, PathError> {
        Loc::new(r.root, &r.rel)
    }
}

impl From<Loc> for RawLoc {
    fn from(l: Loc) -> Self {
        RawLoc { root: l.root, rel: l.rel }
    }
}

pub fn check_rel(rel: &str) -> Result<(), PathError> {
    if rel.is_empty() {
        return Ok(());
    }
    if rel.contains('\0') {
        return Err(PathError::Nul(rel.to_owned()));
    }
    if rel.starts_with('/') {
        return Err(PathError::Absolute(rel.to_owned()));
    }
    for part in rel.split('/') {
        match part {
            "" => return Err(PathError::Empty(rel.to_owned())),
            "." | ".." => return Err(PathError::Dots(rel.to_owned())),
            _ => {}
        }
    }
    Ok(())
}

impl Loc {
    pub fn new(root: Root, rel: &str) -> Result<Self, PathError> {
        check_rel(rel)?;
        Ok(Self { root, rel: rel.to_owned() })
    }

    /// The root itself.
    pub fn root_of(root: Root) -> Self {
        Self { root, rel: String::new() }
    }

    /// A path relative to a root, from a `Path`.
    pub fn from_path(root: Root, rel: &Path) -> Result<Self, PathError> {
        let s = rel.to_str().ok_or_else(|| PathError::NotUtf8(rel.display().to_string()))?;
        Self::new(root, s)
    }

    /// `abs` as a location under `root`, which lives at `root_path`.
    pub fn under(root: Root, root_path: &Path, abs: &Path) -> Result<Self, PathError> {
        let rel = abs.strip_prefix(root_path).map_err(|_| PathError::Outside {
            path: abs.display().to_string(),
            root: root_path.display().to_string(),
        })?;
        Self::from_path(root, rel)
    }

    pub fn join(&self, rel: &str) -> Result<Self, PathError> {
        check_rel(rel)?;
        if rel.is_empty() {
            return Ok(self.clone());
        }
        if self.rel.is_empty() {
            return Ok(Self { root: self.root, rel: rel.to_owned() });
        }
        Ok(Self { root: self.root, rel: format!("{}/{rel}", self.rel) })
    }

    pub fn root(&self) -> Root {
        self.root
    }

    /// The path relative to the root; `.` for the root itself.
    pub fn rel(&self) -> &Path {
        if self.rel.is_empty() { Path::new(".") } else { Path::new(&self.rel) }
    }

    pub fn rel_str(&self) -> &str {
        &self.rel
    }

    pub fn is_root(&self) -> bool {
        self.rel.is_empty()
    }

    pub fn parent(&self) -> Option<Self> {
        if self.rel.is_empty() {
            return None;
        }
        Some(match self.rel.rsplit_once('/') {
            Some((p, _)) => Self { root: self.root, rel: p.to_owned() },
            None => Self::root_of(self.root),
        })
    }

    pub fn file_name(&self) -> Option<&str> {
        if self.rel.is_empty() { None } else { self.rel.rsplit('/').next() }
    }

    /// A sibling with another file name: `foo` → `.foo.othala-tmp`.
    pub fn with_file_name(&self, name: &str) -> Result<Self, PathError> {
        match self.parent() {
            Some(p) => p.join(name),
            None => Err(PathError::Empty(name.to_owned())),
        }
    }

    pub fn components(&self) -> impl Iterator<Item = &str> {
        self.rel.split('/').filter(|s| !s.is_empty())
    }

    pub fn starts_with(&self, other: &Loc) -> bool {
        self.root == other.root
            && (other.rel.is_empty()
                || self.rel == other.rel
                || self.rel.strip_prefix(&other.rel).is_some_and(|r| r.starts_with('/')))
    }
}

impl fmt::Display for Loc {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}:{}", self.root.label(), if self.rel.is_empty() { "." } else { &self.rel })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn refuses_escapes() {
        for bad in ["/etc", "..", "a/../b", "./a", "a//b", "a/", "a\0b", "a/."] {
            assert!(Loc::new(Root::Home, bad).is_err(), "{bad:?}");
        }
    }

    #[test]
    fn accepts_plain_paths() {
        let l = Loc::new(Root::Home, ".config/foot/foot.ini").unwrap();
        assert_eq!(l.file_name(), Some("foot.ini"));
        assert_eq!(l.parent().unwrap().rel_str(), ".config/foot");
        assert!(l.starts_with(&Loc::new(Root::Home, ".config").unwrap()));
        assert!(!l.starts_with(&Loc::new(Root::Home, ".conf").unwrap()));
        assert!(Loc::new(Root::Home, "").unwrap().is_root());
    }

    #[test]
    fn join_is_checked() {
        let l = Loc::root_of(Root::State);
        assert!(l.join("../x").is_err());
        assert_eq!(l.join("txn/1").unwrap().rel_str(), "txn/1");
    }

    #[test]
    fn deserialise_is_checked() {
        let bad = r#"{"root":"home","rel":"../x"}"#;
        assert!(serde_json::from_str::<Loc>(bad).is_err());
    }
}
