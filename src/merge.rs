//! Merged files: `modules/<layer>/<name>/merge/<path>` sets top-level keys (JSON)
//! or keys in their groups (`KConfig`, any name not ending in `.json`) of
//! `~/<path>`, which a program rewrites as it runs and so cannot be a link
//! into the checkout.

use anyhow::{Context, Result, bail};
use serde_json::{Map, Value};

use crate::error::hinted;
use crate::kconfig;
use crate::module::{self, Module};
use crate::names::ModuleName;
use crate::sys::{Kind, Loc, Root, Sys};
use crate::txn::Op;
use crate::txn::ops::fs::WriteFile;

/// A target file that `link` would write.
pub struct Pending {
    pub loc: Loc,
    text: String,
    mode: u32,
}

impl Pending {
    pub fn op(&self) -> Op {
        WriteFile::new(self.loc.clone(), self.text.clone(), self.mode).into()
    }
}

/// A target's content: top-level keys for a `.json` path, text for `KConfig`.
#[derive(Clone, PartialEq)]
enum Content {
    Json(Map<String, Value>),
    Kconfig(String),
}

/// What one module file sets.
enum Ours {
    Json(Map<String, Value>),
    Kconfig(Vec<kconfig::Entry>),
}

struct Target {
    loc: Loc,
    now: Content,
    merged: Content,
    mode: u32,
}

fn object(sys: &Sys, loc: &Loc, text: &str) -> Result<Map<String, Value>> {
    let shown = sys.show(loc);
    match serde_json::from_str(text).with_context(|| format!("{shown} is not JSON"))? {
        Value::Object(o) => Ok(o),
        _ => Err(hinted(
            format!("{shown} is not a JSON object"),
            "othala merges top-level keys only; fix or remove the file",
        )),
    }
}

/// The target as it is now: empty when missing, a refusal for a link.
fn read_target(sys: &Sys, loc: &Loc, json: bool) -> Result<(Content, u32)> {
    let Some(meta) = sys.fs.lstat(loc)? else {
        let empty = if json { Content::Json(Map::new()) } else { Content::Kconfig(String::new()) };
        return Ok((empty, 0o644));
    };
    match meta.kind {
        Kind::File => {
            let text = sys.fs.read_string(loc)?.unwrap_or_default();
            let content = if json { Content::Json(object(sys, loc, &text)?) } else { Content::Kconfig(text) };
            Ok((content, meta.mode))
        }
        Kind::Symlink => Err(hinted(
            format!(
                "{} is a link, and the program that owns it would write through it into the checkout",
                sys.show(loc)
            ),
            "move the link aside (rm it, or copy its content over it) and run othala link again",
        )),
        _ => bail!("{} is not a file", sys.show(loc)),
    }
}

/// The files of `m`'s `merge/`, as the path under `$HOME` each one targets and
/// where it is.
fn files(sys: &Sys, m: &Module) -> Result<Vec<(String, Loc)>> {
    let top = m.merge_dir()?;
    let mut out = Vec::new();
    for (loc, meta) in sys.fs.walk(&top)? {
        match meta.kind {
            Kind::Dir => {}
            Kind::File => {
                let rel = loc.rel_str().strip_prefix(top.rel_str()).unwrap_or_default().trim_start_matches('/');
                out.push((rel.to_owned(), loc));
            }
            _ => bail!("{} is not a file; merge/ holds files", sys.show(&loc)),
        }
    }
    Ok(out)
}

/// What `m` merges into, relative to `$HOME`.
pub fn targets(sys: &Sys, m: &Module) -> Result<Vec<String>> {
    Ok(files(sys, m)?.into_iter().map(|f| f.0).collect())
}

/// The writes that bring each target in `modules` up to the module's keys.
/// Two modules naming the same target merge in order.
pub fn plan(sys: &Sys, names: &[ModuleName]) -> Result<Vec<Pending>> {
    let all = module::all(sys)?;
    let mut targets: Vec<Target> = Vec::new();
    for name in names {
        for (rel, loc) in files(sys, module::find(&all, name)?)? {
            let text = sys.fs.read_string(&loc)?.unwrap_or_default();
            let json = std::path::Path::new(&rel).extension().is_some_and(|e| e == "json");
            let ours = if json {
                Ours::Json(object(sys, &loc, &text)?)
            } else {
                Ours::Kconfig(kconfig::parse(&sys.show(&loc), &text)?)
            };
            let loc = Loc::new(Root::Home, &rel)?;
            let at = if let Some(at) = targets.iter().position(|t| t.loc == loc) {
                at
            } else {
                let (now, mode) = read_target(sys, &loc, json)?;
                targets.push(Target { loc, merged: now.clone(), now, mode });
                targets.len() - 1
            };
            let shown = sys.show(&targets[at].loc);
            match (&mut targets[at].merged, ours) {
                (Content::Json(merged), Ours::Json(ours)) => merged.extend(ours),
                (Content::Kconfig(merged), Ours::Kconfig(ours)) => *merged = kconfig::merge(&shown, merged, &ours)?,
                _ => unreachable!("a target's kind follows its name"),
            }
        }
    }
    targets
        .into_iter()
        .filter(|t| t.now != t.merged)
        .map(|t| {
            let text = match t.merged {
                Content::Json(m) => serde_json::to_string_pretty(&m)? + "\n",
                Content::Kconfig(text) => text,
            };
            Ok(Pending { loc: t.loc, text, mode: t.mode })
        })
        .collect()
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::cmd::link::link;
    use crate::testing::Sandbox;

    pub const TARGET: &str = ".pi/agent/settings.json";

    /// An enabled module `pi` that sets `theme` and `packages`.
    pub fn pi(s: &Sandbox) {
        let dir = s.repo().join("modules/tools/pi");
        s.put(&dir.join("module.json"), r#"{"label":"x","description":"d"}"#);
        s.put(&dir.join("merge").join(TARGET), r#"{"theme":"dark","packages":["a"]}"#);
        s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"pi\"]\n");
    }

    fn target(s: &Sandbox) -> std::path::PathBuf {
        s.home().join(TARGET)
    }

    #[test]
    fn link_keeps_the_keys_the_module_leaves_out_and_a_second_link_changes_nothing() {
        let s = Sandbox::new();
        pi(&s);
        s.put(&target(&s), r#"{"defaultModel":"x","theme":"light"}"#);
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        let want = "{\n  \"defaultModel\": \"x\",\n  \"theme\": \"dark\",\n  \"packages\": [\n    \"a\"\n  ]\n}\n";
        assert_eq!(s.read(&target(&s)).as_deref(), Some(want));
        assert!(plan(&s.sys, &["pi".try_into().unwrap()]).unwrap().is_empty());
    }

    #[test]
    fn a_changed_module_key_is_written() {
        let s = Sandbox::new();
        pi(&s);
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        s.put(&s.repo().join("modules/tools/pi/merge").join(TARGET), r#"{"theme":"mauve","packages":["a"]}"#);
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        let got: Value = serde_json::from_str(&s.read(&target(&s)).unwrap()).unwrap();
        assert_eq!(got["theme"], "mauve");
    }

    #[test]
    fn a_missing_target_is_created() {
        let s = Sandbox::new();
        pi(&s);
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        assert!(s.read(&target(&s)).unwrap().contains("\"theme\": \"dark\""));
    }

    #[test]
    fn a_symlink_or_a_non_object_target_is_refused() {
        let s = Sandbox::new();
        pi(&s);
        s.put(&s.home().join("real.json"), "{}");
        s.put(&s.home().join(".pi/agent/keep"), "");
        s.symlink("../../real.json", &target(&s));
        let e = link(&s.ctx("othala link"), Vec::new()).unwrap_err();
        assert!(format!("{e:#}").contains("is a link"), "{e:#}");
        let s = Sandbox::new();
        pi(&s);
        s.put(&target(&s), "[1]");
        let e = link(&s.ctx("othala link"), Vec::new()).unwrap_err();
        assert!(format!("{e:#}").contains("not a JSON object"), "{e:#}");
        assert_eq!(s.read(&target(&s)).as_deref(), Some("[1]"));
    }

    const RC: &str = ".config/kdeglobalsrc";

    fn kde(s: &Sandbox, fragment: &str) {
        let dir = s.repo().join("modules/tools/kde");
        s.put(&dir.join("module.json"), r#"{"label":"x","description":"d"}"#);
        s.put(&dir.join("merge").join(RC), fragment);
        s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"kde\"]\n");
    }

    #[test]
    fn a_kconfig_fragment_merges_keeps_hand_edits_and_a_second_link_writes_nothing() {
        let s = Sandbox::new();
        kde(&s, "[General]\nColorScheme=Dark\n");
        let rc = s.home().join(RC);
        s.put(&rc, "[General]\nColorScheme=Light\nMine = 1\n\n[Hand]\nx=y\n");
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        let want = "[General]\nColorScheme=Dark\nMine = 1\n\n[Hand]\nx=y\n";
        assert_eq!(s.read(&rc).as_deref(), Some(want));
        assert!(plan(&s.sys, &["kde".try_into().unwrap()]).unwrap().is_empty());
    }

    #[test]
    fn a_missing_kconfig_target_is_created_and_a_link_is_refused() {
        let s = Sandbox::new();
        kde(&s, "[General]\nColorScheme=Dark\n");
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        assert_eq!(s.read(&s.home().join(RC)).as_deref(), Some("[General]\nColorScheme=Dark\n"));
        let s = Sandbox::new();
        kde(&s, "[General]\nColorScheme=Dark\n");
        s.put(&s.home().join("real"), "");
        s.symlink("../real", &s.home().join(RC));
        let e = link(&s.ctx("othala link"), Vec::new()).unwrap_err();
        assert!(format!("{e:#}").contains("is a link"), "{e:#}");
    }
}
