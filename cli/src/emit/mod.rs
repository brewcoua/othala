//! Emitters (SPECS.md §3.5): one per application, each a spec and the
//! templates it renders from the resolved theme into that application's
//! configuration.
//!
//! The global ones live in `emit/<app>/`; a shell backend ships its own in
//! `shells/<backend>/emit/<app>/`, which apply only while it is the active
//! one. A backend needs its own when the format it configures cannot reach a
//! generated file by itself: waybar's stylesheet is GTK 3 CSS, which has
//! `@define-color` but no `var()`, so a corner radius has to be written into
//! it.
//!
//! Emitters only plan: they return the files to write and the hooks to run,
//! and the theme command puts both in its transaction.

pub mod render;
pub mod spec;

use anyhow::{Context, Result};

use self::spec::Spec;
use crate::error::hinted;
use crate::names::{BackendName, EmitterName};
use crate::sys::{Loc, Root, Sys};

pub use render::{Rendered, render};

pub struct Emitter {
    pub name: EmitterName,
    pub dir: Loc,
    pub spec: Spec,
}

/// The active shell backend, from `$XDG_STATE_HOME/othala/shell`.
pub fn active_backend(sys: &Sys) -> Result<Option<BackendName>> {
    let loc = Loc::new(Root::State, "shell")?;
    let Some(text) = sys.fs.read_string(&loc)? else { return Ok(None) };
    let name: String = text.chars().filter(|c| !c.is_whitespace()).collect();
    if name.is_empty() {
        return Ok(None);
    }
    Ok(Some(BackendName::try_from(name).with_context(|| format!("{} names no valid backend", sys.show(&loc)))?))
}

/// The directories emitters live in, in the order they run.
fn roots(sys: &Sys) -> Result<Vec<Loc>> {
    let mut out = vec![Loc::new(Root::Repo, "emit")?];
    if let Some(b) = active_backend(sys)? {
        out.push(Loc::new(Root::Repo, &format!("shells/{b}/emit"))?);
    }
    Ok(out)
}

fn load(sys: &Sys, name: EmitterName, dir: Loc) -> Result<Emitter> {
    let file = dir.join("emit.toml")?;
    let text = sys.fs.read_string(&file)?.with_context(|| format!("{} is missing", sys.show(&file)))?;
    let spec: Spec = toml_edit::de::from_str(&text)
        .with_context(|| format!("{} is not an emitter spec (SPECS.md §3.5)", sys.show(&file)))?;
    Ok(Emitter { name, dir, spec })
}

/// Every emitter that applies now: the global ones, sorted, then the
/// active backend's.
pub fn all(sys: &Sys) -> Result<Vec<Emitter>> {
    let mut out = Vec::new();
    for root in roots(sys)? {
        for n in sys.fs.list(&root)? {
            let Ok(name) = EmitterName::try_from(n.as_str()) else { continue };
            let dir = root.join(&n)?;
            if sys.fs.exists(&dir.join("emit.toml")?)? {
                out.push(load(sys, name, dir)?);
            }
        }
    }
    Ok(out)
}

/// One emitter by name; a backend's shadows a global one.
pub fn find(sys: &Sys, name: &EmitterName) -> Result<Emitter> {
    for root in roots(sys)?.into_iter().rev() {
        let dir = root.join(name.as_str())?;
        if sys.fs.exists(&dir.join("emit.toml")?)? {
            return load(sys, name.clone(), dir);
        }
    }
    let known: Vec<String> = all(sys)?.into_iter().map(|e| e.name.to_string()).collect();
    Err(hinted(format!("no emitter named {name}"), format!("emitters: {}", known.join(" "))))
}
