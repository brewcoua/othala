//! Merged JSON files: `modules/<layer>/<name>/merge/<path>` sets top-level keys
//! of `~/<path>`, which a program rewrites as it runs and so cannot be a link
//! into the checkout.

use anyhow::{Context, Result, bail};
use serde_json::{Map, Value};

use crate::error::hinted;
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

struct Target {
    loc: Loc,
    now: Map<String, Value>,
    merged: Map<String, Value>,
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

/// The target as it is now: `{}` when missing, a refusal for a link.
fn read_target(sys: &Sys, loc: &Loc) -> Result<(Map<String, Value>, u32)> {
    let Some(meta) = sys.fs.lstat(loc)? else { return Ok((Map::new(), 0o644)) };
    match meta.kind {
        Kind::File => {
            let text = sys.fs.read_string(loc)?.unwrap_or_default();
            Ok((object(sys, loc, &text)?, meta.mode))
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
            _ => bail!("{} is not a file; merge/ holds JSON files", sys.show(&loc)),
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
            let ours = object(sys, &loc, &sys.fs.read_string(&loc)?.unwrap_or_default())?;
            let loc = Loc::new(Root::Home, &rel)?;
            let at = if let Some(at) = targets.iter().position(|t| t.loc == loc) {
                at
            } else {
                let (now, mode) = read_target(sys, &loc)?;
                targets.push(Target { loc, merged: now.clone(), now, mode });
                targets.len() - 1
            };
            targets[at].merged.extend(ours);
        }
    }
    targets
        .into_iter()
        .filter(|t| t.now != t.merged)
        .map(|t| Ok(Pending { loc: t.loc, text: serde_json::to_string_pretty(&t.merged)? + "\n", mode: t.mode }))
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
}
