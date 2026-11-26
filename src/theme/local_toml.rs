//! `~/.config/othala/local.toml`, this machine's configuration (config repo SPECS.md §9).
//!
//! Parsed with `toml_edit`, so writing the `[overrides]` sections back keeps
//! everything else in the file as it was, comments included, and the
//! comments inside `[overrides]` too.

use anyhow::{Context, Result, bail};
use serde_json::{Map, Value};
use toml_edit::{Array, DocumentMut, InlineTable, Item, Key, Table, value};

use crate::sys::{Loc, Root, Sys};

pub const HEADER: &str = "# othala machine configuration (config repo SPECS.md §9).\n# The [overrides] sections below are written by \"othala theme set\".\n";

pub fn loc() -> Result<Loc> {
    Ok(Loc::new(Root::Config, "local.toml")?)
}

/// The file, parsed. An absent file is an empty document.
pub struct LocalToml {
    pub doc: DocumentMut,
    /// Whether the file exists: a new one starts with [`HEADER`].
    pub exists: bool,
}

impl LocalToml {
    pub fn read(sys: &Sys) -> Result<Self> {
        let loc = loc()?;
        let Some(text) = sys.fs.read_string(&loc)? else {
            return Ok(Self { doc: DocumentMut::new(), exists: false });
        };
        let doc = text.parse::<DocumentMut>().with_context(|| {
            format!(
                "could not read {}; see config repo SPECS.md §9 for the supported syntax",
                sys.fs.abs(&loc).display()
            )
        })?;
        Ok(Self { doc, exists: true })
    }

    pub fn parse(text: &str) -> Result<Self> {
        Ok(Self { doc: text.parse()?, exists: true })
    }

    /// The machine's base preset, `preset = "…"`; `theme = "…"`, its name
    /// before presets replaced themes, is read the same.
    pub fn preset(&self) -> Option<String> {
        ["preset", "theme"].iter().find_map(|k| self.doc.get(k).and_then(Item::as_str)).map(str::to_owned)
    }

    /// `[update] require_signed = true`: pulls must land on a commit
    /// `git verify-commit` accepts.
    pub fn require_signed(&self) -> bool {
        self.doc.get("update").and_then(|u| u.get("require_signed")).and_then(Item::as_bool).unwrap_or(false)
    }

    /// `[overrides]` and `[overrides.*]`, as JSON. `match_wallpaper`, which
    /// went with matugen, is left out, and the next `othala theme set` writes
    /// the file without it.
    pub fn overrides(&self) -> Value {
        match self.doc.get("overrides") {
            Some(item) => {
                let mut v = item_to_json(item);
                if let Some(m) = v.as_object_mut() {
                    m.remove("match_wallpaper");
                }
                v
            }
            None => Value::Object(Map::new()),
        }
    }

    /// A table of the file (`[merge]`), subtables included, as
    /// JSON; empty when there is none.
    pub fn section(&self, name: &str) -> Value {
        match self.doc.get(name) {
            Some(item) => item_to_json(item),
            None => Value::Object(Map::new()),
        }
    }

    /// Put a scalar at a path of tables (`["modules", "enabled"]`),
    /// making the tables as needed. The rest of the file, comments included,
    /// stays as it is.
    pub fn set_path(&mut self, path: &[&str], v: &Value) -> Result<()> {
        put(self.doc.as_table_mut(), path, json_to_value(v)?);
        Ok(())
    }

    /// Remove the key at a path of tables, and the tables it leaves empty.
    pub fn unset_path(&mut self, path: &[&str]) {
        remove(self.doc.as_table_mut(), path);
    }

    /// The tables `othala desktop` used to keep, which System Settings owns now.
    pub fn dropped_tables(&self) -> Vec<&'static str> {
        ["input", "idle"].into_iter().filter(|t| self.doc.contains_key(t)).collect()
    }

    /// The file as it will be written: a new one starts with [`HEADER`].
    pub fn render(&self) -> String {
        let doc = self.doc.to_string();
        if self.exists { doc } else { HEADER.to_owned() + &doc }
    }

    /// The file with its overrides replaced by `new`, and `preset` pointed at
    /// `base` when given. Keys that stay keep their place and comments; new
    /// ones are appended; emptied tables go. A legacy `theme` key is written
    /// back as `preset`.
    pub fn render_with(&self, new: &Map<String, Value>, base: Option<&str>) -> Result<String> {
        if !self.exists {
            return Ok(fresh(new, base));
        }
        let mut doc = self.doc.clone();
        set_preset(&mut doc, base);
        // What precedes the first [overrides…] header is the end of the rest
        // of the file (its header comment, typically), not part of the
        // overrides: it stays in front of whichever header comes first now,
        // or at the end when there is none left.
        let lead = take_lead(&mut doc);
        if new.is_empty() {
            doc.remove("overrides");
            let mut trailing = doc.trailing().as_str().unwrap_or_default().to_owned();
            trailing.push_str(&lead);
            doc.set_trailing(trailing);
        } else {
            if !doc.contains_key("overrides") || !doc["overrides"].is_table() {
                let mut t = Table::new();
                t.decor_mut().set_prefix("\n");
                doc.insert("overrides", Item::Table(t));
            }
            let t = doc["overrides"].as_table_mut().unwrap_or_else(|| unreachable!());
            sync_table(t, new, true)?;
            if !lead.is_empty()
                && let Some(first) = first_header(&mut doc)
            {
                first.decor_mut().set_prefix(lead);
            }
        }
        let mut s = doc.to_string();
        let trimmed = s.trim_end().len();
        s.truncate(trimmed);
        s.push('\n');
        Ok(s)
    }
}

/// A table with values prints its own header; one with only subtables does not.
fn tidy(t: &mut Table) {
    let values = t.iter().any(|(_, i)| !i.is_table());
    t.set_implicit(!values);
}

fn put(t: &mut Table, path: &[&str], new: toml_edit::Value) {
    match path {
        [] => {}
        [last] => match t.get_mut(last).and_then(Item::as_value_mut) {
            // Keep the comment after the old value.
            Some(old) => {
                let decor = old.decor().clone();
                *old = new;
                *old.decor_mut() = decor;
            }
            None => {
                t.insert(last, Item::Value(new));
            }
        },
        [first, rest @ ..] => {
            if !t.get(first).is_some_and(Item::is_table) {
                let mut sub = Table::new();
                sub.decor_mut().set_prefix("\n");
                t.insert(first, Item::Table(sub));
            }
            if let Some(sub) = t.get_mut(first).and_then(Item::as_table_mut) {
                put(sub, rest, new);
                tidy(sub);
            }
        }
    }
}

fn remove(t: &mut Table, path: &[&str]) {
    match path {
        [] => {}
        [last] => {
            t.remove(last);
        }
        [first, rest @ ..] => {
            let Some(sub) = t.get_mut(first).and_then(Item::as_table_mut) else { return };
            remove(sub, rest);
            if sub.is_empty() {
                t.remove(first);
            } else {
                tidy(sub);
            }
        }
    }
}

/// Move a legacy `theme` key to `preset`, its comments with it, and point
/// `preset` at `base` when given.
fn set_preset(doc: &mut DocumentMut, base: Option<&str>) {
    if let Some((key, item)) = doc.remove_entry("theme")
        && !doc.contains_key("preset")
    {
        doc.insert_formatted(&Key::new("preset").with_leaf_decor(key.leaf_decor().clone()), item);
    }
    let Some(base) = base else { return };
    // Keep the comment after an old value.
    if let Some(old) = doc.get_mut("preset").and_then(Item::as_value_mut) {
        let decor = old.decor().clone();
        *old = base.into();
        *old.decor_mut() = decor;
        return;
    }
    // A file of only comments: they stay in front of its first key.
    let lead = if doc.is_empty() { doc.trailing().as_str().unwrap_or_default().to_owned() } else { String::new() };
    if !lead.is_empty() {
        doc.set_trailing("");
    }
    doc.insert_formatted(&Key::new("preset").with_leaf_decor(toml_edit::Decor::new(lead, " ")), value(base));
}

/// The prefix of the first [overrides…] header in the file, taken off it.
fn take_lead(doc: &mut DocumentMut) -> String {
    let Some(first) = first_header(doc) else { return String::new() };
    let lead = first.decor().prefix().and_then(|p| p.as_str()).unwrap_or_default().to_owned();
    first.decor_mut().set_prefix("\n");
    lead
}

/// The [overrides…] table whose header comes first in the file.
fn first_header(doc: &mut DocumentMut) -> Option<&mut Table> {
    let t = doc.get_mut("overrides").and_then(Item::as_table_mut)?;
    let own = (!t.is_implicit()).then(|| t.position()).flatten();
    let sub = t.iter().filter_map(|(k, i)| Some((i.as_table()?.position()?, k.to_owned()))).min();
    match (own, sub) {
        (Some(o), Some((p, _))) if o <= p => Some(t),
        (Some(_), None) => Some(t),
        (_, Some((_, k))) => t.get_mut(&k).and_then(Item::as_table_mut),
        (None, None) => (!t.is_implicit()).then_some(t),
    }
}

/// A new file: the header, the preset, then the sections, as the bash wrote them.
fn fresh(new: &Map<String, Value>, base: Option<&str>) -> String {
    let preset = base.map_or_else(String::new, |b| format!("preset = {}\n", toml_value(&Value::from(b))));
    HEADER.to_owned() + &preset + &sections(new)
}

/// `[overrides]` and `[overrides.*]` as a new file writes them, after a
/// blank line; nothing when there are none.
pub fn sections(new: &Map<String, Value>) -> String {
    let mut s = String::new();
    if new.is_empty() {
        return s;
    }
    let mut lines: Vec<String> = Vec::new();
    let flat: Vec<_> = new.iter().filter(|(_, v)| !v.is_object()).collect();
    if !flat.is_empty() {
        lines.push("[overrides]".into());
        lines.extend(flat.iter().map(|(k, v)| format!("{} = {}", key(k), toml_value(v))));
    }
    for (k, v) in new.iter().filter(|(_, v)| v.is_object()) {
        if !lines.is_empty() {
            lines.push(String::new());
        }
        lines.push(format!("[overrides.{}]", key(k)));
        if let Value::Object(m) = v {
            lines.extend(m.iter().map(|(k, v)| format!("{} = {}", key(k), toml_value(v))));
        }
    }
    s.push('\n');
    for l in lines {
        s.push_str(&l);
        s.push('\n');
    }
    s
}

/// A key as TOML writes it: bare when it can be.
fn key(k: &str) -> String {
    toml_edit::Key::new(k).display_repr().into_owned()
}

fn toml_value(v: &Value) -> String {
    json_to_value(v).map(|v| v.to_string().trim().to_owned()).unwrap_or_default()
}

/// Make `t` hold exactly `want`, keeping what is unchanged in place.
fn sync_table(t: &mut Table, want: &Map<String, Value>, top: bool) -> Result<()> {
    let gone: Vec<String> = t.iter().map(|(k, _)| k.to_owned()).filter(|k| !want.contains_key(k)).collect();
    for k in gone {
        t.remove(&k);
    }
    for (k, v) in want {
        match v {
            Value::Object(m) if top => {
                if !t.get(k).is_some_and(Item::is_table) {
                    let mut sub = Table::new();
                    sub.decor_mut().set_prefix("\n");
                    t.insert(k, Item::Table(sub));
                }
                let sub = t[k.as_str()].as_table_mut().unwrap_or_else(|| unreachable!());
                sync_table(sub, m, false)?;
            }
            _ => {
                if t.get(k).map(item_to_json).as_ref() == Some(v) {
                    continue;
                }
                let new = json_to_value(v)?;
                match t.get_mut(k).and_then(Item::as_value_mut) {
                    // Keep the comment after the old value.
                    Some(old) => {
                        let decor = old.decor().clone();
                        *old = new;
                        *old.decor_mut() = decor;
                    }
                    None => {
                        t.insert(k, Item::Value(new));
                    }
                }
            }
        }
    }
    // A table left with only subtables has no header of its own, as the
    // bash writer did it.
    if top {
        let has_values = t.iter().any(|(_, i)| !i.is_table());
        if has_values && t.is_implicit() {
            // A header that appears prints before its subtables.
            let first = t.iter().filter_map(|(_, i)| i.as_table()?.position()).min();
            if let Some(p) = first {
                t.set_position(Some(p));
            }
        }
        t.set_implicit(!has_values);
    }
    Ok(())
}

fn item_to_json(item: &Item) -> Value {
    match item {
        Item::None => Value::Null,
        Item::Value(v) => value_to_json(v),
        Item::Table(t) => Value::Object(t.iter().map(|(k, v)| (k.to_owned(), item_to_json(v))).collect()),
        Item::ArrayOfTables(a) => Value::Array(
            a.iter().map(|t| Value::Object(t.iter().map(|(k, v)| (k.to_owned(), item_to_json(v))).collect())).collect(),
        ),
    }
}

fn value_to_json(v: &toml_edit::Value) -> Value {
    use toml_edit::Value as T;
    match v {
        T::String(s) => Value::String(s.value().clone()),
        T::Integer(i) => Value::from(*i.value()),
        T::Float(f) => serde_json::Number::from_f64(*f.value()).map_or(Value::Null, Value::Number),
        T::Boolean(b) => Value::Bool(*b.value()),
        T::Datetime(d) => Value::String(d.value().to_string()),
        T::Array(a) => Value::Array(a.iter().map(value_to_json).collect()),
        T::InlineTable(t) => Value::Object(t.iter().map(|(k, v)| (k.to_owned(), value_to_json(v))).collect()),
    }
}

fn json_to_value(v: &Value) -> Result<toml_edit::Value> {
    Ok(match v {
        Value::Null => bail!("TOML has no null"),
        Value::Bool(b) => (*b).into(),
        Value::Number(n) => match n.as_i64() {
            Some(i) => i.into(),
            None => n.as_f64().unwrap_or_default().into(),
        },
        Value::String(s) => s.as_str().into(),
        Value::Array(a) => {
            let mut arr = Array::new();
            for x in a {
                arr.push(json_to_value(x)?);
            }
            toml_edit::Value::Array(arr)
        }
        Value::Object(m) => {
            let mut t = InlineTable::new();
            for (k, x) in m {
                t.insert(k, json_to_value(x)?);
            }
            toml_edit::Value::InlineTable(t)
        }
    })
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn obj(v: Value) -> Map<String, Value> {
        match v {
            Value::Object(m) => m,
            _ => Map::new(),
        }
    }

    #[test]
    fn reads_overrides_and_the_base_preset() {
        let t = LocalToml::parse(
            "preset = \"ember\"\n\n[overrides]\nscheme = \"x\"\n\n[overrides.shape]\nradius = 4\nopacity = 0.85\n",
        )
        .unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(t.preset().as_deref(), Some("ember"));
        assert_eq!(t.overrides(), json!({ "scheme": "x", "shape": { "radius": 4, "opacity": 0.85 } }));
    }

    #[test]
    fn match_wallpaper_from_before_plasma_is_not_an_override() {
        let t =
            LocalToml::parse("[overrides]\nscheme = \"x\"\nmatch_wallpaper = true\n").unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(t.overrides(), json!({ "scheme": "x" }));
    }

    #[test]
    fn a_new_file_is_written_as_the_bash_wrote_it() {
        let t = LocalToml { doc: DocumentMut::new(), exists: false };
        let s = t
            .render_with(
                &obj(json!({ "shape": { "radius": 4 }, "match_wallpaper": false, "colors": { "primary": "#ff0066" } })),
                None,
            )
            .unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(
            s,
            format!(
                "{HEADER}\n[overrides]\nmatch_wallpaper = false\n\n[overrides.shape]\nradius = 4\n\n[overrides.colors]\nprimary = \"#ff0066\"\n"
            )
        );
        let s = t.render_with(&obj(json!({ "shape": { "radius": 4 } })), None).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(s, format!("{HEADER}\n[overrides.shape]\nradius = 4\n"));
    }

    #[test]
    fn editing_keeps_comments_and_order() {
        let src = "# mine\nlook = \"ember\" # default\n\n[overrides.shape]\n# rounder\nradius = 4 # px\n";
        let t = LocalToml::parse(src).unwrap_or_else(|e| panic!("{e}"));
        let s = t
            .render_with(&obj(json!({ "shape": { "radius": 8 }, "colors": { "primary": "#ff0066" } })), None)
            .unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(
            s,
            "# mine\nlook = \"ember\" # default\n\n[overrides.shape]\n# rounder\nradius = 8 # px\n\n[overrides.colors]\nprimary = \"#ff0066\"\n"
        );
        let s = t.render_with(&Map::new(), None).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(s, "# mine\nlook = \"ember\" # default\n");
    }

    #[test]
    fn a_flat_key_in_a_file_with_only_tables() {
        let t =
            LocalToml::parse(&format!("{HEADER}\n[overrides.shape]\nradius = 4\n")).unwrap_or_else(|e| panic!("{e}"));
        let s = t
            .render_with(&obj(json!({ "shape": { "radius": 4 }, "scheme": "x" })), None)
            .unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(s, format!("{HEADER}\n[overrides]\nscheme = \"x\"\n\n[overrides.shape]\nradius = 4\n"));
        let back = LocalToml::parse(&s).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(back.overrides(), json!({ "scheme": "x", "shape": { "radius": 4 } }));
    }

    #[test]
    fn the_header_stays_when_the_overrides_go() {
        let t =
            LocalToml::parse(&format!("{HEADER}\n[overrides.shape]\nradius = 4\n")).unwrap_or_else(|e| panic!("{e}"));
        let s = t.render_with(&Map::new(), None).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(s, HEADER);
    }

    #[test]
    fn a_legacy_theme_key_reads_as_the_preset_and_is_written_back_as_one() {
        let src = "# mine\ntheme = \"ember\" # default\n\n[overrides.shape]\nradius = 4\n";
        let t = LocalToml::parse(src).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(t.preset().as_deref(), Some("ember"));
        let s = t.render_with(&obj(json!({ "shape": { "radius": 8 } })), None).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(s, "# mine\npreset = \"ember\" # default\n\n[overrides.shape]\nradius = 8\n");
        let both = LocalToml::parse("preset = \"aurora\"\ntheme = \"ember\"\n").unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(both.preset().as_deref(), Some("aurora"), "preset wins");
        let s = both.render_with(&Map::new(), None).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(s, "preset = \"aurora\"\n");
    }

    #[test]
    fn the_preset_is_pointed_at_the_base_asked_for() {
        let new = obj(json!({ "shape": { "radius": 4 } }));
        let fresh = LocalToml { doc: DocumentMut::new(), exists: false };
        let s = fresh.render_with(&new, Some("ember")).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(s, format!("{HEADER}preset = \"ember\"\n\n[overrides.shape]\nradius = 4\n"));

        let t = LocalToml::parse("theme = \"aurora\" # old\n").unwrap_or_else(|e| panic!("{e}"));
        let s = t.render_with(&Map::new(), Some("ember")).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(s, "preset = \"ember\" # old\n");

        let t = LocalToml::parse(HEADER).unwrap_or_else(|e| panic!("{e}"));
        let s = t.render_with(&Map::new(), Some("ember")).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(s, format!("{HEADER}preset = \"ember\"\n"));
    }
}
