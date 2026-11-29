//! Parse, set up logging, run, and turn the outcome into an exit status:
//! 0 ok, 1 error, 2 usage.

use std::process::ExitCode;

use clap::Parser;
use othala::cli::Cli;
use othala::context::Ctx;
use othala::error::{exit_code, find_hint, render};
use othala::paths::Paths;
use othala::ui::{Caps, Mark};
use othala::{cmd, status, txn, ui};

fn main() -> ExitCode {
    let cli = match Cli::try_parse() {
        Ok(c) => c,
        Err(e) => {
            // Help and version go to stdout and exit 0; mistakes exit 2.
            let _ = e.print();
            return ExitCode::from(u8::try_from(e.exit_code()).unwrap_or(2));
        }
    };
    let caps = Caps::detect(cli.global.color);
    let paths = match Paths::from_env() {
        Ok(p) => p,
        Err(e) => {
            ui::log::init(caps, 0, std::path::Path::new("/"));
            return fail(&e);
        }
    };
    ui::log::init(caps, cli.global.verbosity(), &paths.home);

    if othala::sys::Sys::is_root_user() && !cli.command.allowed_as_root() {
        return fail(&othala::error::hinted(
            "othala does not run as root; it asks for sudo when it needs it",
            "run it as your own user",
        ));
    }
    if let Err(e) = txn::install_interrupt_handler() {
        tracing::debug!("no Ctrl-C handler: {e}");
    }

    let command = std::iter::once("othala".to_owned()).chain(std::env::args().skip(1)).collect::<Vec<_>>().join(" ");
    let ctx = Ctx::new(paths, &cli.global, caps, command);
    match cmd::run(cli, &ctx) {
        Ok(code) => code,
        Err(e) => fail(&e),
    }
}

/// Print an error as `error: …` with its hint under it, and pick the status.
fn fail(e: &anyhow::Error) -> ExitCode {
    tracing::error!("{}", render(e));
    if let Some(h) = find_hint(e) {
        status!(Mark::Hint, "{h}");
    }
    ExitCode::from(exit_code(e))
}
