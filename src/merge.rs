//! Merged files: `modules/<layer>/<name>/merge/<path>` sets top-level keys (JSON)
//! or keys in their groups (`KConfig`, any name not ending in `.json`) of
//! `~/<path>`, which a program rewrites as it runs and so cannot be a link
//! into the checkout.

use std::collections::{BTreeMap, BTreeSet};

use anyhow::{Context, Result, bail};
use serde_json::{Map, Value};

use crate::error::hinted;
use crate::kconfig;
use crate::module::{self, Module};
use crate::names::ModuleName;
use crate::sys::{Kind, Loc, Root, Sys};
use crate::theme::local_toml::{self, LocalToml};
use crate::theme::read_json;
use crate::txn::Op;
use crate::txn::ops::fs::WriteFile;
use crate::ui::prompt::Prompter;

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

/// The `KConfig` fragments of `names`, by target path under `$HOME`; two modules naming one target
/// are joined in order.
pub fn kconfig_fragments(sys: &Sys, names: &[ModuleName]) -> Result<BTreeMap<String, Vec<kconfig::Entry>>> {
    let all = module::all(sys)?;
    let mut out: BTreeMap<String, Vec<kconfig::Entry>> = BTreeMap::new();
    for name in names {
        for (rel, loc) in files(sys, module::find(&all, name)?)? {
            if std::path::Path::new(&rel).extension().is_some_and(|e| e == "json") {
                continue;
            }
            let text = sys.fs.read_string(&loc)?.unwrap_or_default();
            out.entry(rel).or_default().extend(kconfig::parse(&sys.show(&loc), &text)?);
        }
    }
    Ok(out)
}

/// Where the copy of the merged `KConfig` target `rel` (a path under `$HOME`) is kept.
pub fn snapshot_loc(rel: &str) -> Result<Loc> {
    Ok(Loc::new(Root::State, &format!("merged/{rel}"))?)
}

/// What othala last wrote for each merged key, by target path under `$HOME`.
type Record = BTreeMap<String, BTreeMap<String, String>>;

fn record_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "merged.json")?)
}

/// The keys of `target` (a path under `$HOME`) listed in local.toml's `[merge.keep]`.
pub fn kept(sys: &Sys, target: &str) -> Result<BTreeSet<String>> {
    Ok(keep_list(&LocalToml::read(sys)?, target))
}

fn keep_list(local: &LocalToml, target: &str) -> BTreeSet<String> {
    let merge = local.section("merge");
    let keys = merge.get("keep").and_then(|k| k.get(target)).and_then(Value::as_array);
    keys.into_iter().flatten().filter_map(Value::as_str).map(str::to_owned).collect()
}

/// A key changed by hand since othala last wrote it.
pub struct Edit {
    pub target: Loc,
    pub key: String,
    /// The value in the file, `None` when the key was removed.
    pub yours: Option<String>,
    pub ours: String,
}

#[derive(Clone, Copy)]
pub enum Choice {
    /// Leave the key alone this run.
    Keep,
    /// Leave it alone and add it to `[merge.keep]`.
    KeepAlways,
    /// Write the module's value.
    Take,
}

/// The copies to write: each `KConfig` target as merged, where it differs from the copy kept.
fn snapshots(sys: &Sys, targets: &[Target]) -> Result<Vec<(Loc, String)>> {
    let mut out = Vec::new();
    for t in targets {
        if let Content::Kconfig(text) = &t.merged {
            let at = snapshot_loc(t.loc.rel_str())?;
            if sys.fs.read_string(&at)?.as_deref() != Some(text) {
                out.push((at, text.clone()));
            }
        }
    }
    Ok(out)
}

/// The writes `link` makes for merged files: the targets, the record, and local.toml when a key is
/// kept for good.
pub struct Plan {
    pub files: Vec<Pending>,
    /// The keys asked about, whatever the answer.
    pub edits: Vec<Edit>,
    record: Option<String>,
    /// Copies of the merged `KConfig` targets as they stand after this run, where they differ from
    /// the copy kept: what `othala kde capture` compares the live file with.
    snapshots: Vec<(Loc, String)>,
    /// local.toml with the keys kept for good added. A caller that also writes local.toml takes
    /// this and builds on it.
    pub local: Option<String>,
}

impl Plan {
    pub fn ops(&self) -> Result<Vec<Op>> {
        let mut ops: Vec<Op> = self.files.iter().map(Pending::op).collect();
        if let Some(text) = &self.record {
            ops.push(WriteFile::new(record_loc()?, text.clone(), 0o644).into());
        }
        for (loc, text) in &self.snapshots {
            ops.push(WriteFile::new(loc.clone(), text.clone(), 0o644).into());
        }
        if let Some(text) = &self.local {
            ops.push(WriteFile::new(local_toml::loc()?, text.clone(), 0o644).into());
        }
        Ok(ops)
    }
}

/// Asks about each edit in a terminal. Anywhere else, or with `--yes`, the hand edit is kept: that
/// loses nothing, and taking ours is the choice that would.
pub fn asker<'a>(sys: &'a Sys, prompt: &'a Prompter) -> impl FnMut(&Edit) -> Result<Choice> + 'a {
    move |e| {
        let at = format!("{} {}", sys.show(&e.target), e.key);
        let yours = e.yours.as_deref().unwrap_or("(removed)");
        if !prompt.is_interactive() {
            tracing::warn!(
                "{at} was changed by hand ({yours}), so it is kept; othala link asks about it in a terminal"
            );
            return Ok(Choice::Keep);
        }
        let options =
            vec![format!("keep yours: {yours}"), "keep yours always".to_owned(), format!("take ours: {}", e.ours)];
        let picked = prompt.select(&format!("{at} was changed by hand"), options.clone(), 0)?;
        Ok(match options.iter().position(|o| *o == picked) {
            Some(1) => Choice::KeepAlways,
            Some(2) => Choice::Take,
            _ => Choice::Keep,
        })
    }
}

/// The writes that bring each target in `modules` up to the module's keys. Two modules naming the
/// same target merge in order. A key changed by hand since othala last wrote it goes to `ask`;
/// a key in `[merge.keep]` is left alone.
pub fn plan(sys: &Sys, names: &[ModuleName], ask: &mut dyn FnMut(&Edit) -> Result<Choice>) -> Result<Plan> {
    let all = module::all(sys)?;
    let old: Record = read_json(sys, &record_loc()?)?.map(serde_json::from_value).transpose()?.unwrap_or_default();
    let mut record = old.clone();
    let mut local = LocalToml::read(sys)?;
    let mut keep_added = false;
    let mut edits = Vec::new();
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
            let target = targets[at].loc.clone();
            let keep = keep_list(&local, &rel);
            let written = record.entry(rel.clone()).or_default();
            let mut decide = |id: &str, ours: &str, yours: Option<String>| -> Result<bool> {
                if keep.contains(id) {
                    return Ok(false);
                }
                let last = written.get(id);
                if yours.as_deref() == Some(ours) || last.is_none() || yours.as_ref() == last {
                    written.insert(id.to_owned(), ours.to_owned());
                    return Ok(true);
                }
                let edit = Edit { target: target.clone(), key: id.to_owned(), yours, ours: ours.to_owned() };
                let choice = ask(&edit)?;
                edits.push(edit);
                Ok(match choice {
                    Choice::Keep => false,
                    Choice::KeepAlways => {
                        written.remove(id);
                        let mut ids = keep_list(&local, &rel);
                        ids.insert(id.to_owned());
                        local.set_path(
                            &["merge", "keep", &rel],
                            &Value::Array(ids.into_iter().map(Value::from).collect()),
                        )?;
                        keep_added = true;
                        false
                    }
                    Choice::Take => {
                        written.insert(id.to_owned(), ours.to_owned());
                        true
                    }
                })
            };
            let t = &mut targets[at];
            match (&mut t.merged, &t.now, ours) {
                (Content::Json(merged), Content::Json(now), Ours::Json(ours)) => {
                    for (k, v) in ours {
                        if decide(&k, &v.to_string(), now.get(&k).map(Value::to_string))? {
                            merged.insert(k, v);
                        }
                    }
                }
                (Content::Kconfig(merged), Content::Kconfig(now), Ours::Kconfig(ours)) => {
                    let mut take = Vec::new();
                    for e in ours {
                        if decide(&e.id(), e.value(), kconfig::current(now, &e))? {
                            take.push(e);
                        }
                    }
                    *merged = kconfig::merge(&shown, merged, &take)?;
                }
                _ => unreachable!("a target's kind follows its name"),
            }
        }
    }
    record.retain(|_, keys| !keys.is_empty());
    let snapshots = snapshots(sys, &targets)?;
    let files = targets
        .into_iter()
        .filter(|t| t.now != t.merged)
        .map(|t| {
            let text = match t.merged {
                Content::Json(m) => serde_json::to_string_pretty(&m)? + "\n",
                Content::Kconfig(text) => text,
            };
            Ok(Pending { loc: t.loc, text, mode: t.mode })
        })
        .collect::<Result<_>>()?;
    let record = (record != old).then(|| serde_json::to_string_pretty(&record).map(|t| t + "\n")).transpose()?;
    let local = keep_added.then(|| local.render());
    Ok(Plan { files, edits, record, snapshots, local })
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

    /// The plan for `module`, answering every question with `choice`.
    fn planned(s: &Sandbox, module: &str, choice: Choice) -> Plan {
        plan(&s.sys, &[module.try_into().unwrap()], &mut |_| Ok(choice)).unwrap()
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
        assert!(planned(&s, "pi", Choice::Keep).files.is_empty());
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

    pub const RC: &str = ".config/kdeglobalsrc";

    pub fn kde(s: &Sandbox, fragment: &str) {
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
        assert!(planned(&s, "kde", Choice::Keep).files.is_empty());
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

    /// A kde module linked once, then `ColorScheme` set by hand.
    fn edited(s: &Sandbox) -> std::path::PathBuf {
        kde(s, "[General]\nColorScheme=Dark\nFont=A\n");
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        let rc = s.home().join(RC);
        s.put(&rc, "[General]\nColorScheme=Mine\nFont=A\n");
        rc
    }

    fn run(s: &Sandbox, p: &Plan) {
        let mut txn = crate::txn::Txn::new(&s.sys, "link", "test", false);
        txn.extend(p.ops().unwrap());
        txn.run().unwrap();
    }

    #[test]
    fn a_hand_edit_is_asked_about_and_kept_or_taken() {
        let s = Sandbox::new();
        let rc = edited(&s);
        let p = planned(&s, "kde", Choice::Keep);
        assert!(p.files.is_empty());
        let e = &p.edits[0];
        assert_eq!(
            (e.key.as_str(), e.yours.as_deref(), e.ours.as_str()),
            ("[General] ColorScheme", Some("Mine"), "Dark")
        );
        assert_eq!(p.edits.len(), 1, "Font was not touched");

        run(&s, &planned(&s, "kde", Choice::Take));
        assert_eq!(s.read(&rc).as_deref(), Some("[General]\nColorScheme=Dark\nFont=A\n"));
        assert!(planned(&s, "kde", Choice::Keep).edits.is_empty(), "taken, so the record matches again");
    }

    #[test]
    fn a_key_kept_always_goes_to_local_toml_and_is_not_asked_again() {
        let s = Sandbox::new();
        let rc = edited(&s);
        run(&s, &planned(&s, "kde", Choice::KeepAlways));
        let local = s.read(&s.sys.paths.config.join("local.toml")).unwrap();
        assert!(local.contains("[merge.keep]\n\".config/kdeglobalsrc\" = [\"[General] ColorScheme\"]"), "{local}");
        assert!(local.contains("enabled = [\"kde\"]"), "{local}");
        s.put(&s.repo().join("modules/tools/kde/merge").join(RC), "[General]\nColorScheme=Other\nFont=B\n");
        let p = planned(&s, "kde", Choice::Take);
        assert!(p.edits.is_empty());
        run(&s, &p);
        assert_eq!(s.read(&rc).as_deref(), Some("[General]\nColorScheme=Mine\nFont=B\n"));
    }

    #[test]
    fn without_a_terminal_link_keeps_the_hand_edit() {
        let s = Sandbox::new();
        let rc = edited(&s);
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        assert_eq!(s.read(&rc).as_deref(), Some("[General]\nColorScheme=Mine\nFont=A\n"));
    }

    #[test]
    fn a_removed_key_is_a_hand_edit_and_a_json_key_is_compared_as_json() {
        let s = Sandbox::new();
        let rc = edited(&s);
        s.put(&rc, "[General]\nFont=A\n");
        assert_eq!(planned(&s, "kde", Choice::Keep).edits[0].yours, None);

        let s = Sandbox::new();
        pi(&s);
        link(&s.ctx("othala link"), Vec::new()).unwrap();
        s.put(&target(&s), "{\n  \"theme\": \"dark\",\n  \"packages\": [\"a\", \"b\"]\n}\n");
        let p = planned(&s, "pi", Choice::Keep);
        assert_eq!(p.edits.len(), 1, "theme is unchanged, only its spacing differs");
        assert_eq!(p.edits[0].yours.as_deref(), Some(r#"["a","b"]"#));
    }
}
