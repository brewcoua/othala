//! Whether this binary and this checkout belong together.
//!
//! The binary updates from releases and the checkout from git, so either
//! can be ahead of the other. `othala.toml` at the root of the checkout says
//! which binaries it needs (`cli`, a semver requirement) and which layout
//! its data has (`schema`); a binary knows the one schema it reads.

use anyhow::{Context, Result};
use serde::Deserialize;

use crate::error::hinted;
use crate::sys::{Loc, Root, Sys};

/// The data layout this binary reads. Raise it with a change to the
/// checkout's formats that an older binary would misread.
pub const SCHEMA: u32 = 1;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Manifest {
    pub cli: semver::VersionReq,
    pub schema: u32,
}

pub fn loc() -> Result<Loc> {
    Ok(Loc::new(Root::Repo, "othala.toml")?)
}

/// The checkout's `othala.toml`, or `None` for a checkout from before it.
pub fn read(sys: &Sys) -> Result<Option<Manifest>> {
    let loc = loc()?;
    let Some(text) = sys.fs.read_string(&loc)? else { return Ok(None) };
    toml_edit::de::from_str(&text).map(Some).with_context(|| format!("reading {}", sys.show(&loc)))
}

/// What is wrong, with the command that fixes it.
#[derive(Debug, PartialEq, Eq)]
pub enum Mismatch {
    /// This binary is older than the checkout needs.
    CliTooOld { need: String },
    /// The checkout's data is older than this binary reads.
    RepoTooOld { schema: u32 },
}

impl Mismatch {
    pub fn message(&self) -> String {
        match self {
            Self::CliTooOld { need } => format!("the checkout needs othala {need}; this is {VERSION}"),
            Self::RepoTooOld { schema } => {
                format!("the checkout is at schema {schema}, and othala {VERSION} reads schema {SCHEMA}")
            }
        }
    }

    pub fn hint(&self) -> &'static str {
        match self {
            Self::CliTooOld { .. } => "run othala self update",
            Self::RepoTooOld { .. } => "run othala repo pull",
        }
    }
}

pub fn check_manifest(m: &Manifest) -> Option<Mismatch> {
    let ours = semver::Version::parse(VERSION).ok()?;
    if !m.cli.matches(&ours) || m.schema > SCHEMA {
        return Some(Mismatch::CliTooOld { need: m.cli.to_string() });
    }
    if m.schema < SCHEMA {
        return Some(Mismatch::RepoTooOld { schema: m.schema });
    }
    None
}

/// Refuse to act on a checkout this binary does not understand. A checkout
/// with no `othala.toml` predates the check and is taken as it is.
pub fn require(sys: &Sys) -> Result<()> {
    let Some(m) = read(sys)? else {
        tracing::debug!("no othala.toml in the checkout; not checking compatibility");
        return Ok(());
    };
    match check_manifest(&m) {
        None => Ok(()),
        Some(mm) => Err(hinted(mm.message(), mm.hint())),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Sandbox;

    fn manifest(cli: &str, schema: u32) -> Manifest {
        Manifest { cli: semver::VersionReq::parse(cli).unwrap(), schema }
    }

    #[test]
    fn mismatches_name_the_side_to_update() {
        assert_eq!(check_manifest(&manifest(&format!(">={VERSION}"), SCHEMA)), None);
        assert!(matches!(check_manifest(&manifest(">=999.0.0", SCHEMA)), Some(Mismatch::CliTooOld { .. })));
        assert!(matches!(check_manifest(&manifest(">=0.0.1", SCHEMA + 1)), Some(Mismatch::CliTooOld { .. })));
        if SCHEMA > 0 {
            assert_eq!(
                check_manifest(&manifest(">=0.0.1", SCHEMA - 1)),
                Some(Mismatch::RepoTooOld { schema: SCHEMA - 1 })
            );
        }
    }

    #[test]
    fn a_missing_manifest_is_accepted_and_a_broken_one_is_not() {
        let s = Sandbox::new();
        require(&s.sys).unwrap();
        s.put(&s.repo().join("othala.toml"), "cli = \">=999\"\nschema = 1\n");
        let e = require(&s.sys).unwrap_err();
        assert_eq!(crate::error::find_hint(&e).as_deref(), Some("run othala self update"));
        s.put(&s.repo().join("othala.toml"), "cli = 3\n");
        assert!(require(&s.sys).is_err());
    }

    #[test]
    fn the_checkouts_own_manifest_accepts_this_binary() {
        let s = Sandbox::new();
        s.from_checkout("othala.toml");
        require(&s.sys).unwrap();
    }
}
