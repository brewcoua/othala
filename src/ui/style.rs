//! How a line themes.
//!
//! Colour follows the rules `lib/common.sh` had, in its order: `NO_COLOR`
//! wins; then `OTHALA_COLOR` (or `--color`) `never`/`always`;
//! `CLICOLOR_FORCE`/`FORCE_COLOR`; `TERM=dumb`; and otherwise whether stderr
//! is a terminal. Glyphs need a UTF-8 locale; anything else gets ASCII.
//! Colours are the terminal's own sixteen, so they follow the active theme.

use std::io::IsTerminal;

use anstyle::{AnsiColor, Effects, Style};

use crate::paths;

#[derive(Clone, Copy, Debug, PartialEq, Eq, clap::ValueEnum, Default)]
pub enum ColorChoice {
    #[default]
    Auto,
    Always,
    Never,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Caps {
    pub color: bool,
    pub utf8: bool,
    /// stderr is a terminal: spinners and in-place updates are allowed.
    pub tty: bool,
}

impl Caps {
    pub fn detect(choice: ColorChoice) -> Self {
        let tty = std::io::stderr().is_terminal();
        let env_choice = match paths::var("OTHALA_COLOR").as_deref() {
            Some("never") => Some(ColorChoice::Never),
            Some("always") => Some(ColorChoice::Always),
            _ => None,
        };
        let choice = if choice == ColorChoice::Auto { env_choice.unwrap_or(ColorChoice::Auto) } else { choice };
        let forced = paths::var("CLICOLOR_FORCE").or_else(|| paths::var("FORCE_COLOR")).is_some_and(|v| v != "0");
        let color = if paths::var("NO_COLOR").is_some() {
            false
        } else {
            match choice {
                ColorChoice::Never => false,
                ColorChoice::Always => true,
                ColorChoice::Auto => forced || (paths::var("TERM").is_some_and(|t| t != "dumb") && tty),
            }
        };
        let locale =
            paths::var("LC_ALL").or_else(|| paths::var("LC_CTYPE")).or_else(|| paths::var("LANG")).unwrap_or_default();
        let utf8 = locale.to_ascii_lowercase().replace('-', "").contains("utf8");
        Self { color, utf8, tty }
    }

    /// The same, for output on stdout: no colour into a pipe.
    pub fn detect_stdout(stderr: Self) -> Self {
        let tty = std::io::stdout().is_terminal();
        Self { color: stderr.color && tty, tty, ..stderr }
    }

    pub fn plain() -> Self {
        Self { color: false, utf8: false, tty: false }
    }
}

/// Every kind of line othala prints.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mark {
    Info,
    Warn,
    Error,
    Debug,
    Hint,
    Step,
    /// A dry run's planned change.
    Plan,
    /// Already in the desired state.
    Skip,
    /// Done and verified.
    Ok,
    /// Done, but there is no way to check it took (reload hooks).
    Unverified,
    /// Done, and not undoable by othala: the snapshot is the way back.
    Irreversible,
    /// Failed.
    Failed,
    /// Put back after a later failure.
    Reverted,
    /// Failed, and putting things back failed too.
    RevertFailed,
    /// Refused before anything changed.
    Blocked,
}

impl Mark {
    /// The prefix in plain output: what scripts and the shell's `lib/Othala.qml` match on.
    pub fn plain(self) -> &'static str {
        match self {
            Self::Info | Self::Step | Self::Reverted => "info",
            Self::Warn | Self::Unverified => "warn",
            Self::Error | Self::RevertFailed | Self::Blocked | Self::Failed => "error",
            Self::Debug => "debug",
            Self::Hint => "hint",
            Self::Plan => "plan",
            Self::Skip => "skip",
            Self::Ok | Self::Irreversible => "ok",
        }
    }

    pub fn glyph(self, utf8: bool) -> &'static str {
        match (self, utf8) {
            (Self::Info, true) => "•",
            (Self::Info, false) => "*",
            (Self::Warn, _) => "!",
            (Self::Error | Self::Blocked | Self::Failed, true) => "✗",
            (Self::Error | Self::Blocked | Self::Failed, false) => "x",
            (Self::Debug | Self::Skip, true) => "·",
            (Self::Debug | Self::Skip, false) => ".",
            (Self::Hint, true) => "→",
            (Self::Hint | Self::Step, false) => ">",
            (Self::Step, true) => "▸",
            (Self::Plan, true) => "◌",
            (Self::Plan, false) => "o",
            (Self::Ok, true) => "✓",
            (Self::Ok, false) => "+",
            (Self::Unverified, _) => "~",
            (Self::Irreversible, true) => "⊘",
            (Self::Irreversible, false) => "#",
            (Self::Reverted, true) => "↺",
            (Self::Reverted, false) => "<",
            (Self::RevertFailed, true) => "‼",
            (Self::RevertFailed, false) => "!!",
        }
    }

    pub fn style(self) -> Style {
        let c = |a: AnsiColor| Style::new().fg_color(Some(a.into()));
        match self {
            Self::Info => c(AnsiColor::Blue),
            Self::Warn | Self::Unverified => c(AnsiColor::Yellow).effects(Effects::BOLD),
            Self::Reverted => c(AnsiColor::Yellow),
            Self::Error | Self::Blocked | Self::Failed => c(AnsiColor::Red).effects(Effects::BOLD),
            Self::RevertFailed => c(AnsiColor::Red).effects(Effects::BOLD | Effects::BLINK),
            Self::Debug | Self::Plan | Self::Skip | Self::Hint => Style::new().effects(Effects::DIMMED),
            Self::Step => c(AnsiColor::Magenta).effects(Effects::BOLD),
            Self::Ok => c(AnsiColor::Green),
            Self::Irreversible => c(AnsiColor::Magenta),
        }
    }

    /// Parse the `status` field of a tracing event.
    pub fn from_status(s: &str) -> Option<Self> {
        Some(match s {
            "plan" => Self::Plan,
            "skip" => Self::Skip,
            "ok" => Self::Ok,
            "unverified" => Self::Unverified,
            "irreversible" => Self::Irreversible,
            "failed" => Self::Failed,
            "reverted" => Self::Reverted,
            "revert-failed" => Self::RevertFailed,
            "blocked" => Self::Blocked,
            "hint" => Self::Hint,
            _ => return None,
        })
    }

    pub fn status(self) -> &'static str {
        match self {
            Self::Plan => "plan",
            Self::Skip => "skip",
            Self::Ok => "ok",
            Self::Unverified => "unverified",
            Self::Irreversible => "irreversible",
            Self::Failed => "failed",
            Self::Reverted => "reverted",
            Self::RevertFailed => "revert-failed",
            Self::Blocked => "blocked",
            Self::Hint => "hint",
            Self::Info => "info",
            Self::Warn => "warn",
            Self::Error => "error",
            Self::Debug => "debug",
            Self::Step => "step",
        }
    }
}

pub fn paint(caps: Caps, style: Style, text: &str) -> String {
    if caps.color { format!("{}{text}{}", style.render(), style.render_reset()) } else { text.to_owned() }
}

pub fn dim(caps: Caps, text: &str) -> String {
    paint(caps, Style::new().effects(Effects::DIMMED), text)
}

pub fn bold(caps: Caps, text: &str) -> String {
    paint(caps, Style::new().effects(Effects::BOLD), text)
}
