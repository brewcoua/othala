//! Emitters (config repo SPECS.md §3.5): one per application, each a spec and the
//! templates it renders from the resolved theme into that application's
//! configuration.
//!
//! They live in `emit/<app>/`.
//!
//! Emitters only plan: they return the files to write and the hooks to run,
//! and the theme command puts both in its transaction.

pub mod render;
pub mod spec;

use anyhow::{Context, Result};

use self::spec::Spec;
use crate::error::hinted;
use crate::names::EmitterName;
use crate::sys::{Loc, Root, Sys};

pub use render::{Rendered, render};

pub struct Emitter {
    pub name: EmitterName,
    pub dir: Loc,
    pub spec: Spec,
}

/// `s` as a Lua string literal.
pub fn lua_str(s: &str) -> String {
    // JSON string escapes are valid Lua escapes for everything JSON emits.
    serde_json::Value::from(s).to_string()
}

fn load(sys: &Sys, name: EmitterName, dir: Loc) -> Result<Emitter> {
    let file = dir.join("emit.toml")?;
    let text = sys.fs.read_string(&file)?.with_context(|| format!("{} is missing", sys.show(&file)))?;
    let spec: Spec = toml_edit::de::from_str(&text)
        .with_context(|| format!("{} is not an emitter spec (config repo SPECS.md §3.5)", sys.show(&file)))?;
    Ok(Emitter { name, dir, spec })
}

/// Every emitter, sorted by name.
pub fn all(sys: &Sys) -> Result<Vec<Emitter>> {
    let root = Loc::new(Root::Repo, "emit")?;
    let mut out = Vec::new();
    for n in sys.fs.list(&root)? {
        let Ok(name) = EmitterName::try_from(n.as_str()) else { continue };
        let dir = root.join(&n)?;
        if sys.fs.exists(&dir.join("emit.toml")?)? {
            out.push(load(sys, name, dir)?);
        }
    }
    Ok(out)
}

/// One emitter by name.
pub fn find(sys: &Sys, name: &EmitterName) -> Result<Emitter> {
    let dir = Loc::new(Root::Repo, "emit")?.join(name.as_str())?;
    if sys.fs.exists(&dir.join("emit.toml")?)? {
        return load(sys, name.clone(), dir);
    }
    let known: Vec<String> = all(sys)?.into_iter().map(|e| e.name.to_string()).collect();
    Err(hinted(format!("no emitter named {name}"), format!("emitters: {}", known.join(" "))))
}
