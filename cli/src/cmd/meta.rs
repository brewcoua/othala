//! Commands about othala itself.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;
use clap::CommandFactory;
use clap_complete::Shell;

use crate::cli::{Cli, SelfCmd};
use crate::context::Ctx;
use crate::error::hinted;

pub fn root(ctx: &Ctx) -> Result<ExitCode> {
    writeln!(std::io::stdout(), "{}", ctx.sys.paths.root.display())?;
    Ok(ExitCode::SUCCESS)
}

/// Only reached when the zsh function in 40-alias.zsh is not loaded: a
/// program cannot change the directory of the shell that started it.
pub fn cd() -> Result<ExitCode> {
    Err(hinted(
        "othala cd changes directory through a zsh function this shell does not have",
        "use cd \"$(othala root)\"",
    ))
}

pub fn completions(shell: Shell) -> Result<ExitCode> {
    clap_complete::generate(shell, &mut Cli::command(), "othala", &mut std::io::stdout());
    Ok(ExitCode::SUCCESS)
}

pub fn self_cmd(ctx: &Ctx, c: &SelfCmd) -> Result<ExitCode> {
    match c {
        SelfCmd::Update { check, to, json } => super::selfupdate::run(ctx, *check, to.as_deref(), *json),
        SelfCmd::Version => {
            writeln!(std::io::stdout(), "othala {}", env!("CARGO_PKG_VERSION"))?;
            Ok(ExitCode::SUCCESS)
        }
    }
}
