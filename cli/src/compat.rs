//! Whether this binary and the checkouts belong together.
//!
//! The binary updates from releases and the checkouts from git, so either
//! can be ahead of the other. `othala.toml` at the root of each checkout
//! (config and shell) says which binaries it needs (`cli`, a semver
//! requirement) and which layout its data has (`schema`); a binary knows the
//! one schema it reads for each kind of checkout.

use anyhow::{Context, Result};
use serde::Deserialize;

use crate::error::hinted;
use crate::repo::Checkout;
use crate::sys::{Loc, Sys};

/// The layouts this binary reads, one per kind of checkout. Raise one with a
/// change to that checkout's formats that an older binary would misread.
pub const CONFIG_SCHEMA: u32 = 2;
pub const SHELL_SCHEMA: u32 = 1;

fn schema(c: Checkout) -> u32 {
    match c {
        Checkout::Config => CONFIG_SCHEMA,
        Checkout::Shell => SHELL_SCHEMA,
    }
}

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Manifest {
    pub cli: semver::VersionReq,
    pub schema: u32,
}

pub fn loc(c: Checkout) -> Result<Loc> {
    Ok(Loc::new(c.root(), "othala.toml")?)
}

/// The checkout's `othala.toml`, or `None` for a checkout from before it.
pub fn read(sys: &Sys, c: Checkout) -> Result<Option<Manifest>> {
    let loc = loc(c)?;
    let Some(text) = sys.fs.read_string(&loc)? else { return Ok(None) };
    toml_edit::de::from_str(&text).map(Some).with_context(|| format!("reading {}", sys.show(&loc)))
}

/// What is wrong, with the command that fixes it.
#[derive(Debug, PartialEq, Eq)]
pub enum Mismatch {
    /// This binary is older than the checkout needs.
    CliTooOld { checkout: Checkout, need: String },
    /// The checkout's data is older than this binary reads.
    RepoTooOld { checkout: Checkout, schema: u32 },
}

impl Mismatch {
    pub fn message(&self) -> String {
        match self {
            Self::CliTooOld { checkout, need } => {
                format!("the {} checkout needs othala {need}; this is {VERSION}", checkout.label())
            }
            Self::RepoTooOld { checkout, schema: found } => format!(
                "the {} checkout is at schema {found}, and othala {VERSION} reads schema {}",
                checkout.label(),
                schema(*checkout)
            ),
        }
    }

    pub fn hint(&self) -> &'static str {
        match self {
            Self::CliTooOld { .. } => "run othala self update",
            Self::RepoTooOld { .. } => "run othala repo pull",
        }
    }
}

pub fn check_manifest(c: Checkout, m: &Manifest) -> Option<Mismatch> {
    let ours = semver::Version::parse(VERSION).ok()?;
    if !m.cli.matches(&ours) || m.schema > schema(c) {
        return Some(Mismatch::CliTooOld { checkout: c, need: m.cli.to_string() });
    }
    if m.schema < schema(c) {
        return Some(Mismatch::RepoTooOld { checkout: c, schema: m.schema });
    }
    None
}

/// Refuse to act on a checkout this binary does not understand. A checkout
/// with no `othala.toml` predates the check and is taken as it is.
pub fn require(sys: &Sys) -> Result<()> {
    for c in Checkout::all(&sys.paths) {
        let Some(m) = read(sys, c)? else {
            tracing::debug!("no othala.toml in the {} checkout; not checking compatibility", c.label());
            continue;
        };
        if let Some(mm) = check_manifest(c, &m) {
            return Err(hinted(mm.message(), mm.hint()));
        }
    }
    Ok(())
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
        for c in [Checkout::Config, Checkout::Shell] {
            let schema = schema(c);
            assert_eq!(check_manifest(c, &manifest(&format!(">={VERSION}"), schema)), None);
            assert!(matches!(check_manifest(c, &manifest(">=999.0.0", schema)), Some(Mismatch::CliTooOld { .. })));
            assert!(matches!(check_manifest(c, &manifest(">=0.0.1", schema + 1)), Some(Mismatch::CliTooOld { .. })));
            assert_eq!(
                check_manifest(c, &manifest(">=0.0.1", schema - 1)),
                Some(Mismatch::RepoTooOld { checkout: c, schema: schema - 1 })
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
    fn the_shell_checkout_is_checked_on_its_own() {
        let s = Sandbox::new();
        s.put(&s.repo().join("othala.toml"), &format!("cli = \">=0.0.1\"\nschema = {CONFIG_SCHEMA}\n"));
        require(&s.sys).unwrap();
        s.put(&s.shell().join("othala.toml"), &format!("cli = \">=0.0.1\"\nschema = {}\n", SHELL_SCHEMA + 1));
        let e = require(&s.sys).unwrap_err();
        assert!(e.to_string().starts_with("the shell checkout needs"), "{e}");
        s.put(&s.shell().join("othala.toml"), &format!("cli = \">=0.0.1\"\nschema = {SHELL_SCHEMA}\n"));
        require(&s.sys).unwrap();
    }

    #[test]
    fn one_directory_for_both_is_checked_once() {
        let mut s = Sandbox::new();
        s.sys.paths.shell_root = s.sys.paths.root.clone();
        s.put(&s.repo().join("othala.toml"), &format!("cli = \">=0.0.1\"\nschema = {CONFIG_SCHEMA}\n"));
        require(&s.sys).unwrap();
    }

    #[test]
    fn the_checkouts_own_manifest_accepts_this_binary() {
        let s = Sandbox::new();
        s.from_checkout("othala.toml");
        require(&s.sys).unwrap();
    }
}
