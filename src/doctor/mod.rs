//! `othala doctor`: theme, change nothing, and say what is wrong.
//!
//! Every check fills a [`Section`] with findings. A problem is something
//! broken now, and makes doctor fail; a warning is something that is not
//! yet wrong, or that doctor cannot tell. Doctor never uses sudo: it is run
//! often and must not ask for a password, so what only root can read is
//! reported as unknown rather than guessed at.

mod checks;

use serde::Serialize;

use crate::sys::Sys;
use crate::ui::Caps;
use crate::ui::log::{highlighted, report};
use crate::ui::style::{Mark, bold, dim, paint};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Level {
    Ok,
    Warn,
    Problem,
}

impl Level {
    fn mark(self) -> Mark {
        match self {
            Self::Ok => Mark::Ok,
            Self::Warn => Mark::Warn,
            Self::Problem => Mark::Error,
        }
    }

    /// The prefix in plain output, as the bash doctor printed it.
    fn plain(self) -> &'static str {
        match self {
            Self::Ok => "ok",
            Self::Warn => "warn",
            Self::Problem => "error",
        }
    }
}

#[derive(Debug, Serialize)]
pub struct Finding {
    pub level: Level,
    pub message: String,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub details: Vec<String>,
}

#[derive(Debug, Serialize)]
pub struct Section {
    pub name: &'static str,
    pub findings: Vec<Finding>,
}

impl Section {
    pub fn new(name: &'static str) -> Self {
        Self { name, findings: Vec::new() }
    }

    fn add(&mut self, level: Level, message: impl Into<String>) -> &mut Finding {
        self.findings.push(Finding { level, message: message.into(), details: Vec::new() });
        let last = self.findings.len() - 1;
        &mut self.findings[last]
    }

    pub fn ok(&mut self, message: impl Into<String>) {
        self.add(Level::Ok, message);
    }

    pub fn warn(&mut self, message: impl Into<String>) -> &mut Finding {
        self.add(Level::Warn, message)
    }

    pub fn problem(&mut self, message: impl Into<String>) -> &mut Finding {
        self.add(Level::Problem, message)
    }

    fn count(&self, level: Level) -> usize {
        self.findings.iter().filter(|f| f.level == level).count()
    }
}

#[derive(Debug, Serialize)]
pub struct Report {
    pub sections: Vec<Section>,
    pub problems: usize,
    pub warnings: usize,
}

impl Report {
    fn new(sections: Vec<Section>) -> Self {
        let problems = sections.iter().map(|s| s.count(Level::Problem)).sum();
        let warnings = sections.iter().map(|s| s.count(Level::Warn)).sum();
        Self { sections, problems, warnings }
    }

    pub fn ok(&self) -> bool {
        self.problems == 0
    }

    /// Print it to stderr: a heading per section with something to say,
    /// then one indented line per finding, and the summary line doctor has
    /// always ended with (`error: 2 problem(s), 1 warning(s)`).
    pub fn print(&self, caps: Caps) {
        for (fancy, plain) in self.lines(caps) {
            report(caps, &fancy, &plain);
        }
    }

    /// Each line, coloured and plain.
    fn lines(&self, caps: Caps) -> Vec<(String, String)> {
        let mut out = Vec::new();
        for s in self.sections.iter().filter(|s| !s.findings.is_empty()) {
            out.push((bold(caps, s.name), s.name.to_owned()));
            for f in &s.findings {
                let m = f.level.mark();
                let glyph = paint(caps, m.style(), m.glyph(caps.utf8));
                out.push((
                    format!("  {glyph} {}", highlighted(&f.message)),
                    format!("  {}: {}", f.level.plain(), f.message),
                ));
                for d in &f.details {
                    out.push((format!("      {}", dim(caps, d)), format!("      {d}")));
                }
            }
        }
        let problems =
            if self.problems == 0 { "no problems".to_owned() } else { format!("{} problem(s)", self.problems) };
        let warnings = format!("{} warning(s)", self.warnings);
        let (mark, prefix) = if self.problems == 0 { (Mark::Ok, "info") } else { (Mark::Error, "error") };
        let fancy_warnings =
            if self.warnings == 0 { warnings.clone() } else { paint(caps, Mark::Warn.style(), &warnings) };
        out.push((
            format!(
                "\n{} {}, {fancy_warnings}",
                paint(caps, mark.style(), mark.glyph(caps.utf8)),
                paint(caps, mark.style(), &problems)
            ),
            format!("{prefix}: {problems}, {warnings}"),
        ));
        out
    }
}

type Check = fn(&Sys, &mut Section) -> anyhow::Result<()>;

/// Run every check. A check that cannot run at all is itself a problem.
pub fn run(sys: &Sys) -> Report {
    let checks: &[(&'static str, Check)] = &[
        ("deps", checks::deps),
        ("repo", checks::repo),
        ("platform", checks::platform),
        ("hardware", checks::hardware),
        ("links", checks::links),
        ("installer", checks::installer),
        ("theme", checks::theme),
        ("assets", checks::assets),
        ("shell", checks::shell),
        ("plasma", checks::plasma),
        ("system", checks::system),
        ("boot", checks::boot),
        ("state", checks::state),
    ];
    let sections = checks
        .iter()
        .map(|(name, check)| {
            let mut s = Section::new(name);
            if let Err(e) = check(sys, &mut s) {
                s.problem(format!("could not check: {e:#}"));
            }
            s
        })
        .collect();
    Report::new(sections)
}

#[cfg(test)]
mod tests;
