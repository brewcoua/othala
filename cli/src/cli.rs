//! The command line.
//!
//! Global options are accepted anywhere, as the bash accepted them after the
//! command (`othala link --dry-run`). `snapshot` is the exception: everything
//! after its first argument is the wrapped command, untouched, so
//! `othala snapshot make -n` passes `-n` to make.

use clap::{Args, Parser, Subcommand};
use clap_complete::Shell;

use crate::names::PackageName;
use crate::ui::ColorChoice;

#[derive(Debug, Parser)]
#[command(
    name = "othala",
    version,
    about = "Dotfiles, configuration and looks for Arch + Hyprland.",
    propagate_version = true,
    disable_help_subcommand = false,
    after_help = "Environment: OTHALA_ROOT (the checkout), OTHALA_COLOR, OTHALA_LOG (log filter), NO_COLOR."
)]
pub struct Cli {
    #[command(flatten)]
    pub global: Global,
    #[command(subcommand)]
    pub command: Command,
}

#[derive(Debug, Args)]
#[allow(clippy::struct_excessive_bools)] // flags, one per option
pub struct Global {
    /// Describe what would change, change nothing.
    #[arg(short = 'n', long, global = true)]
    pub dry_run: bool,
    /// Say more; twice for everything.
    #[arg(short, long, global = true, action = clap::ArgAction::Count, conflicts_with = "quiet")]
    pub verbose: u8,
    /// Only warnings and errors.
    #[arg(short, long, global = true)]
    pub quiet: bool,
    /// When to use colour.
    #[arg(long, global = true, value_enum, env = "OTHALA_COLOR", default_value = "auto")]
    pub color: ColorChoice,
    /// Answer yes to confirmations.
    #[arg(short = 'y', long, global = true)]
    pub yes: bool,
    /// Never prompt; take defaults, and refuse what needs a confirmation.
    #[arg(long, global = true, env = "OTHALA_NO_INPUT")]
    pub no_input: bool,
}

impl Global {
    pub fn verbosity(&self) -> i8 {
        if self.quiet { -1 } else { i8::try_from(self.verbose).unwrap_or(i8::MAX) }
    }
}

#[derive(Debug, Subcommand)]
pub enum Command {
    /// Print the checkout's path.
    Root,
    /// cd into the checkout (a zsh function; elsewhere, cd "$(othala root)").
    Cd,
    /// Print shell completions.
    Completions {
        #[arg(value_enum)]
        shell: Shell,
    },
    /// Link stow packages into $HOME, backing up whatever is in the way.
    /// With no package, every one in stow/.
    Link { packages: Vec<PackageName> },
    /// Remove packages' links.
    Unlink {
        packages: Vec<PackageName>,
        /// Every package in stow/.
        #[arg(long, conflicts_with = "packages")]
        all: bool,
    },
    /// What othala would change, without changing it (links, for now).
    Diff {
        #[arg(long)]
        json: bool,
    },
    /// The othala binary itself.
    #[command(name = "self", subcommand)]
    SelfCmd(SelfCmd),
    /// Transactions: what othala changed, and undoing it.
    #[command(subcommand)]
    Txn(TxnCmd),
    /// The latest transactions (txn list).
    History {
        #[arg(long)]
        json: bool,
    },
}

#[derive(Debug, Subcommand)]
pub enum SelfCmd {
    /// Print the version.
    Version,
}

#[derive(Debug, Subcommand)]
pub enum TxnCmd {
    /// The latest transactions, newest last.
    List {
        #[arg(long)]
        json: bool,
    },
    /// Every change a transaction made.
    Show {
        id: String,
        #[arg(long)]
        json: bool,
    },
    /// Undo a transaction: an unfinished one, or the latest.
    Rollback { id: String },
}

impl Command {
    /// Commands that run as root: they only print.
    pub fn allowed_as_root(&self) -> bool {
        matches!(self, Self::Root | Self::Cd | Self::Completions { .. } | Self::SelfCmd(SelfCmd::Version))
    }
}

#[cfg(test)]
mod tests {
    use clap::CommandFactory;

    use super::*;

    #[test]
    fn the_tree_is_consistent() {
        Cli::command().debug_assert();
    }

    #[test]
    fn global_options_come_after_the_command_too() {
        let c = Cli::try_parse_from(["othala", "txn", "list", "-n", "--no-input"]).unwrap_or_else(|e| panic!("{e}"));
        assert!(c.global.dry_run && c.global.no_input);
    }
}
