//! Shell backends: the anti-lock-in layer (SPECS.md §6).
//!
//! A backend is `shells/<name>/` holding `profile.json` and its own stow
//! directory. Switching one out is three things, in this order:
//!
//! 1. unlink the old backend's packages, so no orphaned link survives;
//! 2. link the new one's, through the same conflict handling as `othala link`;
//! 3. rewrite `generated/hypr-shell.lua`, which is the only place Hyprland
//!    learns which shell is running.
//!
//! Nothing in `stow/hypr`, `themes/`, `schemes/` or `emit/` is touched by any
//! of it. That is the test of whether the abstraction is real.

use std::fmt::Write as _;

use anyhow::{Context, Result, bail};
use indexmap::IndexMap;
use serde::Deserialize;
use serde_json::Value;

use crate::error::user;
use crate::link::StowDir;
use crate::names::{BackendName, PackageName, SetName};
use crate::sys::proc::quote;
use crate::sys::{Loc, Root, Sys};
use crate::txn::op::Op;
use crate::txn::ops::exec::{Argv, Exec};
use crate::txn::ops::fs::WriteFile;

/// One step of a hook: an argv, run without a shell. Written either bare,
/// `["qs", "-c", "astral", "-d", "-n"]`, or with its options,
/// `{"run": ["pkill", "-x", "waybar"], "may_fail": true}`.
#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
#[serde(untagged)]
pub enum Step {
    Bare(Vec<String>),
    Full {
        run: Vec<String>,
        #[serde(default)]
        may_fail: bool,
    },
}

impl Step {
    pub fn argv(&self) -> &[String] {
        match self {
            Self::Bare(a) | Self::Full { run: a, .. } => a,
        }
    }

    pub fn may_fail(&self) -> bool {
        matches!(self, Self::Full { may_fail: true, .. })
    }

    /// How it reads in a shell, and in Hyprland's `exec_cmd`.
    pub fn display(&self) -> String {
        self.argv().iter().map(|a| quote(a)).collect::<Vec<_>>().join(" ")
    }
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LayerRule {
    pub name: String,
    #[serde(rename = "match")]
    pub matches: String,
    #[serde(default)]
    pub effects: IndexMap<String, Value>,
}

/// `shells/<name>/profile.json`.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Profile {
    pub name: String,
    #[serde(default)]
    pub description: Option<String>,
    #[serde(default)]
    pub components: Vec<String>,
    #[serde(default)]
    pub packages: Vec<SetName>,
    #[serde(default)]
    pub stow: Vec<PackageName>,
    #[serde(default)]
    pub start: Vec<Step>,
    #[serde(default)]
    pub stop: Vec<Step>,
    #[serde(default)]
    pub reload: Vec<Step>,
    /// What the keybinds run. Hyprland hands these to a shell itself, so
    /// they stay command lines.
    #[serde(default)]
    pub programs: IndexMap<String, String>,
    #[serde(default)]
    pub layer_rules: Vec<LayerRule>,
    #[serde(default)]
    pub replaces: Vec<String>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Hook {
    Start,
    Stop,
    Reload,
}

impl Hook {
    fn name(self) -> &'static str {
        match self {
            Self::Start => "start",
            Self::Stop => "stop",
            Self::Reload => "reload",
        }
    }
}

pub fn state_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "shell")?)
}

pub fn fragment_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "generated/hypr-shell.lua")?)
}

fn profile_loc(name: &BackendName) -> Result<Loc> {
    Ok(Loc::new(Root::Repo, &format!("shells/{name}/profile.json"))?)
}

pub fn stow_dir(name: &BackendName) -> Result<StowDir> {
    Ok(StowDir::at(Loc::new(Root::Repo, &format!("shells/{name}/stow"))?))
}

/// Every backend: the directories under `shells/` holding a profile.
pub fn names(sys: &Sys) -> Result<Vec<BackendName>> {
    let dir = Loc::new(Root::Repo, "shells")?;
    let mut out = Vec::new();
    for n in sys.fs.list(&dir)? {
        let Ok(name) = BackendName::try_from(n.as_str()) else { continue };
        if sys.fs.exists(&profile_loc(&name)?)? {
            out.push(name);
        }
    }
    Ok(out)
}

/// The profile, or `None` when the backend does not exist.
pub fn try_read(sys: &Sys, name: &BackendName) -> Result<Option<Profile>> {
    let loc = profile_loc(name)?;
    let Some(text) = sys.fs.read_string(&loc)? else { return Ok(None) };
    let p: Profile = serde_json::from_str(&text).with_context(|| format!("{} is malformed", sys.show(&loc)))?;
    check(&p).with_context(|| format!("in {}", sys.show(&loc)))?;
    Ok(Some(p))
}

pub fn read(sys: &Sys, name: &BackendName) -> Result<Profile> {
    try_read(sys, name)?.ok_or_else(|| user(format!("unknown shell backend: {name}")))
}

/// What the profile says has to be safe to put in Lua and to run.
fn check(p: &Profile) -> Result<()> {
    for key in p.programs.keys() {
        let ok =
            key.bytes().enumerate().all(|(i, b)| b == b'_' || b.is_ascii_lowercase() || (i > 0 && b.is_ascii_digit()));
        if key.is_empty() || !ok {
            bail!("programs.{key} is not a valid name (lowercase letters, digits and _)");
        }
    }
    for r in &p.layer_rules {
        for key in r.effects.keys() {
            if key.is_empty() || !key.bytes().all(|b| b == b'_' || b.is_ascii_lowercase()) {
                bail!("layer rule {}: {key} is not a valid effect name", r.name);
            }
        }
        for v in r.effects.values() {
            if !(v.is_string() || v.is_number() || v.is_boolean()) {
                bail!("layer rule {}: effects must be strings, numbers or booleans", r.name);
            }
        }
    }
    for (hook, steps) in [("start", &p.start), ("stop", &p.stop), ("reload", &p.reload)] {
        if steps.iter().any(|s| s.argv().first().is_none_or(String::is_empty)) {
            bail!("{hook}: a step needs a program");
        }
    }
    Ok(())
}

/// The backend installed now, if any.
pub fn active(sys: &Sys) -> Result<Option<BackendName>> {
    crate::emit::active_backend(sys)
}

/// The stow packages a backend declares. Defaults to every directory in its
/// stow directory, so a backend that adds one does not have to list it twice.
pub fn packages(sys: &Sys, name: &BackendName, p: &Profile) -> Result<Vec<PackageName>> {
    if !p.stow.is_empty() {
        return Ok(p.stow.clone());
    }
    stow_dir(name)?.packages(sys)
}

/// The hook's steps as ops. Start and stop are best-effort: a theme switch
/// must not fail because nothing is running, and neither must a backend
/// switch.
pub fn hook_ops(name: &BackendName, p: &Profile, hook: Hook) -> Vec<Op> {
    let steps = match hook {
        Hook::Start => &p.start,
        Hook::Stop => &p.stop,
        Hook::Reload => &p.reload,
    };
    steps
        .iter()
        .map(|s| {
            let argv = Argv::new(&s.argv()[0], s.argv()[1..].iter().cloned());
            Exec::hook(format!("{name}: {} hook", hook.name()), argv, s.may_fail()).into()
        })
        .collect()
}

fn lua_str(s: &str) -> String {
    // JSON string escapes are valid Lua escapes for everything JSON emits.
    Value::from(s).to_string()
}

/// `generated/hypr-shell.lua`. Written here rather than by an emitter: it
/// changes when the backend changes, not when the theme does, and emitters
/// run on every theme switch (SPECS.md §3.5). hyprland.lua pulls it in with
/// `pcall(require, ...)` before conf.d, so the overrides are in place by the
/// time `hl.bind` captures them.
pub fn render(name: &BackendName, p: &Profile) -> String {
    let mut s = String::new();
    s.push_str("-- Generated by othala. Do not edit: run othala shell use <name>.\n");
    let _ = writeln!(s, "-- backend: {name}\n");

    // A backend that runs the same commands Hyprland already defaults to
    // declares no programs at all, and then there is nothing to say here.
    if !p.programs.is_empty() {
        s.push_str("-- What the keybinds in conf.d/40-binds.lua run. Anything this table\n");
        s.push_str("-- does not name keeps the default from hyprland.lua.\n\n");
        for (k, v) in &p.programs {
            let _ = writeln!(s, "othala.{k} = {}", lua_str(v));
        }
        s.push('\n');
    }

    s.push_str("-- The backend's layer surfaces, matched on their layershell namespace.\n");
    for r in &p.layer_rules {
        s.push_str("hl.layer_rule({\n");
        let _ = writeln!(s, "    name = {},", lua_str(&r.name));
        let _ = writeln!(s, "    match = {{ namespace = {} }},", lua_str(&r.matches));
        for (k, v) in &r.effects {
            let _ = writeln!(s, "    {k} = {v},");
        }
        s.push_str("})\n");
    }

    // A second hyprland.start handler does not displace the one in
    // conf.d/60-autostart.lua: Hyprland keeps a vector of callbacks per
    // event and runs all of them.
    s.push_str("\n-- Start the shell with the session.\n");
    if !p.start.is_empty() {
        s.push_str("hl.on(\"hyprland.start\", function()\n");
        for step in &p.start {
            let _ = writeln!(s, "    hl.exec_cmd({})", lua_str(&step.display()));
        }
        s.push_str("end)\n");
    }
    s
}

pub fn fragment(name: &BackendName, p: &Profile) -> Result<WriteFile> {
    Ok(WriteFile::new(fragment_loc()?, render(name, p), 0o644))
}

pub fn record(name: &BackendName) -> Result<WriteFile> {
    Ok(WriteFile::new(state_loc()?, format!("{name}\n"), 0o644))
}

/// `othala shell show`.
pub fn show(p: &Profile) -> String {
    let join = |v: &[String]| v.join(", ");
    let start = if p.start.is_empty() {
        "-".to_owned()
    } else {
        p.start.iter().map(Step::display).collect::<Vec<_>>().join("; ")
    };
    let sets: Vec<String> = p.packages.iter().map(ToString::to_string).collect();
    let stow: Vec<String> = p.stow.iter().map(ToString::to_string).collect();
    format!(
        "backend:    {}\ncomponents: {}\npackages:   {}\nstow:       {}\nstart:      {start}\nreplaces:   {}\n",
        p.name,
        join(&p.components),
        join(&sets),
        join(&stow),
        join(&p.replaces)
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Sandbox;

    const PROFILE: &str = r#"{
      "name": "astral",
      "description": "d",
      "packages": ["shell-astral"],
      "stow": ["astral"],
      "start": [["qs", "-c", "astral", "-d", "-n"]],
      "stop": [{"run": ["pkill", "-x", "waybar"], "may_fail": true}],
      "programs": {"menu": "qs ipc -c astral call launcher toggle"},
      "layer_rules": [{"name": "astral", "match": "^astral-", "effects": {"blur": true, "ignore_alpha": 0.4}}]
    }"#;

    fn astral(s: &Sandbox) -> (BackendName, Profile) {
        s.put(&s.repo().join("shells/astral/profile.json"), PROFILE);
        let n = BackendName::try_from("astral").unwrap();
        let p = read(&s.sys, &n).unwrap();
        (n, p)
    }

    #[test]
    fn renders_the_fragment() {
        let s = Sandbox::new();
        let (n, p) = astral(&s);
        insta::assert_snapshot!(render(&n, &p), @r#"
        -- Generated by othala. Do not edit: run othala shell use <name>.
        -- backend: astral

        -- What the keybinds in conf.d/40-binds.lua run. Anything this table
        -- does not name keeps the default from hyprland.lua.

        othala.menu = "qs ipc -c astral call launcher toggle"

        -- The backend's layer surfaces, matched on their layershell namespace.
        hl.layer_rule({
            name = "astral",
            match = { namespace = "^astral-" },
            blur = true,
            ignore_alpha = 0.4,
        })

        -- Start the shell with the session.
        hl.on("hyprland.start", function()
            hl.exec_cmd("qs -c astral -d -n")
        end)
        "#);
    }

    #[test]
    fn hooks_are_argv_with_their_own_failure_policy() {
        let s = Sandbox::new();
        let (n, p) = astral(&s);
        let stop = hook_ops(&n, &p, Hook::Stop);
        assert_eq!(stop[0].action().describe(&s.sys), "astral: stop hook: pkill -x waybar");
        assert!(hook_ops(&n, &p, Hook::Reload).is_empty());
        assert!(show(&p).contains("start:      qs -c astral -d -n\n"));
    }

    #[test]
    fn unknown_and_unsafe_profiles_are_refused() {
        let s = Sandbox::new();
        let e = read(&s.sys, &BackendName::try_from("nope").unwrap()).unwrap_err();
        assert_eq!(e.to_string(), "unknown shell backend: nope");
        s.put(&s.repo().join("shells/bad/profile.json"), r#"{"name": "bad", "programs": {"x = os.exit()": "y"}}"#);
        assert!(read(&s.sys, &BackendName::try_from("bad").unwrap()).is_err());
        s.put(&s.repo().join("shells/old/profile.json"), r#"{"name": "old", "start": "qs -c old"}"#);
        assert!(read(&s.sys, &BackendName::try_from("old").unwrap()).is_err());
    }

    #[test]
    fn the_repository_profiles_parse() {
        let s = Sandbox::new();
        for name in ["astral", "minimal"] {
            s.from_checkout(&format!("shells/{name}/profile.json"));
            read(&s.sys, &BackendName::try_from(name).unwrap()).unwrap();
        }
    }
}
