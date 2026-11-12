//! The only module that touches the operating system.
//!
//! `clippy.toml` bans `std::fs`, `std::process::Command` and friends
//! everywhere else; the files here opt out with an `#[allow]`. Domain code
//! plans [`crate::txn::Op`]s, and ops call into here. What this layer adds
//! over the standard library, once, for every caller:
//!
//! - paths confined to a root by construction ([`path::Loc`]) and resolved
//!   beneath a capability handle ([`fs::Fs`]);
//! - atomic writes with explicit modes;
//! - programs run from an argv with an allowlisted environment, capped
//!   output, optional timeouts and typed privilege ([`proc`]);
//! - archives unpacked entry by entry, refusing paths and links that leave the
//!   directory ([`archive`]);
//! - https-only downloads with a size cap and a streamed hash ([`net`]);
//! - a lock so two othalas never interleave ([`lock`]).

pub mod archive;
pub mod fs;
pub mod lock;
pub mod net;
pub mod path;
pub mod proc;

use std::sync::Arc;

pub use fs::{Ambient, Fs, Kind, Meta, Mtime};
pub use path::{Loc, Root};
pub use proc::{Cmd, Runner};

use crate::paths::Paths;

/// Everything an op needs to act on the machine.
pub struct Sys {
    pub paths: Paths,
    pub fs: Fs,
    pub run: Arc<dyn Runner>,
}

impl Sys {
    pub fn new(paths: Paths, run: Arc<dyn Runner>) -> Self {
        Self { fs: Fs::from_paths(&paths), paths, run }
    }

    /// A location from an absolute path, or an error naming it.
    pub fn locate(&self, abs: &std::path::Path) -> anyhow::Result<Loc> {
        self.fs
            .locate(abs)
            .ok_or_else(|| anyhow::anyhow!("{} is outside every directory othala manages", abs.display()))
    }

    /// An absolute path for messages, with `~` for the home directory.
    pub fn show(&self, loc: &Loc) -> String {
        self.paths.tilde(&self.fs.abs(loc))
    }

    pub fn is_root_user() -> bool {
        rustix::process::getuid().is_root()
    }
}
