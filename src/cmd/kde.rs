//! `othala kde capture`: what System Settings changed in the rc files othala merges, as a fragment
//! to paste into a module. Nothing is written.

use std::collections::{BTreeMap, BTreeSet};
use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;

use crate::cli::KdeCmd;
use crate::context::Ctx;
use crate::kconfig::{self, Entry};
use crate::merge;
use crate::module;
use crate::sys::{Loc, Root};

pub fn run(ctx: &Ctx, cmd: &KdeCmd) -> Result<ExitCode> {
    let _span = tracing::info_span!("kde").entered();
    match cmd {
        KdeCmd::Capture => capture(ctx),
    }
}

fn capture(ctx: &Ctx) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let names = module::enabled(sys, &module::all(sys)?)?;
    let mut out = std::io::stdout().lock();
    for (rel, fragment) in merge::kconfig_fragments(sys, &names)? {
        let loc = Loc::new(Root::Home, &rel)?;
        let text = sys.fs.read_string(&loc)?.unwrap_or_default();
        let body = captured(&fragment, &text);
        if !body.is_empty() {
            write!(out, "# {}\n{body}", sys.show(&loc))?;
        }
    }
    Ok(ExitCode::SUCCESS)
}

/// The keys of `live` that differ from `fragment` or that it does not name, in the file's order,
/// under their `[Group]` headers.
fn captured(fragment: &[Entry], live: &str) -> String {
    let ours: BTreeMap<String, &str> = fragment.iter().map(|e| (e.id(), e.value())).collect();
    let mut seen = BTreeSet::new();
    let mut out = String::new();
    let mut group = String::new();
    for e in kconfig::scan(live) {
        if !seen.insert(e.id()) {
            continue;
        }
        let ours = ours.get(&e.id());
        if ours.is_some_and(|v| *v == e.value()) {
            continue;
        }
        if e.group() != group {
            group = e.group();
            out.push('\n');
            out.push_str(&group);
            out.push('\n');
        }
        if let Some(value) = ours {
            out.push_str(&["# fragment: ", value, "\n"].concat());
        }
        out.push_str(&[e.key(), "=", e.value(), "\n"].concat());
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::merge::tests::{RC, kde};
    use crate::testing::Sandbox;

    fn fragment(text: &str) -> Vec<Entry> {
        kconfig::parse("frag", text).unwrap()
    }

    #[test]
    fn a_differing_key_and_an_unnamed_key_are_listed_under_their_group() {
        let got = captured(
            &fragment("[General]\nColorScheme=Dark\nFont=A\n"),
            "[General]\nColorScheme=Mine\nFont=A\nNew=1\n\n[Other]\nz=2\n",
        );
        assert_eq!(got, "\n[General]\n# fragment: Dark\nColorScheme=Mine\nNew=1\n\n[Other]\nz=2\n");
    }

    #[test]
    fn subgroups_and_flags_keep_their_header() {
        let live = "[A][B]\nk=1\nj[$e]=$HOME\n[$Version]\nupdate_info=x\n";
        let got = captured(&fragment("[A][B]\nk=0\n"), live);
        assert_eq!(got, "\n[A][B]\n# fragment: 0\nk=1\nj=$HOME\n\n[$Version]\nupdate_info=x\n");
    }

    #[test]
    fn a_file_with_no_differences_prints_nothing() {
        assert_eq!(captured(&fragment("[General]\nColorScheme=Dark\n"), "[General]\nColorScheme=Dark\n"), "");
        assert_eq!(captured(&fragment("[General]\nColorScheme=Dark\n"), ""), "");
    }

    #[test]
    fn capture_reads_the_enabled_modules_fragments_and_writes_nothing() {
        let s = Sandbox::new();
        kde(&s, "[General]\nColorScheme=Dark\n");
        let rc = s.home().join(RC);
        s.put(&rc, "[General]\nColorScheme=Mine\n");
        run(&s.ctx("othala kde capture"), &KdeCmd::Capture).unwrap();
        assert_eq!(s.read(&rc).as_deref(), Some("[General]\nColorScheme=Mine\n"));
    }
}
