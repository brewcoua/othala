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
use crate::sys::{Loc, Root, Sys};

/// The file whose values are `current,default,label`, where only a changed binding is news.
const SHORTCUTS: &str = ".config/kglobalshortcutsrc";

pub fn run(ctx: &Ctx, cmd: &KdeCmd) -> Result<ExitCode> {
    let _span = tracing::info_span!("kde").entered();
    match cmd {
        KdeCmd::Capture => capture(ctx),
    }
}

/// What a key that no fragment names is compared with.
enum Base<'a> {
    /// Its own default, for the shortcuts file.
    Shortcuts,
    /// The copy `link` kept of the file after its last merge.
    Since(&'a str),
}

fn capture(ctx: &Ctx) -> Result<ExitCode> {
    write!(std::io::stdout().lock(), "{}", report(&ctx.sys)?)?;
    Ok(ExitCode::SUCCESS)
}

fn report(sys: &Sys) -> Result<String> {
    let names = module::enabled(sys, &module::all(sys)?)?;
    let mut out = String::new();
    for (rel, fragment) in merge::kconfig_fragments(sys, &names)? {
        let loc = Loc::new(Root::Home, &rel)?;
        let shown = sys.show(&loc);
        let text = sys.fs.read_string(&loc)?.unwrap_or_default();
        let saved = sys.fs.read_string(&merge::snapshot_loc(&rel)?)?;
        let base = match (&saved, rel == SHORTCUTS) {
            (_, true) => Base::Shortcuts,
            (Some(saved), false) => Base::Since(saved),
            (None, false) => {
                out.push_str(&["# ", &shown, ": no copy from a link yet; run `othala link` first\n"].concat());
                continue;
            }
        };
        let body = captured(&fragment, &text, &base);
        if !body.is_empty() {
            out.push_str(&["# ", &shown, "\n", &body].concat());
        }
    }
    Ok(out)
}

/// Whether a shortcut value `current,default,label` has its current binding at the default;
/// `None` when it does not have that shape. Escaped commas belong to a field.
fn at_default(value: &str) -> Option<bool> {
    let mut fields = Vec::new();
    let mut from = 0;
    let mut escaped = false;
    for (i, c) in value.char_indices() {
        match c {
            _ if escaped => escaped = false,
            '\\' => escaped = true,
            ',' if fields.len() < 2 => {
                fields.push(&value[from..i]);
                from = i + 1;
            }
            _ => {}
        }
    }
    (fields.len() == 2).then(|| fields[0] == fields[1])
}

/// The keys of `live` that differ from `fragment`, or that it does not name and that changed
/// against `base`, in the file's order under their `[Group]` headers.
fn captured(fragment: &[Entry], live: &str, base: &Base) -> String {
    let ours: BTreeMap<String, &str> = fragment.iter().map(|e| (e.id(), e.value())).collect();
    let before: BTreeMap<String, String> = match base {
        Base::Since(saved) => kconfig::scan(saved).iter().map(|e| (e.id(), e.value().to_owned())).collect(),
        Base::Shortcuts => BTreeMap::new(),
    };
    let mut seen = BTreeSet::new();
    let mut out = String::new();
    let mut group = String::new();
    for e in kconfig::scan(live) {
        let id = e.id();
        if !seen.insert(id.clone()) {
            continue;
        }
        let named = ours.get(&id);
        let news = match (named, base) {
            (Some(value), _) => *value != e.value(),
            (None, Base::Shortcuts) => at_default(e.value()) == Some(false),
            (None, Base::Since(_)) => before.get(&id).is_none_or(|v| v != e.value()),
        };
        if !news {
            continue;
        }
        if e.group() != group {
            group = e.group();
            out.push('\n');
            out.push_str(&group);
            out.push('\n');
        }
        if let Some(value) = named {
            out.push_str(&["# fragment: ", value, "\n"].concat());
        }
        out.push_str(&[e.key(), "=", e.value(), "\n"].concat());
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cmd::link::link;
    use crate::merge::tests::{RC, kde};
    use crate::testing::Sandbox;

    fn fragment(text: &str) -> Vec<Entry> {
        kconfig::parse("frag", text).unwrap()
    }

    fn since(frag: &str, saved: &str, live: &str) -> String {
        captured(&fragment(frag), live, &Base::Since(saved))
    }

    #[test]
    fn a_shortcut_is_listed_only_when_its_binding_left_the_default() {
        let live = "[kwin]\n_k_friendly_name=KWin\nA=Meta+A,Meta+A,Do A\nB=Meta+X,Meta+B,Do B\n\
                    C=none,Meta+C\\,x,Do C\nD=Ctrl+D\\tMeta+D,Ctrl+D\\tMeta+D,Do D\nE=none,none\n";
        assert_eq!(captured(&[], live, &Base::Shortcuts), "\n[kwin]\nB=Meta+X,Meta+B,Do B\nC=none,Meta+C\\,x,Do C\n");
    }

    #[test]
    fn a_shortcut_the_fragment_names_is_listed_when_it_differs_whatever_its_shape() {
        let frag = fragment("[kwin]\nA=Meta+A,Meta+A,Do A\n_k_friendly_name=KWin\n");
        let live = "[kwin]\nA=Meta+Z,Meta+A,Do A\n_k_friendly_name=Other\n";
        let want = "\n[kwin]\n# fragment: Meta+A,Meta+A,Do A\nA=Meta+Z,Meta+A,Do A\n# fragment: KWin\n_k_friendly_name=Other\n";
        assert_eq!(captured(&frag, live, &Base::Shortcuts), want);
    }

    #[test]
    fn an_unchanged_file_prints_nothing_and_a_changed_or_new_key_prints() {
        let saved = "[General]\nColorScheme=Dark\nFont=A\n\n[$Version]\nupdate_info=x\n";
        assert_eq!(since("[General]\nColorScheme=Dark\n", saved, saved), "");
        let live = "[General]\nColorScheme=Dark\nFont=B\nNew=1\n\n[$Version]\nupdate_info=x\n\n[A][B]\nk=2\n";
        assert_eq!(since("[General]\nColorScheme=Dark\n", saved, live), "\n[General]\nFont=B\nNew=1\n\n[A][B]\nk=2\n");
    }

    #[test]
    fn a_key_removed_since_the_copy_is_not_listed_and_a_fragment_key_that_differs_is() {
        let saved = "[General]\nColorScheme=Dark\nFont=A\n";
        assert_eq!(since("[General]\nColorScheme=Dark\n", saved, "[General]\nColorScheme=Dark\n"), "");
        assert_eq!(
            since("[General]\nColorScheme=Dark\n", saved, "[General]\nColorScheme=Mine\nFont=A\n"),
            "\n[General]\n# fragment: Dark\nColorScheme=Mine\n"
        );
    }

    #[test]
    fn link_writes_the_copy_and_a_dry_run_does_not() {
        let s = Sandbox::new();
        kde(&s, "[General]\nColorScheme=Dark\n");
        let copy = s.sys.paths.state.join("merged").join(RC);
        let mut dry = s.ctx("othala link");
        dry.dry_run = true;
        link(&dry, Vec::new()).unwrap();
        assert_eq!(s.read(&copy), None);
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        assert_eq!(s.read(&copy).as_deref(), Some("[General]\nColorScheme=Dark\n"));
    }

    #[test]
    fn a_file_without_a_copy_gets_one_line_and_no_keys() {
        let s = Sandbox::new();
        kde(&s, "[General]\nColorScheme=Dark\n");
        s.put(&s.home().join(RC), "[General]\nColorScheme=Mine\n");
        assert_eq!(
            report(&s.sys).unwrap(),
            "# ~/.config/kdeglobalsrc: no copy from a link yet; run `othala link` first\n"
        );
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        s.put(&s.home().join(RC), "[General]\nColorScheme=Mine\nNew=1\n");
        assert_eq!(
            report(&s.sys).unwrap(),
            "# ~/.config/kdeglobalsrc\n\n[General]\n# fragment: Dark\nColorScheme=Mine\nNew=1\n"
        );
    }

    #[test]
    fn capture_changes_nothing() {
        let s = Sandbox::new();
        kde(&s, "[General]\nColorScheme=Dark\n");
        let rc = s.home().join(RC);
        s.put(&rc, "[General]\nColorScheme=Mine\n");
        run(&s.ctx("othala kde capture"), &KdeCmd::Capture).unwrap();
        assert_eq!(s.read(&rc).as_deref(), Some("[General]\nColorScheme=Mine\n"));
        assert_eq!(s.read(&s.sys.paths.state.join("merged").join(RC)), None);
    }
}
