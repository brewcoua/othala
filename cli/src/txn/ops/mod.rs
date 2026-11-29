//! The ops, one module per area.

pub mod bin;
pub mod exec;
#[cfg(test)]
pub mod fault;
pub mod fs;
pub mod git;
pub mod guard;
pub mod net;
pub mod pkg;
pub mod recipe;
pub mod release;
pub mod reload;
pub mod system;
