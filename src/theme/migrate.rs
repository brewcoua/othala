//! Moving a machine from "looks" to "themes" (schema 2). Everything here
//! reads what the old names left behind and goes once no machine has them.

use toml_edit::DocumentMut;

use super::{fixed, read_json};
use crate::sys::{Root, Sys};
use crate::txn::op::Op;
use crate::txn::ops::fs::Remove;

/// Rename local.toml's `look = "…"` to `theme = "…"`. Whether it changed.
pub fn rename_key(doc: &mut DocumentMut) -> bool {
    let Some(item) = doc.remove("look") else { return false };
    if !doc.contains_key("theme") {
        doc.insert("theme", item);
    }
    true
}

/// The active theme as the old state file names it, until the first apply
/// writes the new one.
pub fn active(sys: &Sys) -> Option<String> {
    let v = read_json(sys, &fixed(Root::State, "look.json")).ok().flatten()?;
    v.get("look")?.as_str().map(str::to_owned)
}

/// The old state, catalogue and generated files, which nothing reads now.
pub fn stale(sys: &Sys) -> anyhow::Result<Vec<Op>> {
    let mut ops = Vec::new();
    for rel in ["look.json", "looks.json", "generated/hypr-look.lua", "generated/look.lua"] {
        let loc = fixed(Root::State, rel);
        if sys.fs.lstat(&loc)?.is_some() {
            ops.push(Remove { loc, prune_up_to: None }.into());
        }
    }
    Ok(ops)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_old_key_becomes_the_new_one() {
        let mut doc: DocumentMut = "look = \"ember\"\n\n[overrides]\nscheme = \"x\"\n".parse().unwrap();
        assert!(rename_key(&mut doc));
        assert_eq!(doc.get("theme").and_then(|i| i.as_str()), Some("ember"));
        assert!(doc.get("look").is_none());
        assert!(!rename_key(&mut doc));
    }

    #[test]
    fn an_existing_new_key_wins() {
        let mut doc: DocumentMut = "theme = \"aurora\"\nlook = \"ember\"\n".parse().unwrap();
        assert!(rename_key(&mut doc));
        assert_eq!(doc.get("theme").and_then(|i| i.as_str()), Some("aurora"));
    }
}
