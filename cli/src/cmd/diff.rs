//! `othala diff`: what `othala link` and `othala theme reapply` would change,
//! on stdout, one line per change or as JSON. Nothing is written.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;
use serde_json::{Value, json};

use crate::context::Ctx;
use crate::link::{self, Change, StowDir};
use crate::merge;
use crate::module;
use crate::theme::apply::{self, Request, Wallpaper};
use crate::theme::local_toml::LocalToml;
use crate::ui::style::{Mark, paint};

/// One change, both ways it can be shown.
struct Row {
    sign: &'static str,
    mark: Mark,
    text: String,
    json: Value,
}

fn link_rows(ctx: &Ctx) -> Result<Vec<Row>> {
    let sys = &ctx.sys;
    let dir = StowDir::modules(sys, &module::enabled(sys, &module::all(sys)?)?)?;
    let pkgs = dir.packages(sys)?;
    let plan = link::plan::link(sys, &dir, &pkgs, &super::link::stamp())?;
    let abs = |l| sys.fs.abs(l).display().to_string();
    let mut rows = Vec::new();
    for c in plan.pending() {
        let path = sys.show(c.link());
        let mut j = json!({ "area": "link", "change": c.kind(), "path": abs(c.link()) });
        let (sign, mark, rest) = match c {
            Change::Create { target, .. } | Change::InPlace { target, .. } => {
                j["target"] = target.display().to_string().into();
                ("+", Mark::Ok, format!("→ {}", target.display()))
            }
            Change::Relink { target, was, .. } => {
                j["target"] = target.display().to_string().into();
                j["was"] = was.display().to_string().into();
                ("~", Mark::Warn, format!("→ {} (now → {})", target.display(), was.display()))
            }
            Change::Conflict { target, backup, .. } => {
                j["target"] = target.display().to_string().into();
                j["backup"] = abs(backup).into();
                ("!", Mark::Error, format!("→ {} (in the way; backed up to {})", target.display(), sys.show(backup)))
            }
            Change::Replace { target, .. } => {
                j["target"] = target.display().to_string().into();
                ("~", Mark::Warn, format!("→ {} (replaces a directory of dangling links)", target.display()))
            }
            Change::Stale { was, .. } | Change::Unlink { was, .. } => {
                j["was"] = was.display().to_string().into();
                ("-", Mark::Warn, format!("(dangling link to {})", was.display()))
            }
        };
        rows.push(Row { sign, mark, text: format!("link {path} {rest}"), json: j });
    }
    let plan = merge::plan(sys, &module::enabled(sys, &module::all(sys)?)?, &mut |_| Ok(merge::Choice::Keep))?;
    for p in plan.files {
        rows.push(Row {
            sign: "~",
            mark: Mark::Warn,
            text: format!("merge {} (keys from a module)", sys.show(&p.loc)),
            json: json!({ "area": "merge", "change": "update", "path": sys.fs.abs(&p.loc).display().to_string() }),
        });
    }
    for e in plan.edits {
        let yours = e.yours.as_deref().unwrap_or("(removed)");
        rows.push(Row {
            sign: "?",
            mark: Mark::Warn,
            text: format!("merge {} {} (changed by hand: yours {yours}, ours {})", sys.show(&e.target), e.key, e.ours),
            json: json!({
                "area": "merge",
                "change": "edited",
                "path": sys.fs.abs(&e.target).display().to_string(),
                "key": e.key,
                "yours": e.yours,
                "ours": e.ours,
            }),
        });
    }
    Ok(rows)
}

/// What a reapply of the active theme would rewrite: a template or a theme
/// edited since it was applied, or a generated file changed by hand.
fn theme_rows(ctx: &Ctx) -> Result<Vec<Row>> {
    let sys = &ctx.sys;
    let Some(active) = crate::theme::active(sys) else {
        tracing::debug!("no preset is active, so there is no theme drift");
        return Ok(Vec::new());
    };
    let preset = crate::theme::default_preset(sys, &LocalToml::read(sys)?)?;
    let plan = apply::plan(sys, &Request { preset, wallpaper: Wallpaper::Carry, overrides: None, pin: false })?;
    let rows = plan
        .pending
        .into_iter()
        .map(|p| {
            let (sign, mark, change, what) =
                if p.new { ("+", Mark::Ok, "create", "missing") } else { ("~", Mark::Warn, "update", "out of date") };
            Row {
                sign,
                mark,
                text: format!("theme {} ({what} for {active})", sys.show(&p.loc)),
                json: json!({ "area": "theme", "change": change, "path": sys.fs.abs(&p.loc).display().to_string() }),
            }
        })
        .collect();
    Ok(rows)
}

pub fn diff(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let _span = tracing::info_span!("diff").entered();
    let mut rows = link_rows(ctx)?;
    rows.extend(theme_rows(ctx)?);
    let mut out = std::io::stdout().lock();
    if json {
        let doc: Vec<&Value> = rows.iter().map(|r| &r.json).collect();
        writeln!(out, "{}", serde_json::to_string_pretty(&doc)?)?;
        return Ok(ExitCode::SUCCESS);
    }
    let caps = crate::ui::Caps::detect_stdout(ctx.caps);
    for r in &rows {
        writeln!(out, "{} {}", paint(caps, r.mark.style(), r.sign), r.text)?;
    }
    if rows.is_empty() {
        tracing::info!("no drift: every link is in place and the theme is current");
    }
    Ok(ExitCode::SUCCESS)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::merge::tests::{TARGET, pi};
    use crate::testing::Sandbox;

    #[test]
    fn diff_shows_a_pending_merge() {
        let s = Sandbox::new();
        pi(&s);
        let rows = link_rows(&s.ctx("othala diff")).unwrap();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].json["area"], "merge");
        assert!(rows[0].text.contains(TARGET));
    }
}
