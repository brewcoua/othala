//! Talking to the person at the terminal: log lines, prompts.

pub mod highlight;
pub mod log;
pub mod prompt;
pub mod style;

pub use prompt::Prompter;
pub use style::{Caps, ColorChoice, Mark};

/// Log a line with a status glyph under the current span's scope.
#[macro_export]
macro_rules! status {
    ($mark:expr, $($arg:tt)+) => {{
        let m: $crate::ui::Mark = $mark;
        match m {
            $crate::ui::Mark::Skip | $crate::ui::Mark::Debug => tracing::debug!(status = m.status(), $($arg)+),
            $crate::ui::Mark::Warn | $crate::ui::Mark::Unverified | $crate::ui::Mark::Reverted => tracing::warn!(status = m.status(), $($arg)+),
            $crate::ui::Mark::Error | $crate::ui::Mark::Blocked | $crate::ui::Mark::Failed
            | $crate::ui::Mark::RevertFailed => tracing::error!(status = m.status(), $($arg)+),
            _ => tracing::info!(status = m.status(), $($arg)+),
        }
    }};
}
