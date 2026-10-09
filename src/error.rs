//! Errors a person can act on.
//!
//! Domain code returns `anyhow::Result` and, where the fix is a command to
//! run, attaches a [`Hint`] with [`WithHint::hint`]. `main` prints the error
//! as `error: <message>` and the hint as `hint: <text>` on the next line. The
//! last `error: ` line is what the theme switcher (the shell's `lib/Othala.qml`) shows, so the
//! message itself has to stand alone.

use std::fmt;

/// A suggestion attached to an error: usually the command that fixes it.
#[derive(Debug)]
pub struct Hint(pub String);

impl fmt::Display for Hint {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

/// A failure with a message written for people, not a cause chain.
#[derive(Debug, thiserror::Error)]
#[error("{msg}")]
pub struct UserError {
    pub msg: String,
    pub hint: Option<String>,
}

/// An error from a usage mistake the parser could not catch: exits 2.
#[derive(Debug, thiserror::Error)]
#[error("{0}")]
pub struct UsageError(pub String);

/// Build an error with a hint.
pub fn hinted(msg: impl Into<String>, hint: impl Into<String>) -> anyhow::Error {
    UserError { msg: msg.into(), hint: Some(hint.into()) }.into()
}

/// Build an error without one.
pub fn user(msg: impl Into<String>) -> anyhow::Error {
    UserError { msg: msg.into(), hint: None }.into()
}

pub trait WithHint<T> {
    /// Keep the error, and add the hint `main` prints under it.
    fn hint(self, hint: impl Into<String>) -> anyhow::Result<T>;
}

impl<T, E> WithHint<T> for Result<T, E>
where
    E: Into<anyhow::Error>,
{
    fn hint(self, hint: impl Into<String>) -> anyhow::Result<T> {
        self.map_err(|e| {
            let e: anyhow::Error = e.into();
            let hint = hint.into();
            e.context(HintMarker(hint))
        })
    }
}

/// The context layer `WithHint` adds. It displays as nothing so the message
/// reads the same with or without it; `find_hint` fishes it back out.
#[derive(Debug)]
struct HintMarker(String);

impl fmt::Display for HintMarker {
    fn fmt(&self, _: &mut fmt::Formatter<'_>) -> fmt::Result {
        Ok(())
    }
}

/// The hint attached anywhere in an error's chain, if any.
pub fn find_hint(err: &anyhow::Error) -> Option<String> {
    for cause in err.chain() {
        if let Some(u) = cause.downcast_ref::<UserError>()
            && let Some(h) = &u.hint
        {
            return Some(h.clone());
        }
    }
    err.downcast_ref::<HintMarker>().map(|h| h.0.clone())
}

/// The message to print: the chain joined with `: `, skipping hint markers.
pub fn render(err: &anyhow::Error) -> String {
    let mut parts: Vec<String> = Vec::new();
    for cause in err.chain() {
        // Hint markers display as nothing and drop out here.
        let s = cause.to_string();
        if !s.is_empty() && parts.last().is_none_or(|p| !p.ends_with(&s)) {
            parts.push(s);
        }
    }
    parts.join(": ")
}

/// The exit status for an error: 2 for usage, 1 for everything else.
pub fn exit_code(err: &anyhow::Error) -> u8 {
    if err.chain().any(|c| c.downcast_ref::<UsageError>().is_some()) { 2 } else { 1 }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hint_is_found_and_not_rendered() {
        let r: anyhow::Result<()> = Err(user("broken")).hint("run othala doctor");
        let e = r.unwrap_err();
        assert_eq!(render(&e), "broken");
        assert_eq!(find_hint(&e).as_deref(), Some("run othala doctor"));
    }

    #[test]
    fn chain_is_joined() {
        let e = anyhow::anyhow!("inner").context("outer");
        assert_eq!(render(&e), "outer: inner");
        assert_eq!(exit_code(&e), 1);
    }
}
