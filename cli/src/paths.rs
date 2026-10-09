//! Where everything lives (SPECS.md §7).
//!
//! The environment is read here, once, and nowhere else. Every other module
//! gets a [`Paths`] and asks it.

use std::env;
use std::ffi::OsString;
use std::path::{Path, PathBuf};

use anyhow::{Context, Result};

use crate::error::hinted;

#[derive(Clone, Debug)]
pub struct Paths {
    pub home: PathBuf,
    /// The config checkout: `$OTHALA_ROOT`, by default
    /// `$XDG_DATA_HOME/othala/config`.
    pub root: PathBuf,
    /// The shell checkout: `$OTHALA_SHELL_ROOT`, by default
    /// `$XDG_DATA_HOME/othala/shell`.
    pub shell_root: PathBuf,
    pub config: PathBuf,
    pub state: PathBuf,
    pub data: PathBuf,
    pub cache: PathBuf,
    /// Where install.sh and `self update` put the binary.
    pub bin_dir: PathBuf,
    /// `$XDG_CONFIG_HOME`: where emitters write the files applications own.
    pub config_home: PathBuf,
    pub session: Session,
}

/// The running desktop session: where applications keep their sockets, and
/// whether Hyprland is there to be told about a change.
#[derive(Clone, Debug, Default)]
pub struct Session {
    /// `$XDG_RUNTIME_DIR`, by default `/run/user/<uid>`.
    pub runtime_dir: PathBuf,
    /// `$TMUX_TMPDIR`, by default `/tmp`.
    pub tmux_tmpdir: PathBuf,
    /// `$TMPDIR`, by default `/tmp`.
    pub tmpdir: PathBuf,
    /// `HYPRLAND_INSTANCE_SIGNATURE` is set.
    pub hyprland: bool,
    pub uid: u32,
    pub user: String,
}

impl Session {
    fn from_env() -> Self {
        let uid = rustix::process::getuid().as_raw();
        let dir = |var: &str, default: PathBuf| var_os_abs(var).unwrap_or(default);
        Self {
            runtime_dir: dir("XDG_RUNTIME_DIR", PathBuf::from(format!("/run/user/{uid}"))),
            tmux_tmpdir: dir("TMUX_TMPDIR", PathBuf::from("/tmp")),
            tmpdir: dir("TMPDIR", PathBuf::from("/tmp")),
            hyprland: var("HYPRLAND_INSTANCE_SIGNATURE").is_some(),
            user: var("USER").or_else(|| var("LOGNAME")).unwrap_or_default(),
            uid,
        }
    }
}

impl Paths {
    pub fn from_env() -> Result<Self> {
        let home = env::var_os("HOME").filter(|h| !h.is_empty()).map(PathBuf::from).context("HOME is not set")?;
        if !home.is_absolute() {
            return Err(hinted(
                format!("HOME is not an absolute path: {}", home.display()),
                "set HOME to your home directory",
            ));
        }
        let xdg = |var: &str, default: &str| -> PathBuf {
            env::var_os(var).map(PathBuf::from).filter(|p| p.is_absolute()).unwrap_or_else(|| home.join(default))
        };
        let data_home = xdg("XDG_DATA_HOME", ".local/share");
        let data = data_home.join("othala");
        let checkout = |var: &str, default: &str| {
            env::var_os(var).filter(|r| !r.is_empty()).map_or_else(|| data.join(default), PathBuf::from)
        };
        let root = checkout("OTHALA_ROOT", "config");
        let shell_root = checkout("OTHALA_SHELL_ROOT", "shell");
        let config_home = xdg("XDG_CONFIG_HOME", ".config");
        Ok(Self {
            config: config_home.join("othala"),
            config_home,
            session: Session::from_env(),
            state: xdg("XDG_STATE_HOME", ".local/state").join("othala"),
            cache: xdg("XDG_CACHE_HOME", ".cache").join("othala"),
            bin_dir: home.join(".local/bin"),
            root: absolute(&root)?,
            shell_root: absolute(&shell_root)?,
            data,
            home,
        })
    }

    /// Every path under one directory, for tests.
    pub fn under(home: &Path, root: &Path) -> Self {
        Self {
            config: home.join(".config/othala"),
            state: home.join(".local/state/othala"),
            data: home.join(".local/share/othala"),
            cache: home.join(".cache/othala"),
            bin_dir: home.join(".local/bin"),
            config_home: home.join(".config"),
            session: Session {
                runtime_dir: home.join(".run"),
                tmux_tmpdir: home.join(".tmux"),
                tmpdir: home.join(".tmp"),
                ..Session::default()
            },
            root: root.to_path_buf(),
            shell_root: home.join(".local/share/othala/shell"),
            home: home.to_path_buf(),
        }
    }

    pub fn stow(&self) -> PathBuf {
        self.root.join("stow")
    }
    pub fn generated(&self) -> PathBuf {
        self.state.join("generated")
    }
    pub fn backup(&self) -> PathBuf {
        self.state.join("backup")
    }
    pub fn local_toml(&self) -> PathBuf {
        self.config.join("local.toml")
    }

    /// The variables emitters, hooks and child processes see (SPECS.md §3.5).
    pub fn exported(&self) -> Vec<(&'static str, OsString)> {
        vec![
            ("OTHALA_ROOT", self.root.clone().into_os_string()),
            ("OTHALA_SHELL_ROOT", self.shell_root.clone().into_os_string()),
            ("OTHALA_STOW_DIR", self.stow().into_os_string()),
            ("OTHALA_CONFIG_DIR", self.config.clone().into_os_string()),
            ("OTHALA_STATE_DIR", self.state.clone().into_os_string()),
            ("OTHALA_DATA_DIR", self.data.clone().into_os_string()),
            ("OTHALA_CACHE_DIR", self.cache.clone().into_os_string()),
            ("OTHALA_GENERATED_DIR", self.generated().into_os_string()),
            ("OTHALA_BACKUP_DIR", self.backup().into_os_string()),
            ("OTHALA_SHELL_STATE", self.state.join("shell").into_os_string()),
        ]
    }

    /// `path` with the home directory written as `~`, for messages.
    pub fn tilde(&self, path: &Path) -> String {
        match path.strip_prefix(&self.home) {
            Ok(rest) if rest.as_os_str().is_empty() => "~".to_owned(),
            Ok(rest) => format!("~/{}", rest.display()),
            Err(_) => path.display().to_string(),
        }
    }
}

/// A variable from the environment, when set and not empty.
pub fn var(name: &str) -> Option<String> {
    env::var(name).ok().filter(|v| !v.is_empty())
}

/// Whether a flag-like variable is set to something other than `0`/`false`.
pub fn flag(name: &str) -> bool {
    var(name).is_some_and(|v| v != "0" && !v.eq_ignore_ascii_case("false"))
}

fn var_os_abs(name: &str) -> Option<PathBuf> {
    env::var_os(name).map(PathBuf::from).filter(|p| p.is_absolute())
}

fn absolute(p: &Path) -> Result<PathBuf> {
    if p.is_absolute() {
        return Ok(p.to_path_buf());
    }
    Ok(env::current_dir().context("reading the current directory")?.join(p))
}
