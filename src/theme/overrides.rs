//! The `[overrides]` sections of local.toml: the Appearance page's tweaks
//! (config repo SPECS.md §9), edited by `othala theme set` and `othala theme unset`.
//!
//! Keys are paths under `[overrides]`: `scheme`, `match_wallpaper`,
//! `shape.radius`, `colors.primary`. A value that parses as
//! JSON is stored as that type, so `false` is a boolean and `4` a number;
//! anything else is a string, which is what makes `#ff0066` and a scheme
//! name work.

use anyhow::Result;
use serde_json::{Map, Value};

use crate::error::{UsageError, hinted, user};

/// `*[!a-z0-9_.]* | .* | *. | *..*` are not keys.
fn check_key(key: &str) -> Result<()> {
    let ok = !key.is_empty()
        && key.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'.')
        && !key.starts_with('.')
        && !key.ends_with('.')
        && !key.contains("..");
    if ok { Ok(()) } else { Err(user(format!("not an override key: {key} (see config repo SPECS.md §9)"))) }
}

fn parse_value(v: &str) -> Value {
    serde_json::from_str(v).unwrap_or_else(|_| Value::String(v.to_owned()))
}

/// jq's `setpath`: intermediate objects are created, and a scalar in the
/// way is replaced by one.
fn set_path(obj: &mut Map<String, Value>, path: &[&str], v: Value) {
    let Some((last, init)) = path.split_last() else { return };
    let mut cur = obj;
    for k in init {
        let slot = cur.entry((*k).to_owned()).or_insert_with(|| Value::Object(Map::new()));
        if !slot.is_object() {
            *slot = Value::Object(Map::new());
        }
        let Value::Object(m) = slot else { unreachable!() };
        cur = m;
    }
    cur.insert((*last).to_owned(), v);
}

fn del_path(obj: &mut Map<String, Value>, path: &[&str]) {
    let Some((last, init)) = path.split_last() else { return };
    let mut cur = obj;
    for k in init {
        match cur.get_mut(*k) {
            Some(Value::Object(m)) => cur = m,
            _ => return,
        }
    }
    cur.shift_remove(*last);
}

/// `othala theme set <key> <value> [<key> <value>…]` applied to `overrides`.
pub fn set(overrides: &mut Map<String, Value>, args: &[String]) -> Result<()> {
    if args.len() < 2 || !args.len().is_multiple_of(2) {
        return Err(UsageError("usage: othala theme set <key> <value> [<key> <value>…]".into()).into());
    }
    for pair in args.chunks_exact(2) {
        check_key(&pair[0])?;
        if pair[0] == "layout" || pair[0].starts_with("layout.") {
            return Err(user(format!("not an override key: {} (the layout moved to the shell)", pair[0])));
        }
        let path: Vec<&str> = pair[0].split('.').collect();
        set_path(overrides, &path, parse_value(&pair[1]));
    }
    check(overrides)
}

/// `othala theme unset <key>…`, applied to `overrides`. Dropping the last key
/// of a table drops the table, which would otherwise be written back as a
/// header with nothing under it.
pub fn unset(overrides: &mut Map<String, Value>, keys: &[String]) -> Result<()> {
    if keys.is_empty() {
        return Err(UsageError("usage: othala theme unset <key>… | --all".into()).into());
    }
    for key in keys {
        let path: Vec<&str> = key.split('.').collect();
        del_path(overrides, &path);
        overrides.retain(|_, v| !matches!(v, Value::Object(m) if m.is_empty()));
    }
    Ok(())
}

/// Scalars and flat arrays, and one level of tables: exactly what TOML's
/// `[overrides]` and `[overrides.<key>]` hold.
pub fn check(overrides: &Map<String, Value>) -> Result<()> {
    let ok = overrides.values().all(|v| match v {
        Value::Object(m) => m.values().all(|v| !v.is_object() && !v.is_null()),
        v => !v.is_null(),
    });
    if ok {
        Ok(())
    } else {
        Err(hinted(
            "overrides must be scalars, flat arrays or one level of tables (config repo SPECS.md §9)",
            "run othala theme unset <key> for the one just set",
        ))
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn strings(a: &[&str]) -> Vec<String> {
        a.iter().map(|s| (*s).to_owned()).collect()
    }

    #[test]
    fn set_parses_json_and_keeps_strings() {
        let mut o = Map::new();
        set(
            &mut o,
            &strings(&[
                "shape.radius",
                "4",
                "match_wallpaper",
                "false",
                "colors.primary",
                "#FF0066",
                "scheme",
                "ember",
            ]),
        )
        .unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(
            Value::Object(o),
            json!({ "shape": { "radius": 4 }, "match_wallpaper": false, "colors": { "primary": "#FF0066" }, "scheme": "ember" })
        );
    }

    #[test]
    fn bad_keys_and_shapes_are_refused() {
        for k in ["", ".a", "a.", "a..b", "A", "a-b", "a/b"] {
            let e = set(&mut Map::new(), &strings(&[k, "1"])).unwrap_err();
            assert_eq!(e.to_string(), format!("not an override key: {k} (see config repo SPECS.md §9)"));
        }
        assert!(set(&mut Map::new(), &strings(&["a"])).is_err());
        assert!(set(&mut Map::new(), &strings(&["a.b.c", "1"])).is_err());
        assert!(set(&mut Map::new(), &strings(&["a", "null"])).is_err());
        assert!(set(&mut Map::new(), &strings(&["a", "{\"b\":{}}"])).is_err());
        set(&mut Map::new(), &strings(&["a", "[1,2]"])).unwrap_or_else(|e| panic!("{e}"));
    }

    #[test]
    fn unset_drops_emptied_tables() {
        let mut o = json!({ "shape": { "radius": 4 }, "colors": { "a": "#000000", "b": "#ffffff" } })
            .as_object()
            .cloned()
            .unwrap_or_default();
        unset(&mut o, &strings(&["shape.radius", "colors.a", "nope.x"])).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(Value::Object(o), json!({ "colors": { "b": "#ffffff" } }));
    }
}
