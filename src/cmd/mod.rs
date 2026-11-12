//! One module per command. Commands compose: they plan ops with the domain
//! modules and run them in transactions; they never touch the system
//! themselves.

pub mod assets;
pub mod bootstrap;
pub mod desktop;
pub mod diff;
pub mod display;
pub mod doctor;
pub mod hardware;
pub mod link;
pub mod meta;
pub mod module;
pub mod preset;
pub mod repo;
pub mod scheme;
pub mod selfupdate;
pub mod setup;
pub mod shell;
pub mod steps;
pub mod sync;
pub mod system;
pub mod theme;
pub mod txn;
pub mod update;
pub mod wallpaper;

use std::process::ExitCode;

use anyhow::Result;

use crate::cli::{Cli, Command};
use crate::context::Ctx;

pub fn run(cli: Cli, ctx: &Ctx) -> Result<ExitCode> {
    if cli.command.needs_compatible_repo() {
        crate::compat::require(&ctx.sys)?;
    }
    match cli.command {
        Command::Root => meta::root(ctx),
        Command::Update => update::update(ctx),
        Command::Bootstrap { from, only } => bootstrap::bootstrap(ctx, &bootstrap::Options { from, only }),
        Command::Setup { modules, preset, shell, from, only } => {
            setup::setup(ctx, &setup::Options { modules, preset, shell, from, only })
        }
        Command::Cd => meta::cd(),
        Command::Completions { shell } => meta::completions(shell),
        Command::Link { packages } => link::link(ctx, packages),
        Command::Unlink { packages, all } => link::unlink(ctx, packages, all),
        Command::Module { cmd } => module::run(ctx, cmd),
        Command::Sync { target, modules } => sync::run(ctx, target, modules),
        Command::Assets { cmd } => assets::run(ctx, cmd),
        Command::Shell { cmd } => shell::run(ctx, cmd),
        Command::System => system::system(ctx),
        Command::Hardware => hardware::hardware(ctx),
        Command::Display { cmd } => display::run(ctx, cmd),
        Command::Desktop { cmd } => desktop::run(ctx, cmd),
        Command::Snapshot { cmd } => system::snapshot(ctx, &cmd),
        Command::Theme { cmd } => theme::run(ctx, cmd),
        Command::Preset { cmd } => preset::run(ctx, cmd),
        Command::Scheme { cmd } => scheme::run(ctx, cmd),
        Command::Wallpaper { cmd } => wallpaper::run(ctx, cmd),
        Command::Emit { app, stdout, stdin } => theme::emit(ctx, &app, stdout, stdin),
        Command::Diff { json } => diff::diff(ctx, json),
        Command::Doctor { json } => doctor::doctor(ctx, json),
        Command::Repo(c) => repo::run(ctx, c),
        Command::SelfCmd(c) => meta::self_cmd(ctx, &c),
        Command::Txn(c) => txn::run(ctx, c),
        Command::Heal => txn::heal(ctx),
        Command::History { json } => txn::list(ctx, json),
    }
}
