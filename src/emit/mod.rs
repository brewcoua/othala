//! Emitters (config repo SPECS.md §3.5): one per application, each a spec and the
//! templates it renders from the resolved theme into that application's
//! configuration.
//!
//! They live in `modules/<layer>/<module>/emit/<app>/`, and a module lists them in
//! its manifest's `emit`.
//!
//! Emitters only plan: they return the files to write and the hooks to run,
//! and the theme command puts both in its transaction.

pub mod render;
pub mod spec;

use anyhow::{Context, Result, bail};

use self::spec::Spec;
use crate::error::hinted;
use crate::module::{self, Module};
use crate::names::{EmitterName, ModuleName};
use crate::sys::{Loc, Sys};

pub use render::{Rendered, render};

pub struct Emitter {
    pub name: EmitterName,
    pub module: ModuleName,
    pub dir: Loc,
    pub spec: Spec,
}

/// `s` as a Lua string literal.
pub fn lua_str(s: &str) -> String {
    // JSON string escapes are valid Lua escapes for everything JSON emits.
    serde_json::Value::from(s).to_string()
}

fn load(sys: &Sys, name: EmitterName, module: ModuleName, dir: Loc) -> Result<Emitter> {
    let file = dir.join("emit.toml")?;
    let text = sys.fs.read_string(&file)?.with_context(|| format!("{} is missing", sys.show(&file)))?;
    let spec: Spec = toml_edit::de::from_str(&text)
        .with_context(|| format!("{} is not an emitter spec (config repo SPECS.md §3.5)", sys.show(&file)))?;
    Ok(Emitter { name, module, dir, spec })
}

/// The emitters in `module`'s `emit/`, which must be the ones its manifest
/// lists.
fn of_module(sys: &Sys, module: &Module) -> Result<Vec<Emitter>> {
    let root = module.emit_dir()?;
    let mut out = Vec::new();
    for n in sys.fs.list(&root)? {
        let dir = root.join(&n)?;
        if !sys.fs.exists(&dir.join("emit.toml")?)? {
            continue;
        }
        let name = EmitterName::try_from(n.as_str()).with_context(|| sys.show(&dir))?;
        out.push(load(sys, name, module.name.clone(), dir)?);
    }
    let mut listed: Vec<&str> = module.manifest.emit.iter().map(EmitterName::as_str).collect();
    let mut found: Vec<&str> = out.iter().map(|e| e.name.as_str()).collect();
    listed.sort_unstable();
    found.sort_unstable();
    if listed != found {
        bail!(
            "module {} lists emitters [{}] but {} holds [{}]",
            module.name,
            listed.join(" "),
            sys.show(&root),
            found.join(" ")
        );
    }
    Ok(out)
}

/// Every module's emitters, sorted by name; an emitter name in two modules
/// is an error.
fn scan(sys: &Sys, modules: &[Module]) -> Result<Vec<Emitter>> {
    let mut out: Vec<Emitter> = Vec::new();
    for m in modules {
        for e in of_module(sys, m)? {
            if let Some(prev) = out.iter().find(|p| p.name == e.name) {
                bail!("emitter {} is in both module {} and module {}", e.name, prev.module, e.module);
            }
            out.push(e);
        }
    }
    out.sort_by(|a, b| a.name.cmp(&b.name));
    Ok(out)
}

/// The emitters of the enabled modules, sorted by name.
pub fn all(sys: &Sys) -> Result<Vec<Emitter>> {
    let modules = module::all(sys)?;
    let enabled = module::enabled(sys, &modules)?;
    Ok(scan(sys, &modules)?.into_iter().filter(|e| enabled.contains(&e.module)).collect())
}

/// One emitter by name, whether or not its module is enabled.
pub fn find(sys: &Sys, name: &EmitterName) -> Result<Emitter> {
    let mut all = scan(sys, &module::all(sys)?)?;
    if let Some(at) = all.iter().position(|e| &e.name == name) {
        return Ok(all.swap_remove(at));
    }
    let known: Vec<String> = all.iter().map(|e| e.name.to_string()).collect();
    Err(hinted(format!("no emitter named {name}"), format!("emitters: {}", known.join(" "))))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Sandbox;

    fn module(s: &Sandbox, layer: &str, name: &str, emit: &[&str], dirs: &[&str]) {
        let dir = s.repo().join("modules").join(layer).join(name);
        let list = emit.iter().map(|e| format!("\"{e}\"")).collect::<Vec<_>>().join(",");
        s.put(&dir.join("module.json"), &format!(r#"{{"label":"x","description":"d","emit":[{list}]}}"#));
        for d in dirs {
            s.put(&dir.join("emit").join(d).join("emit.toml"), "");
        }
    }

    fn names(v: &[Emitter]) -> Vec<&str> {
        v.iter().map(|e| e.name.as_str()).collect()
    }

    #[test]
    fn all_is_the_enabled_modules_find_is_every_module() {
        let s = Sandbox::new();
        module(&s, "tools", "b", &["zed", "foot"], &["zed", "foot"]);
        module(&s, "tools", "a", &["bat"], &["bat"]);
        module(&s, "tools", "c", &["mpv"], &["mpv"]);
        s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = [\"a\", \"b\"]\n");
        assert_eq!(names(&all(&s.sys).unwrap()), ["bat", "foot", "zed"]);
        let mpv = find(&s.sys, &"mpv".parse().unwrap()).unwrap();
        assert_eq!(mpv.module.as_str(), "c");
        let err = find(&s.sys, &"nope".parse().unwrap()).err().unwrap();
        assert_eq!(crate::error::find_hint(&err).as_deref(), Some("emitters: bat foot mpv zed"));
    }

    #[test]
    fn an_emitter_in_two_modules_is_an_error() {
        let s = Sandbox::new();
        module(&s, "tools", "a", &["x"], &["x"]);
        module(&s, "desktop", "b", &["x"], &["x"]);
        for err in [all(&s.sys).err().unwrap(), find(&s.sys, &"x".parse().unwrap()).err().unwrap()] {
            let err = err.to_string();
            assert!(err.contains("emitter x") && err.contains("module a") && err.contains("module b"), "{err}");
        }
    }

    #[test]
    fn a_manifest_and_its_emit_dir_must_agree() {
        for (emit, dirs) in [(&["x", "y"][..], &["x"][..]), (&["x"], &["x", "y"]), (&["y"], &["x"])] {
            let s = Sandbox::new();
            module(&s, "tools", "a", emit, dirs);
            let err = all(&s.sys).err().unwrap().to_string();
            assert!(err.contains("module a lists emitters"), "{err}");
        }
    }
}
