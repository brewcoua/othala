//! One module per command. Commands compose: they plan ops with the domain
//! modules and run them in transactions; they never touch the system
//! themselves.

pub mod link;
pub mod meta;
pub mod txn;

use std::process::ExitCode;

use anyhow::Result;

use crate::cli::{Cli, Command};
use crate::context::Ctx;

pub fn run(cli: Cli, ctx: &Ctx) -> Result<ExitCode> {
    match cli.command {
        Command::Root => meta::root(ctx),
        Command::Cd => meta::cd(),
        Command::Completions { shell } => meta::completions(shell),
        Command::Link { packages } => link::link(ctx, packages),
        Command::Unlink { packages, all } => link::unlink(ctx, packages, all),
        Command::Diff { json } => link::diff(ctx, json),
        Command::SelfCmd(c) => meta::self_cmd(&c),
        Command::Txn(c) => txn::run(ctx, c),
        Command::History { json } => txn::list(ctx, json),
    }
}
