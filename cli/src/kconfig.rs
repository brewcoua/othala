//! `KConfig` fragments: a file under `merge/` that does not end in `.json` sets
//! keys in the same-named rc file of `$HOME` and leaves the rest of it alone.
//! A small line-based model; values are carried as written, never interpreted.

use anyhow::{Result, bail};

use crate::error::hinted;

/// One `key=value` of a fragment, in its group.
pub struct Entry {
    group: Vec<String>,
    key: String,
    value: String,
}

impl Entry {
    /// The key as othala names it in its record and in `[merge.keep]`: `[Group][Sub] key`.
    pub fn id(&self) -> String {
        format!("{} {}", group_name(&self.group), self.key)
    }

    pub fn value(&self) -> &str {
        &self.value
    }

    /// The `[Group][Sub]` header the entry sits under.
    pub fn group(&self) -> String {
        group_name(&self.group)
    }

    pub fn key(&self) -> &str {
        &self.key
    }
}

fn group_name(group: &[impl AsRef<str>]) -> String {
    group.iter().fold(String::new(), |out, g| out + "[" + g.as_ref() + "]")
}

/// The `$` flags of a group or key, `$i`, `$e`, `$d` or `$a` and their combinations. A group may itself start with
/// `$`, as `[kwin][$InverseAction]` does.
fn is_flags(s: &str) -> bool {
    s.strip_prefix('$').is_some_and(|f| !f.is_empty() && f.chars().all(|c| "aide".contains(c)))
}

/// The group path of a header line, and its `$` flags (a last `[$i]` segment).
fn header(line: &str) -> Option<(Vec<&str>, Option<&str>)> {
    let line = line.trim_end();
    let inner = line.strip_prefix('[')?.strip_suffix(']')?;
    let mut path: Vec<&str> = inner.split("][").collect();
    let flags = path.last().filter(|s| is_flags(s)).copied();
    if flags.is_some() {
        path.pop();
    }
    Some((path, flags))
}

/// A `key=value` line: the key as written, its `[...]` suffix if any, and
/// where the `=` is.
struct KeyLine<'a> {
    base: &'a str,
    suffix: Option<&'a str>,
    eq: usize,
}

fn key_line(line: &str) -> Option<KeyLine<'_>> {
    let t = line.trim_start();
    if t.is_empty() || t.starts_with('#') || t.starts_with('[') {
        return None;
    }
    let eq = line.find('=')?;
    let raw = line[..eq].trim();
    if raw.is_empty() {
        return None;
    }
    match raw.strip_suffix(']').and_then(|r| r.rfind('[').map(|at| (&raw[..at], &raw[at + 1..raw.len() - 1]))) {
        Some((base, suffix)) => Some(KeyLine { base, suffix: Some(suffix), eq }),
        None => Some(KeyLine { base: raw, suffix: None, eq }),
    }
}

/// The entries of a fragment. `shown` names the file in errors.
pub fn parse(shown: &str, text: &str) -> Result<Vec<Entry>> {
    let mut out = Vec::new();
    let mut group: Option<Vec<String>> = None;
    for (i, line) in text.lines().enumerate() {
        let at = format!("{shown}:{}", i + 1);
        let t = line.trim();
        if t.is_empty() || t.starts_with('#') {
            continue;
        }
        if t.starts_with('[') {
            let Some((path, flags)) = header(t) else { bail!("{at}: malformed group header") };
            if flags.is_some() {
                bail!("{at}: `$` flags are not allowed in a fragment");
            }
            if path.iter().any(|s| s.is_empty() || s.contains(['[', ']'])) {
                bail!("{at}: malformed group header");
            }
            group = Some(path.into_iter().map(str::to_owned).collect());
            continue;
        }
        let Some((key, value)) = line.split_once('=') else { bail!("{at}: not a `key=value` line") };
        let key = key.trim();
        if key.is_empty() {
            bail!("{at}: empty key");
        }
        if key.contains(['[', ']']) {
            bail!("{at}: `{key}` is a localised or flagged key, which is not allowed in a fragment");
        }
        let Some(group) = &group else { bail!("{at}: `{key}` is outside any group") };
        out.push(Entry { group: group.clone(), key: key.to_owned(), value: value.trim_start().to_owned() });
    }
    Ok(out)
}

/// The entries of a live rc file, which may hold what a fragment may not: `$` flags and localised
/// keys. Flags are dropped, a localised key and a key outside a group are skipped.
pub fn scan(text: &str) -> Vec<Entry> {
    let mut out = Vec::new();
    let mut group: Option<Vec<String>> = None;
    for line in text.lines() {
        if line.trim_start().starts_with('[') {
            group = header(line.trim()).map(|(path, _)| path.into_iter().map(str::to_owned).collect());
        } else if let (Some(group), Some(k)) = (&group, key_line(line))
            && k.suffix.is_none_or(is_flags)
        {
            let value = line[k.eq + 1..].trim_start().to_owned();
            out.push(Entry { group: group.clone(), key: k.base.to_owned(), value });
        }
    }
    out
}

/// Where an entry stands in the target's lines.
#[derive(Default)]
struct Spot {
    /// The line of the key, when the group has it.
    key: Option<usize>,
    /// The line after which a new key of the group goes: the last key line of
    /// its last section, or its header.
    after: Option<usize>,
}

fn locate(shown: &str, lines: &[String], e: &Entry) -> Result<Spot> {
    let mut spot = Spot::default();
    let mut inside = false;
    for (i, line) in lines.iter().enumerate() {
        if let Some((path, flags)) = header(line) {
            inside = path == e.group;
            if inside {
                if flags.is_some_and(|f| f.contains('i')) {
                    return Err(immutable(shown, e));
                }
                spot.after = Some(i);
            }
        } else if inside && let Some(k) = key_line(line) {
            spot.after = Some(i);
            // `key[$e]` is the same key with a flag; `key[fr]` is another key
            if k.base == e.key && k.suffix.is_none_or(is_flags) {
                if k.suffix.is_some_and(|s| s.contains('i')) {
                    return Err(immutable(shown, e));
                }
                spot.key.get_or_insert(i);
            }
        }
    }
    Ok(spot)
}

/// The value `e`'s key has in `target`, as written; `None` when the target lacks it.
pub fn current(target: &str, e: &Entry) -> Option<String> {
    let lines: Vec<String> = target.lines().map(str::to_owned).collect();
    let line = &lines[locate("", &lines, e).ok()?.key?];
    Some(line[key_line(line)?.eq + 1..].trim_start().to_owned())
}

fn immutable(shown: &str, e: &Entry) -> anyhow::Error {
    hinted(
        format!("{shown}: `{}` in {} is immutable (`$i`), KConfig would ignore the write", e.key, group_name(&e.group)),
        "remove the `$i` marker from the file, or the key from the module's fragment",
    )
}

/// `target` with `ours` set in it. Existing groups and keys keep their place,
/// new keys go at the end of their group and new groups at the end of the file.
/// `shown` names the target in errors.
pub fn merge(shown: &str, target: &str, ours: &[Entry]) -> Result<String> {
    let mut lines: Vec<String> = target.lines().map(str::to_owned).collect();
    let mut changed = false;
    for e in ours {
        let spot = locate(shown, &lines, e)?;
        if let Some(i) = spot.key {
            let line = &lines[i];
            let eq = key_line(line).map_or(0, |k| k.eq);
            let old = &line[eq + 1..];
            let now = old.trim_start();
            if now != e.value {
                let gap = &old[..old.len() - now.len()];
                lines[i] = format!("{}{gap}{}", &line[..=eq], e.value);
                changed = true;
            }
        } else if let Some(i) = spot.after {
            lines.insert(i + 1, format!("{}={}", e.key, e.value));
            changed = true;
        } else {
            if lines.last().is_some_and(|l| !l.trim().is_empty()) {
                lines.push(String::new());
            }
            lines.push(group_name(&e.group));
            lines.push(format!("{}={}", e.key, e.value));
            changed = true;
        }
    }
    if !changed {
        return Ok(target.to_owned());
    }
    Ok(lines.join("\n") + "\n")
}

#[cfg(test)]
mod tests {
    use super::*;

    const RC: &str = "# kept\n[General]\nName = Breeze\nEmpty=\nPath=C:\\\\x\\n\\s\n\n[Colors:View][Sub]\nBackgroundNormal=1,2,3\n\n[Other]\nA[fr]=x\nB[$e]=$HOME\n";

    fn fragment(text: &str) -> Vec<Entry> {
        parse("frag", text).unwrap()
    }

    fn merged(target: &str, frag: &str) -> String {
        merge("~/rc", target, &fragment(frag)).unwrap()
    }

    #[test]
    fn the_same_values_round_trip_byte_identical() {
        let frag = "[General]\nName=Breeze\nEmpty=\nPath=C:\\\\x\\n\\s\n[Colors:View][Sub]\nBackgroundNormal=1,2,3\n";
        assert_eq!(merged(RC, frag), RC);
        assert_eq!(merged("[A]\nk=1", "[A]\nk=1\n"), "[A]\nk=1");
    }

    #[test]
    fn a_changed_key_changes_one_line_and_keeps_the_target_spacing() {
        let got = merged(RC, "[General]\nName=Oxygen\n");
        assert_eq!(got, RC.replace("Name = Breeze", "Name = Oxygen"));
    }

    #[test]
    fn new_keys_append_to_their_group_and_new_groups_to_the_file() {
        let got = merged(RC, "[General]\nNew=1\n[Colors:View][Sub]\nX=2\n[Fresh][Deep]\nY=3\n");
        let want = RC.replace("\\s\n", "\\s\nNew=1\n").replace("=1,2,3\n", "=1,2,3\nX=2\n") + "\n[Fresh][Deep]\nY=3\n";
        assert_eq!(got, want);
        assert_eq!(merge("t", &got, &fragment("[Fresh][Deep]\nY=3\n")).unwrap(), got);
    }

    #[test]
    fn a_missing_target_is_built_from_the_fragment() {
        assert_eq!(merged("", "[A]\nk=v\nj=w\n"), "[A]\nk=v\nj=w\n");
    }

    #[test]
    fn target_flags_localised_keys_and_top_keys_are_carried() {
        let target = "Top=1\n[A]\nk[fr]=a\nk[$e]=b\n[B][$e]\nz=1\n";
        let got = merged(target, "[A]\nk=c\n[B]\ny=2\n");
        assert_eq!(got, "Top=1\n[A]\nk[fr]=a\nk[$e]=c\n[B][$e]\nz=1\ny=2\n");
    }

    #[test]
    fn a_fragment_rejects_each_unsupported_form_with_file_and_line() {
        for (text, line) in [
            ("[A][$i]\nk=1\n", 1),
            ("[A]\nk[$i]=1\n", 2),
            ("[A]\nk[fr]=1\n", 2),
            ("# c\nk=1\n", 2),
            ("[A]\nnot a key\n", 2),
            ("[A\nk=1\n", 1),
            ("[A]\n=1\n", 2),
        ] {
            let e = parse("frag.rc", text).err().unwrap_or_else(|| panic!("{text:?} accepted"));
            assert!(e.to_string().starts_with(&format!("frag.rc:{line}:")), "{text:?}: {e}");
        }
    }

    #[test]
    fn an_immutable_key_or_group_in_the_target_errors() {
        for target in ["[A]\nk[$i]=0\n", "[A][$i]\nk=0\n"] {
            let e = merge("~/rc", target, &fragment("[A]\nk=1\n")).err().unwrap();
            let msg = format!("{e:#}");
            assert!(msg.contains("~/rc") && msg.contains("`k`") && msg.contains("[A]"), "{msg}");
        }
        assert!(merge("~/rc", "[A]\nj[$i]=0\n", &fragment("[A]\nk=1\n")).is_ok());
    }

    #[test]
    fn current_reads_a_key_as_written_and_an_id_names_its_group() {
        let e = &fragment("[Colors:View][Sub]\nBackgroundNormal=0\n[General]\nName=x\nGone=1\n");
        assert_eq!(current(RC, &e[0]).as_deref(), Some("1,2,3"));
        assert_eq!(current(RC, &e[1]).as_deref(), Some("Breeze"));
        assert_eq!(current(RC, &e[2]), None);
        assert_eq!(e[0].id(), "[Colors:View][Sub] BackgroundNormal");
    }

    #[test]
    fn scan_reads_a_live_file_with_flags_and_skips_localised_keys() {
        let got: Vec<_> = scan("Top=1\n[A][B]\nk=1\nk[$e]=2\nn[fr]=3\n[C][$i]\nz = 4\n[bad\ny=5\n")
            .iter()
            .map(|e| format!("{} {}={}", e.group(), e.key(), e.value()))
            .collect();
        assert_eq!(got, ["[A][B] k=1", "[A][B] k=2", "[C] z=4"]);
    }

    #[test]
    fn a_dollar_subgroup_is_a_group_not_flags() {
        let target = "[kwin]\nk=0\n\n[kwin][$InverseAction]\nk=x\n";
        assert_eq!(merged(target, "[kwin]\nk=1\n"), "[kwin]\nk=1\n\n[kwin][$InverseAction]\nk=x\n");
        assert_eq!(merged(target, "[kwin][$InverseAction]\nk=y\n"), target.replace("k=x", "k=y"));
    }
}
