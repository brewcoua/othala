//! Log lines.
//!
//! Everything othala says goes through `tracing` to stderr, one line each.
//! On a colour terminal a line reads
//!
//! ```text
//! ✓ link      ~/.config/foot/foot.ini → stow/foot/.config/foot/foot.ini
//! ```
//!
//! a glyph for the level or the status of an operation, the scope (the name
//! of the innermost span: `link`, `theme`, `system`…), then the message with
//! its paths and commands picked out. Anywhere else it is `level: message`,
//! byte for byte what the bash printed: the shell's `lib/Othala.qml` shows the last `error: `
//! line, and the docs quote the prefixes.
//!
//! An event carries its [`Mark`] in a `status` field when it is more than a
//! plain level: `tracing::info!(status = "ok", "…")`. `bootstrap` and
//! `update` also tee a plain copy of every line into a log file.

use std::fmt::Write as _;
use std::io::Write;
use std::path::Path;
use std::sync::{Mutex, OnceLock, PoisonError};

use tracing::field::{Field, Visit};
use tracing::span::{Attributes, Id};
use tracing::{Event, Level, Subscriber};
use tracing_subscriber::EnvFilter;
use tracing_subscriber::layer::{Context, Layer, SubscriberExt};
use tracing_subscriber::registry::LookupSpan;
use tracing_subscriber::util::SubscriberInitExt;

use super::highlight::highlight;
use super::style::{Caps, Mark, bold, dim, paint};

/// Where the file copy of the log goes, when there is one.
static TEE: Mutex<Option<std::io::LineWriter<Box<dyn Write + Send>>>> = Mutex::new(None);
static HOME: OnceLock<String> = OnceLock::new();

/// Lines written so far, for tests and for the transaction summary.
#[cfg(test)]
pub static CAPTURE: Mutex<Vec<String>> = Mutex::new(Vec::new());

#[derive(Default)]
struct Fields {
    message: String,
    status: Option<String>,
    step: Option<String>,
}

impl Visit for Fields {
    fn record_str(&mut self, field: &Field, value: &str) {
        match field.name() {
            "message" => value.clone_into(&mut self.message),
            "status" => self.status = Some(value.to_owned()),
            "step" => self.step = Some(value.to_owned()),
            _ => {}
        }
    }

    fn record_debug(&mut self, field: &Field, value: &dyn std::fmt::Debug) {
        match field.name() {
            "message" => {
                let _ = write!(self.message, "{value:?}");
            }
            "status" => self.status = Some(format!("{value:?}").trim_matches('"').to_owned()),
            "step" => self.step = Some(format!("{value:?}").trim_matches('"').to_owned()),
            _ => {}
        }
    }
}

/// A span's `scope` field, when it has one: a transaction's span is named
/// `txn` but shows as what it is about (`link`, `theme`…).
struct Scope(String);

#[derive(Default)]
struct ScopeField(Option<String>);

impl Visit for ScopeField {
    fn record_str(&mut self, field: &Field, value: &str) {
        if field.name() == "scope" {
            self.0 = Some(value.to_owned());
        }
    }

    fn record_debug(&mut self, field: &Field, value: &dyn std::fmt::Debug) {
        if field.name() == "scope" {
            self.0 = Some(format!("{value:?}").trim_matches('"').to_owned());
        }
    }
}

pub struct OthalaLayer {
    caps: Caps,
}

fn mark_for(level: Level, status: Option<&str>) -> Mark {
    if let Some(m) = status.and_then(Mark::from_status) {
        return m;
    }
    match level {
        Level::ERROR => Mark::Error,
        Level::WARN => Mark::Warn,
        Level::INFO => Mark::Info,
        _ => Mark::Debug,
    }
}

/// The plain form of a line: `level: message`.
pub fn plain_line(mark: Mark, step: Option<&str>, msg: &str) -> String {
    match step {
        Some(s) => format!("{}: [{s}] {msg}", mark.plain()),
        None => format!("{}: {msg}", mark.plain()),
    }
}

/// The coloured form of a line.
pub fn fancy_line(caps: Caps, mark: Mark, scope: Option<&str>, step: Option<&str>, msg: &str) -> String {
    let glyph = paint(caps, mark.style(), mark.glyph(caps.utf8));
    if let Some(step) = step {
        return format!("\n{glyph} {} {}", dim(caps, &format!("[{step}]")), bold(caps, msg));
    }
    let scope = scope.map(|s| dim(caps, &format!("{s:<10}"))).unwrap_or_default();
    let home = HOME.get().map_or("", String::as_str);
    format!("{glyph} {scope}{}", highlight(msg, home))
}

impl<S> Layer<S> for OthalaLayer
where
    S: Subscriber + for<'a> LookupSpan<'a>,
{
    fn on_new_span(&self, attrs: &Attributes<'_>, id: &Id, ctx: Context<'_, S>) {
        let mut v = ScopeField::default();
        attrs.record(&mut v);
        if let (Some(scope), Some(span)) = (v.0, ctx.span(id)) {
            span.extensions_mut().insert(Scope(scope));
        }
    }

    fn on_event(&self, event: &Event<'_>, ctx: Context<'_, S>) {
        let mut f = Fields::default();
        event.record(&mut f);
        let mark = mark_for(*event.metadata().level(), f.status.as_deref());
        let scope = ctx.event_scope(event).and_then(|s| {
            s.from_root()
                .last()
                .map(|sp| sp.extensions().get::<Scope>().map_or_else(|| sp.name().to_owned(), |s| s.0.clone()))
        });
        let scope = scope.as_deref();
        let plain = plain_line(mark, f.step.as_deref(), &f.message);
        let line = if self.caps.color {
            fancy_line(self.caps, mark, scope, f.step.as_deref(), &f.message)
        } else {
            plain.clone()
        };
        {
            let mut err = std::io::stderr().lock();
            let _ = writeln!(err, "{line}");
        }
        if let Some(t) = TEE.lock().unwrap_or_else(PoisonError::into_inner).as_mut() {
            let ts = jiff::Zoned::now().strftime("%H:%M:%S");
            let scope = scope.unwrap_or("-");
            let _ = writeln!(t, "{ts} {scope:<10} {plain}");
        }
        #[cfg(test)]
        CAPTURE.lock().unwrap_or_else(PoisonError::into_inner).push(plain);
    }
}

/// `msg` with its paths and commands picked out, as log lines show them.
pub fn highlighted(msg: &str) -> String {
    highlight(msg, HOME.get().map_or("", String::as_str))
}

/// A line that is not a log event (a report laid out by its command, like
/// doctor's): `fancy` on a colour terminal, `plain` otherwise, and `plain`
/// into the log file.
pub fn report(caps: Caps, fancy: &str, plain: &str) {
    {
        let mut err = std::io::stderr().lock();
        let _ = writeln!(err, "{}", if caps.color { fancy } else { plain });
    }
    if let Some(t) = TEE.lock().unwrap_or_else(PoisonError::into_inner).as_mut() {
        let _ = writeln!(t, "{plain}");
    }
    #[cfg(test)]
    CAPTURE.lock().unwrap_or_else(PoisonError::into_inner).push(plain.to_owned());
}

/// Install the subscriber. `verbosity` is -1 for `-q`, 0 by default, 1+ for `-v`.
pub fn init(caps: Caps, verbosity: i8, home: &Path) {
    let _ = HOME.set(home.to_string_lossy().into_owned());
    let default = match verbosity {
        i8::MIN..=-1 => "warn",
        0 => "info",
        1 => "debug",
        _ => "trace",
    };
    let filter = crate::paths::var("OTHALA_LOG")
        .and_then(|v| EnvFilter::try_new(v).ok())
        .unwrap_or_else(|| EnvFilter::new(default));
    let _ = tracing_subscriber::registry().with(filter).with(OthalaLayer { caps }).try_init();
}

/// Start copying every line, plain, into `path`. Used by bootstrap and update.
pub fn tee_to(writer: Box<dyn Write + Send>) {
    *TEE.lock().unwrap_or_else(PoisonError::into_inner) = Some(std::io::LineWriter::new(writer));
}

pub fn tee_path_hint(path: &Path) -> String {
    format!("the full log is in {}", path.display())
}

#[cfg(test)]
pub fn init_for_tests() {
    let _ = tracing_subscriber::registry()
        .with(EnvFilter::new("debug"))
        .with(OthalaLayer { caps: Caps::plain() })
        .try_init();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn plain_lines_keep_the_old_prefixes() {
        assert_eq!(plain_line(Mark::Error, None, "no such theme: x"), "error: no such theme: x");
        assert_eq!(plain_line(Mark::Info, Some("2/10"), "assets"), "info: [2/10] assets");
        assert_eq!(plain_line(Mark::Failed, None, "x"), "error: x");
        assert_eq!(plain_line(Mark::Reverted, None, "x"), "info: x");
    }

    #[test]
    fn every_status_has_a_glyph_and_prefix() {
        let all = [
            Mark::Plan,
            Mark::Skip,
            Mark::Ok,
            Mark::Unverified,
            Mark::Irreversible,
            Mark::Failed,
            Mark::Reverted,
            Mark::RevertFailed,
            Mark::Blocked,
        ];
        let caps = Caps { color: false, utf8: true, tty: false };
        let table: Vec<String> = all
            .iter()
            .map(|m| format!("{} {:<5} {}", m.glyph(true), m.plain(), fancy_line(caps, *m, Some("link"), None, "x")))
            .collect();
        insta::assert_snapshot!(table.join("\n"));
    }
}
