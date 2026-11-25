//! The command line.
//!
//! Global options are accepted anywhere, as the bash accepted them after the
//! command (`othala link --dry-run`). `snapshot` is the exception: everything
//! after its first argument is the wrapped command, untouched, so
//! `othala snapshot make -n` passes `-n` to make.

use clap::{Args, Parser, Subcommand, ValueEnum};
use clap_complete::Shell;
use serde::{Deserialize, Serialize};

use std::ffi::OsString;
use std::path::PathBuf;

use crate::names::{BackendName, EmitterName, ModuleName, PresetName, SchemeName, WallpaperId};
use crate::ui::ColorChoice;

#[derive(Debug, Parser)]
#[command(
    name = "othala",
    version,
    about = "Dotfiles, configuration and themes for Arch + Hyprland.",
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
    /// Link modules' home/ into $HOME, backing up whatever is in the way.
    /// With no module, every enabled one.
    Link { packages: Vec<ModuleName> },
    /// Remove modules' links.
    Unlink {
        packages: Vec<ModuleName>,
        /// Every enabled module.
        #[arg(long, conflicts_with = "packages")]
        all: bool,
    },
    /// Modules: what this machine uses (default: list).
    #[command(alias = "mod")]
    Module {
        #[command(subcommand)]
        cmd: Option<ModuleCmd>,
    },
    /// Install what the modules declare, and the editor and tmux plugins.
    Sync {
        #[arg(value_enum, default_value = "all")]
        target: SyncTarget,
        /// With pkg: only these modules and what they require. Default: every
        /// enabled module and the active shell backend's packages.
        modules: Vec<ModuleName>,
    },
    /// Wallpapers and fonts (default: verify).
    Assets {
        #[command(subcommand)]
        cmd: Option<AssetsCmd>,
    },
    /// Shell backends (default: list).
    Shell {
        #[command(subcommand)]
        cmd: Option<ShellCmd>,
    },
    /// Take this machine from an installed othala to one ready for `setup`:
    /// the system layer. Run again, it resumes where the last run stopped.
    Bootstrap {
        /// Run from this step on.
        #[arg(long, value_enum, conflicts_with = "only")]
        from: Option<BootstrapStep>,
        /// Run only this step.
        #[arg(long, value_enum)]
        only: Option<BootstrapStep>,
    },
    /// Choose the modules this machine uses, install them, and set up the
    /// desktop they make. Run again, it resumes where the last run stopped.
    Setup {
        /// The modules to use, instead of a choice (default without a
        /// terminal: the enabled ones). What they require comes too.
        #[arg(long, value_delimiter = ',')]
        modules: Vec<ModuleName>,
        /// The preset to apply (default: local.toml's, or a choice).
        #[arg(long, env = "OTHALA_PRESET")]
        preset: Option<PresetName>,
        /// The shell backend (default: the active one, or the only one).
        #[arg(long, env = "OTHALA_SHELL_BACKEND")]
        shell: Option<BackendName>,
        /// Run from this step on.
        #[arg(long, value_enum, conflicts_with = "only")]
        from: Option<SetupStep>,
        /// Run only this step.
        #[arg(long, value_enum)]
        only: Option<SetupStep>,
    },
    /// The maintenance loop: othala itself, the checkout, packages, the
    /// hardware, links, the theme, system files, then doctor.
    Update,
    /// Copy the root-owned files under system/ into /etc and enable the
    /// system units.
    System,
    /// Detect this machine's CPU and GPU, and install what they need: the
    /// vendor's packages, the /etc drop-ins and the session environment.
    Hardware,
    /// Monitors: keep the layout Hyprland is running now.
    Display {
        #[command(subcommand)]
        cmd: DisplayCmd,
    },
    /// Keyboard, pointer, touchpad and idle timeouts, kept in local.toml
    /// (default: show).
    Desktop {
        #[command(subcommand)]
        cmd: Option<DesktopCmd>,
    },
    /// Run a command between a snapper pre/post pair; exits with its status.
    /// Global options go before `snapshot`: everything after is the command's.
    Snapshot {
        #[arg(trailing_var_arg = true, allow_hyphen_values = true, value_name = "COMMAND")]
        cmd: Vec<OsString>,
    },
    /// Wallpapers: add one from a URL, remove one, search them (default: list).
    Wallpaper {
        #[command(subcommand)]
        cmd: Option<WallpaperCmd>,
    },
    /// The current look: tweak it, set its wallpaper (default: show).
    Theme {
        #[command(subcommand)]
        cmd: Option<ThemeCmd>,
    },
    /// Presets: the looks that ship, and yours saved under a name (default: list).
    Preset {
        #[command(subcommand)]
        cmd: Option<PresetCmd>,
    },
    /// Colour schemes: the ones that ship, and your copies of them (default: list).
    Scheme {
        #[command(subcommand)]
        cmd: Option<SchemeCmd>,
    },
    /// Render one emitter against the current look.
    Emit {
        app: EmitterName,
        /// Print what it would write, and write nothing.
        #[arg(long)]
        stdout: bool,
        /// Render a state read from stdin, shaped like theme.json,
        /// instead of the current one. The shell previews a preset this way.
        #[arg(long, requires = "stdout")]
        stdin: bool,
    },
    /// What othala would change, without changing it: links and the theme's
    /// generated files.
    Diff {
        #[arg(long)]
        json: bool,
    },
    /// Check the machine against the checkout; change nothing. Fails on a
    /// problem; warnings do not count.
    Doctor {
        #[arg(long)]
        json: bool,
    },
    /// The checkout: fetch and fast-forward it, or say where it stands.
    #[command(subcommand)]
    Repo(RepoCmd),
    /// The othala binary itself.
    #[command(name = "self", subcommand)]
    SelfCmd(SelfCmd),
    /// Transactions: what othala changed, and undoing it.
    #[command(subcommand)]
    Txn(TxnCmd),
    /// Roll back every unfinished transaction, without asking.
    Heal,
    /// The latest transactions (txn list).
    History {
        #[arg(long)]
        json: bool,
    },
}

#[derive(Debug, Subcommand)]
pub enum ThemeCmd {
    /// The current look, resolved.
    Show {
        /// The state file as written.
        #[arg(long)]
        json: bool,
    },
    /// Apply the current look again, keeping a wallpaper set with `theme wallpaper`.
    Reapply,
    /// Apply the current look with another wallpaper, or with `--own` the preset's own again.
    Wallpaper {
        #[arg(required_unless_present = "own")]
        path: Option<PathBuf>,
        /// Only on this monitor, when the wallpaper mode is split.
        #[arg(long, value_name = "MONITOR")]
        screen: Option<String>,
        /// Drop the wallpaper set by hand for the base preset's own; the overrides stay.
        #[arg(long, conflicts_with_all = ["path", "screen"])]
        own: bool,
    },
    /// Set overrides in local.toml, then reapply: `theme set shape.radius 4`.
    Set {
        #[arg(required = true, num_args = 1.., allow_hyphen_values = true, value_name = "KEY VALUE")]
        pairs: Vec<String>,
    },
    /// Remove overrides from local.toml, then reapply.
    Unset {
        #[arg(required_unless_present = "all")]
        keys: Vec<String>,
        /// Every override.
        #[arg(long, conflicts_with = "keys")]
        all: bool,
    },
    /// Rebuild the catalogue, themes.json.
    Index,
    /// Check that presets, schemes and the wallpaper manifest agree.
    Check,
}

#[derive(Debug, Subcommand)]
pub enum PresetCmd {
    /// Every preset, shipped and yours; the active one is starred.
    List {
        #[arg(long)]
        json: bool,
    },
    /// Save the base preset, the overrides and the wallpapers as they are now.
    Save { name: PresetName },
    /// Apply a preset: a shipped one clears the overrides, one of yours brings back its own.
    Use { name: PresetName },
    /// Delete one of your presets.
    Rm { name: PresetName },
}

#[derive(Debug, Subcommand)]
pub enum SchemeCmd {
    /// Every scheme, shipped and yours; the one in use is starred.
    List {
        #[arg(long)]
        json: bool,
    },
    /// Copy a scheme, shipped or yours, to a new name of yours.
    Copy { src: SchemeName, new: SchemeName },
    /// Point roles of one of your schemes at a palette key or a #rrggbb,
    /// and apply it if it is the one in use: `scheme set mine primary '#ff0066'`.
    Set {
        name: SchemeName,
        #[arg(required = true, num_args = 2.., allow_hyphen_values = true, value_name = "ROLE VALUE")]
        pairs: Vec<String>,
    },
    /// Delete one of your schemes. Refuses the one in use.
    Rm { name: SchemeName },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, ValueEnum)]
pub enum SyncTarget {
    /// Packages only.
    #[value(alias = "pkgs", alias = "packages")]
    Pkg,
    /// Neovim and tmux plugins only.
    Plugins,
    /// Both.
    All,
}

#[derive(Debug, Subcommand)]
pub enum WallpaperCmd {
    /// Every wallpaper on this machine, with its colours and tags; words
    /// keep only those that match all of them: `wallpaper list orange dark`.
    List {
        words: Vec<String>,
        #[arg(long)]
        json: bool,
    },
    /// Download an image, record it in assets/wallpapers.json and install it.
    /// A wallhaven page (wallhaven.cc/w/<id>) brings its tags along.
    Add {
        url: String,
        /// The id to record it under (default: from the URL).
        #[arg(long)]
        id: Option<WallpaperId>,
    },
    /// Remove wallpapers from assets/wallpapers.json and from this machine.
    #[command(alias = "remove")]
    Rm {
        #[arg(required = true)]
        ids: Vec<WallpaperId>,
    },
    /// Fetch wallhaven's tags for wallpapers (default: every wallhaven one).
    Tag { ids: Vec<WallpaperId> },
}

#[derive(Debug, Subcommand)]
pub enum AssetsCmd {
    /// Download the wallpapers that are missing (default: every one).
    Fetch { ids: Vec<WallpaperId> },
    /// Check the wallpapers against their checksums, and the fonts.
    Verify { ids: Vec<WallpaperId> },
    /// Delete wallpapers and thumbnails the manifest no longer lists.
    Prune,
}

#[derive(Clone, Debug, Subcommand)]
pub enum DisplayCmd {
    /// Write the current layout to generated/hypr-monitors.lua.
    Save {
        /// An ICC profile for one output, which Hyprland does not report
        /// back; repeat for several.
        #[arg(long, value_name = "OUTPUT=PATH")]
        icc: Vec<String>,
        /// Leave this workspace's monitor binding out. Hyprland cannot drop a
        /// rule live, so the binding ends at the next reload.
        #[arg(long, value_name = "WORKSPACE")]
        unbind: Vec<String>,
    },
    /// Make one output the primary: the bar under `bar_screens = primary`,
    /// and the wallpaper colours come from it.
    Primary { output: String },
    /// Remove the saved layout and the primary, back to the fallback in
    /// 20-monitors.lua and local.lua.
    Reset,
}

#[derive(Debug, Subcommand)]
pub enum ModuleCmd {
    /// Every module by layer; `*` marks the enabled ones.
    List {
        #[arg(long)]
        json: bool,
    },
    /// What a module holds: requirements, packages, emitters and links.
    Show { name: ModuleName },
    /// Enable modules and what they require: install their packages, link
    /// their home/ and render their emitters.
    Add {
        #[arg(required = true)]
        names: Vec<ModuleName>,
    },
    /// Disable modules: unlink their home/; packages stay installed.
    Rm {
        #[arg(required = true)]
        names: Vec<ModuleName>,
    },
    /// Start a module's service.
    Start { name: ModuleName },
    /// Stop a module's service.
    Stop { name: ModuleName },
    /// Show a module's service status.
    Status { name: ModuleName },
    /// Start a module's service at login.
    Enable { name: ModuleName },
    /// Do not start a module's service at login.
    Disable { name: ModuleName },
}

#[derive(Debug, Subcommand)]
pub enum DesktopCmd {
    /// The settings that are set.
    Show {
        #[arg(long)]
        json: bool,
    },
    /// Set `input.*` and `idle.*` keys, then write the Hyprland and hypridle
    /// configs: `desktop set input.kb_layout fr idle.lock 5`.
    Set {
        #[arg(required = true, num_args = 2.., allow_hyphen_values = true, value_name = "KEY VALUE")]
        pairs: Vec<String>,
    },
    /// Drop keys back to Hyprland's defaults, or to never for a timeout.
    Unset {
        #[arg(required = true)]
        keys: Vec<String>,
    },
}

#[derive(Debug, Subcommand)]
pub enum ShellCmd {
    /// Every backend; the active one is starred.
    List,
    /// Switch to a backend: its packages, its links, and Hyprland's fragment.
    Use { name: BackendName },
    /// A backend's profile (default: the active one).
    Show { name: Option<BackendName> },
    /// Stop the active backend, then start it.
    Restart,
    /// Stop the active backend.
    Stop,
}

#[derive(Debug, Subcommand)]
pub enum SelfCmd {
    /// Print the version.
    Version,
    /// Install the latest release over this binary.
    Update {
        /// Only say whether a newer release exists.
        #[arg(long)]
        check: bool,
        /// Install this version instead of the latest, even an older one.
        #[arg(long, value_name = "X.Y.Z")]
        to: Option<String>,
        /// With --check: print JSON.
        #[arg(long, requires = "check")]
        json: bool,
    },
}

/// A step of `othala bootstrap`, in order.
#[derive(Clone, Copy, Debug, PartialEq, Eq, ValueEnum, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum BootstrapStep {
    /// git and base-devel.
    Base,
    /// paru, unless an AUR helper is installed.
    Helper,
    /// Clone or update the checkout.
    Checkout,
    /// The CPU and GPU vendors' packages, drop-ins and session environment.
    Hardware,
    System,
}

impl BootstrapStep {
    pub fn name(self) -> &'static str {
        match self {
            Self::Base => "base",
            Self::Helper => "helper",
            Self::Checkout => "checkout",
            Self::Hardware => "hardware",
            Self::System => "system",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, ValueEnum, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum SetupStep {
    /// Clone or update the checkout.
    Checkout,
    /// The picker, then `module add` for the choice.
    Modules,
    Assets,
    /// The theme catalogue.
    Index,
    /// The panel layout of the plasma module, applied once.
    Layout,
    Theme,
    Plugins,
    Shell,
    /// The user units the desktop needs.
    Services,
    /// Default applications for pictures and video.
    Defaults,
    LoginShell,
}

impl SetupStep {
    pub fn name(self) -> &'static str {
        match self {
            Self::Checkout => "checkout",
            Self::Modules => "modules",
            Self::Assets => "assets",
            Self::Index => "index",
            Self::Layout => "layout",
            Self::Theme => "theme",
            Self::Plugins => "plugins",
            Self::Shell => "shell",
            Self::Services => "services",
            Self::Defaults => "defaults",
            Self::LoginShell => "login-shell",
        }
    }
}

#[derive(Clone, Copy, Debug, Subcommand)]
pub enum RepoCmd {
    /// Fetch, then fast-forward the checkout; never merges.
    Pull,
    /// HEAD, its upstream, uncommitted changes and compatibility.
    Status,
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
    /// Commands that run as root: they only print, or, for `snapshot`, only
    /// wrap a command and touch nothing of the user's.
    pub fn allowed_as_root(&self) -> bool {
        matches!(
            self,
            Self::Root | Self::Cd | Self::Completions { .. } | Self::SelfCmd(SelfCmd::Version) | Self::Snapshot { .. }
        )
    }

    /// Commands that read the checkout's data, and so need a checkout this
    /// binary understands (`othala.toml`). The others either do not read it,
    /// report on it, or are how to fix it.
    pub fn needs_compatible_repo(&self) -> bool {
        !matches!(
            self,
            Self::Root
                | Self::Cd
                | Self::Completions { .. }
                | Self::Snapshot { .. }
                | Self::Display { .. }
                | Self::Desktop { .. }
                | Self::Repo(_)
                | Self::Bootstrap { .. }
                | Self::Setup { .. }
                | Self::Update
                | Self::Doctor { .. }
                | Self::SelfCmd(_)
                | Self::Txn(_)
                | Self::Heal
                | Self::History { .. }
        )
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

    #[test]
    fn snapshot_keeps_the_command_whole() {
        let c = Cli::try_parse_from(["othala", "-n", "snapshot", "make", "-n", "--yes", "install"])
            .unwrap_or_else(|e| panic!("{e}"));
        assert!(c.global.dry_run && !c.global.yes);
        let Command::Snapshot { cmd } = c.command else { panic!("not snapshot") };
        assert_eq!(cmd, ["make", "-n", "--yes", "install"]);
    }

    #[test]
    fn sync_targets_have_the_bash_aliases() {
        let c = Cli::try_parse_from(["othala", "sync", "packages", "base"]).unwrap_or_else(|e| panic!("{e}"));
        assert!(matches!(c.command, Command::Sync { target: SyncTarget::Pkg, ref modules } if modules.len() == 1));
    }
}
