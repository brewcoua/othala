//! Validated identifiers.
//!
//! Every name that ends up in a path — a preset, a scheme, a shell backend, a
//! package set, a wallpaper, a stow package, an emitter — comes from the
//! command line, `local.toml` or a manifest in the repository, and must match
//! `^[a-z0-9][a-z0-9_-]{0,63}$` before it is used. No slash and no dot: a
//! name can never walk out of the directory it names something in.

use std::fmt;
use std::str::FromStr;

use serde::{Deserialize, Serialize};

#[derive(Debug, thiserror::Error, PartialEq, Eq)]
#[error("invalid {kind} name {name:?}: use lowercase letters, digits, '-' and '_', starting with a letter or digit")]
pub struct NameError {
    pub kind: &'static str,
    pub name: String,
}

/// Whether `s` is an acceptable name.
pub fn is_valid(s: &str) -> bool {
    let b = s.as_bytes();
    if b.is_empty() || b.len() > 64 {
        return false;
    }
    if !(b[0].is_ascii_lowercase() || b[0].is_ascii_digit()) {
        return false;
    }
    b.iter().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || matches!(c, b'-' | b'_'))
}

macro_rules! name_type {
    ($(#[$doc:meta])* $name:ident, $kind:literal) => {
        $(#[$doc])*
        #[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
        #[serde(try_from = "String", into = "String")]
        pub struct $name(String);

        impl $name {
            pub fn as_str(&self) -> &str {
                &self.0
            }
        }

        impl TryFrom<String> for $name {
            type Error = NameError;
            fn try_from(s: String) -> Result<Self, NameError> {
                if is_valid(&s) { Ok(Self(s)) } else { Err(NameError { kind: $kind, name: s }) }
            }
        }

        impl TryFrom<&str> for $name {
            type Error = NameError;
            fn try_from(s: &str) -> Result<Self, NameError> {
                Self::try_from(s.to_owned())
            }
        }

        impl FromStr for $name {
            type Err = NameError;
            fn from_str(s: &str) -> Result<Self, NameError> {
                Self::try_from(s)
            }
        }

        impl From<$name> for String {
            fn from(n: $name) -> String {
                n.0
            }
        }

        impl AsRef<str> for $name {
            fn as_ref(&self) -> &str {
                &self.0
            }
        }

        impl fmt::Display for $name {
            fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                f.write_str(&self.0)
            }
        }
    };
}

name_type!(/// A colour scheme under `schemes/`.
    SchemeName, "scheme");
name_type!(/// A shell backend under `shells/`.
    BackendName, "shell backend");
name_type!(/// A package set under `packages/`.
    SetName, "package set");
name_type!(/// A wallpaper id in `assets/wallpapers.json`.
    WallpaperId, "wallpaper");
name_type!(/// A stow package under `stow/`.
    PackageName, "stow package");
name_type!(/// An emitter under `emit/`.
    EmitterName, "emitter");
name_type!(/// A module under `modules/<layer>/`.
    ModuleName, "module");
name_type!(/// A preset: shipped under `presets/`, or a user's under `~/.config/othala/presets/`.
    PresetName, "preset");

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_ordinary_names() {
        for s in ["astral", "catppuccin-mocha", "a", "tokyo_night", "0x"] {
            assert!(is_valid(s), "{s}");
        }
    }

    #[test]
    fn rejects_anything_path_like() {
        for s in ["", ".", "..", "a/b", "../x", ".hidden", "-x", "A", "a b", "a.b", "é", &"a".repeat(65)] {
            assert!(!is_valid(s), "{s:?}");
        }
    }

    #[test]
    fn deserialises_through_validation() {
        let ok: PresetName = serde_json::from_str("\"astral\"").unwrap();
        assert_eq!(ok.as_str(), "astral");
        assert!(serde_json::from_str::<PresetName>("\"../etc\"").is_err());
    }
}
