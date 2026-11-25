//! othala: dotfiles, configuration and themes for Arch + Hyprland.
//!
//! `main.rs` only parses arguments and maps the result to an exit code; the
//! rest lives here so tests can drive it.
#![forbid(unsafe_code)]

pub mod assets;
pub mod cli;
pub mod cmd;
pub mod compat;
pub mod context;
pub mod desktop;
pub mod doctor;
pub mod emit;
pub mod error;
pub mod hardware;
pub mod kconfig;
pub mod link;
pub mod merge;
pub mod module;
pub mod names;
pub mod paths;
pub mod pkg;
pub mod platform;
pub mod recipe;
pub mod release;
pub mod repo;
pub mod selfupdate;
pub mod shell;
pub mod snapshot;
pub mod sys;
pub mod system;
#[cfg(test)]
pub mod testing;
pub mod theme;
pub mod txn;
pub mod ui;
