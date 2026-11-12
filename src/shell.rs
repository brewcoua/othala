//! Shell backends: the anti-lock-in layer (docs/contract.md).
//!
//! A backend is `shells/<name>/` in the shell checkout, holding `profile.json`
//! and its own stow directory. Switching one out is three things, in this
//! order:
//!
//! 1. unlink the old backend's packages, so no orphaned link survives;
//! 2. link the new one's, through the same conflict handling as `othala link`;
//! 3. rewrite `generated/hypr-shell.lua`, which is the only place Hyprland
//!    learns which shell is running.
//!
//! Nothing in the config checkout's `modules/`, `presets/` or `schemes/` is
//! touched by any of it. That is the test of whether the abstraction is real.

use std::fmt::Write as _;

use anyhow::{Context, Result, bail};
use indexmap::IndexMap;
use serde::Deserialize;
use serde_json::Value;

use crate::emit::lua_str;
use crate::error::user;
use crate::link::StowDir;
use crate::names::{BackendName, PackageName};
use crate::pkg::Package;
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

    /// The step with its placeholders filled in.
    fn expand(&self, vars: &Vars) -> Self {
        let args = |a: &[String]| a.iter().map(|s| vars.expand(s)).collect();
        match self {
            Self::Bare(a) => Self::Bare(args(a)),
            Self::Full { run, may_fail } => Self::Full { run: args(run), may_fail: *may_fail },
        }
    }

    /// How it reads in a shell, and in Hyprland's `exec_cmd`.
    pub fn display(&self) -> String {
        self.argv().iter().map(|a| quote(a)).collect::<Vec<_>>().join(" ")
    }
}

/// What the placeholders in steps and programs stand for: `{bin}`, the
/// running othala, and `{shell_root}`, the shell checkout.
pub struct Vars {
    pub bin: String,
    pub shell_root: String,
}

impl Vars {
    pub fn from_sys(sys: &Sys) -> Result<Self> {
        Ok(Self {
            bin: crate::sys::proc::current_exe()?.to_string_lossy().into_owned(),
            shell_root: sys.paths.shell_root.to_string_lossy().into_owned(),
        })
    }

    pub fn expand(&self, s: &str) -> String {
        s.replace("{bin}", &self.bin).replace("{shell_root}", &self.shell_root)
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
    /// Installed by `othala shell use`, written as in a set under
    /// `packages/`.
    #[serde(default)]
    pub packages: Vec<Package>,
    #[serde(default)]
    pub stow: Vec<PackageName>,
    /// Desktop entries of the shell's own image viewers, tried before the
    /// fallback when `bootstrap` sets the default picture viewer.
    #[serde(default)]
    pub image_apps: Vec<String>,
    /// Where under `$HOME` the shell checkout's `lib/` is linked, per file.
    #[serde(default)]
    pub lib: Option<String>,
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

fn state_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "shell")?)
}

pub fn fragment_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "generated/hypr-shell.lua")?)
}

fn profile_loc(name: &BackendName) -> Result<Loc> {
    Ok(Loc::new(Root::Shell, &format!("shells/{name}/profile.json"))?)
}

pub fn stow_dir(name: &BackendName) -> Result<StowDir> {
    Ok(StowDir::at(Loc::new(Root::Shell, &format!("shells/{name}/stow"))?))
}

/// Every backend: the directories under `shells/` holding a profile.
pub fn names(sys: &Sys) -> Result<Vec<BackendName>> {
    let dir = Loc::new(Root::Shell, "shells")?;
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

/// Fail on a `{name}` that is not a placeholder `Vars` fills in.
fn check_placeholders(s: &str) -> Result<()> {
    let mut rest = s;
    while let Some((_, after)) = rest.split_once('{') {
        let Some((name, tail)) = after.split_once('}') else { break };
        if !name.is_empty()
            && name.bytes().all(|b| b == b'_' || b.is_ascii_lowercase())
            && !["bin", "shell_root"].contains(&name)
        {
            bail!("{{{name}}} is not a placeholder (use {{bin}} or {{shell_root}}): {s:?}");
        }
        rest = tail;
    }
    Ok(())
}

/// What the profile says has to be safe to put in Lua and to run.
fn check(p: &Profile) -> Result<()> {
    for pkg in &p.packages {
        crate::pkg::check_package(pkg.name()).context("in packages")?;
    }
    if let Some(lib) = &p.lib {
        Loc::new(Root::Home, lib).with_context(|| format!("lib {lib:?} is not a path under $HOME"))?;
    }
    for key in p.programs.keys() {
        let ok =
            key.bytes().enumerate().all(|(i, b)| b == b'_' || b.is_ascii_lowercase() || (i > 0 && b.is_ascii_digit()));
        if key.is_empty() || !ok {
            bail!("programs.{key} is not a valid name (lowercase letters, digits and _)");
        }
    }
    for cmd in p.programs.values() {
        check_placeholders(cmd)?;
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
        for arg in steps.iter().flat_map(Step::argv) {
            check_placeholders(arg).with_context(|| format!("in {hook}"))?;
        }
    }
    Ok(())
}

/// The backend installed now, from `<state>/shell`.
pub fn active(sys: &Sys) -> Result<Option<BackendName>> {
    let loc = state_loc()?;
    let Some(text) = sys.fs.read_string(&loc)? else { return Ok(None) };
    let name: String = text.chars().filter(|c| !c.is_whitespace()).collect();
    if name.is_empty() {
        return Ok(None);
    }
    Ok(Some(BackendName::try_from(name).with_context(|| format!("{} names no valid backend", sys.show(&loc)))?))
}

/// The stow packages a backend declares. Defaults to every directory in its
/// stow directory, so a backend that adds one does not have to list it twice.
pub fn packages(sys: &Sys, name: &BackendName, p: &Profile) -> Result<Vec<PackageName>> {
    if !p.stow.is_empty() {
        return Ok(p.stow.clone());
    }
    stow_dir(name)?.packages(sys)
}

/// What a backend links into `$HOME`: its stow packages, then the checkout's
/// `lib/` below the profile's `lib` directory.
pub fn links(sys: &Sys, name: &BackendName, p: &Profile) -> Result<Vec<(StowDir, Vec<PackageName>)>> {
    let mut out = vec![(stow_dir(name)?, packages(sys, name, p)?)];
    if let Some(home) = &p.lib {
        out.push((StowDir::below(Loc::root_of(Root::Shell), home), vec![PackageName::try_from("lib")?]));
    }
    Ok(out)
}

/// The hook's steps as ops. Start and stop are best-effort: a theme switch
/// must not fail because nothing is running, and neither must a backend
/// switch.
pub fn hook_ops(name: &BackendName, p: &Profile, hook: Hook, vars: &Vars) -> Vec<Op> {
    let steps = match hook {
        Hook::Start => &p.start,
        Hook::Stop => &p.stop,
        Hook::Reload => &p.reload,
    };
    steps
        .iter()
        .map(|s| s.expand(vars))
        .map(|s| {
            let argv = Argv::new(&s.argv()[0], s.argv()[1..].iter().cloned());
            Exec::hook(format!("{name}: {} hook", hook.name()), argv, s.may_fail()).into()
        })
        .collect()
}

/// `generated/hypr-shell.lua`. Written here rather than by an emitter: it
/// changes when the backend changes, not when the theme does, and emitters
/// run on every theme switch (config repo SPECS.md §3.5). hyprland.lua pulls it in with
/// `pcall(require, ...)` before conf.d, so the overrides are in place by the
/// time `hl.bind` captures them.
pub fn render(name: &BackendName, p: &Profile, vars: &Vars) -> String {
    let mut s = String::new();
    s.push_str("-- Generated by othala. Do not edit: run othala shell use <name>.\n");
    let _ = writeln!(s, "-- backend: {name}\n");

    // A backend that runs the same commands Hyprland already defaults to
    // declares no programs at all, and then there is nothing to say here.
    if !p.programs.is_empty() {
        s.push_str("-- What the keybinds in conf.d/40-binds.lua run. Anything this table\n");
        s.push_str("-- does not name keeps the default from hyprland.lua.\n\n");
        for (k, v) in &p.programs {
            let _ = writeln!(s, "othala.{k} = {}", lua_str(&vars.expand(v)));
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
            let _ = writeln!(s, "    hl.exec_cmd({})", lua_str(&step.expand(vars).display()));
        }
        s.push_str("end)\n");
    }
    s
}

pub fn fragment(name: &BackendName, p: &Profile, vars: &Vars) -> Result<WriteFile> {
    Ok(WriteFile::new(fragment_loc()?, render(name, p, vars), 0o644))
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
    let packages = [false, true]
        .map(|aur| p.packages.iter().filter(|k| k.aur() == aur).map(Package::name).collect::<Vec<_>>().join(" "));
    let stow: Vec<String> = p.stow.iter().map(ToString::to_string).collect();
    format!(
        "backend:    {}\ncomponents: {}\npackages:   {}\naur:        {}\nstow:       {}\nstart:      {start}\nreplaces:   {}\n",
        p.name,
        join(&p.components),
        packages[0],
        packages[1],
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
      "packages": ["quickshell", {"name": "qs-extra", "aur": true}],
      "stow": ["astral"],
      "lib": ".config/quickshell/astral/lib",
      "start": [["env", "OTHALA_BIN={bin}", "qs", "-c", "astral", "-d", "-n"]],
      "stop": [{"run": ["pkill", "-x", "waybar"], "may_fail": true}],
      "programs": {"menu": "qs ipc -c astral call launcher toggle", "tool": "{shell_root}/bin/tool"},
      "layer_rules": [{"name": "astral", "match": "^astral-", "effects": {"blur": true, "ignore_alpha": 0.4}}]
    }"#;

    fn vars() -> Vars {
        Vars { bin: "/opt/othala".into(), shell_root: "/srv/shell".into() }
    }

    fn astral(s: &Sandbox) -> (BackendName, Profile) {
        s.put(&s.shell().join("shells/astral/profile.json"), PROFILE);
        let n = BackendName::try_from("astral").unwrap();
        let p = read(&s.sys, &n).unwrap();
        (n, p)
    }

    #[test]
    fn renders_the_fragment() {
        let s = Sandbox::new();
        let (n, p) = astral(&s);
        insta::assert_snapshot!(render(&n, &p, &vars()), @r#"
        -- Generated by othala. Do not edit: run othala shell use <name>.
        -- backend: astral

        -- What the keybinds in conf.d/40-binds.lua run. Anything this table
        -- does not name keeps the default from hyprland.lua.

        othala.menu = "qs ipc -c astral call launcher toggle"
        othala.tool = "/srv/shell/bin/tool"

        -- The backend's layer surfaces, matched on their layershell namespace.
        hl.layer_rule({
            name = "astral",
            match = { namespace = "^astral-" },
            blur = true,
            ignore_alpha = 0.4,
        })

        -- Start the shell with the session.
        hl.on("hyprland.start", function()
            hl.exec_cmd("env OTHALA_BIN=/opt/othala qs -c astral -d -n")
        end)
        "#);
    }

    #[test]
    fn hooks_are_argv_with_their_own_failure_policy() {
        let s = Sandbox::new();
        let (n, p) = astral(&s);
        let stop = hook_ops(&n, &p, Hook::Stop, &vars());
        assert_eq!(stop[0].action().describe(&s.sys), "astral: stop hook: pkill -x waybar");
        assert!(hook_ops(&n, &p, Hook::Reload, &vars()).is_empty());
        let start = hook_ops(&n, &p, Hook::Start, &vars());
        assert_eq!(
            start[0].action().describe(&s.sys),
            "astral: start hook: env OTHALA_BIN=/opt/othala qs -c astral -d -n"
        );
        assert!(show(&p).contains("start:      env 'OTHALA_BIN={bin}' qs -c astral -d -n\n"));
        assert!(show(&p).contains("packages:   quickshell\naur:        qs-extra\n"));
    }

    #[test]
    fn unknown_and_unsafe_profiles_are_refused() {
        let s = Sandbox::new();
        let e = read(&s.sys, &BackendName::try_from("nope").unwrap()).unwrap_err();
        assert_eq!(e.to_string(), "unknown shell backend: nope");
        s.put(&s.shell().join("shells/bad/profile.json"), r#"{"name": "bad", "programs": {"x = os.exit()": "y"}}"#);
        assert!(read(&s.sys, &BackendName::try_from("bad").unwrap()).is_err());
        s.put(&s.shell().join("shells/old/profile.json"), r#"{"name": "old", "start": "qs -c old"}"#);
        assert!(read(&s.sys, &BackendName::try_from("old").unwrap()).is_err());
    }

    #[test]
    fn placeholders_are_bin_and_shell_root_only() {
        let s = Sandbox::new();
        let bad = |body: &str| {
            s.put(&s.shell().join("shells/x/profile.json"), &format!(r#"{{"name": "x", {body}}}"#));
            read(&s.sys, &BackendName::try_from("x").unwrap()).unwrap_err()
        };
        let e = bad(r#""start": [["qs", "-p", "{home}/x"]]"#);
        assert!(format!("{e:#}").contains("{home} is not a placeholder"), "{e:#}");
        assert!(format!("{:#}", bad(r#""programs": {"a": "{nope} run"}"#)).contains("{nope}"));
        assert!(format!("{:#}", bad(r#""lib": "/abs""#)).contains("lib"));
        assert!(format!("{:#}", bad(r#""packages": ["--bad"]"#)).contains("package name"));
        // Braces that are not a name are shell syntax, not placeholders.
        s.put(
            &s.shell().join("shells/x/profile.json"),
            r#"{"name": "x", "start": [["sh", "-c", "echo ${HOME} {1..3} {}"]]}"#,
        );
        read(&s.sys, &BackendName::try_from("x").unwrap()).unwrap();
    }

    #[test]
    fn a_backend_links_its_stow_and_the_shared_lib() {
        let s = Sandbox::new();
        let (n, p) = astral(&s);
        s.put(&s.shell().join("shells/astral/stow/astral/.config/quickshell/astral/shell.qml"), "x");
        s.put(&s.shell().join("lib/Othala.qml"), "x");
        s.put(&s.shell().join("lib/services/Theme.qml"), "x");
        let mut ops = Vec::new();
        for (dir, pkgs) in links(&s.sys, &n, &p).unwrap() {
            dir.require(&s.sys, &pkgs).unwrap();
            ops.extend(crate::link::plan::link(&s.sys, &dir, &pkgs, "t").unwrap().ops());
        }
        let mut t = crate::txn::Txn::new(&s.sys, "shell", "test", false);
        t.extend(ops);
        t.run().unwrap();
        let linked = |rel: &str| s.sys.fs.read_link(&Loc::new(Root::Home, rel).unwrap()).unwrap().is_some();
        let lib = ".config/quickshell/astral/lib";
        assert!(linked(&format!("{lib}/Othala.qml")) && linked(&format!("{lib}/services/Theme.qml")));
        assert!(!linked(lib) && s.home().join(lib).join("services").is_dir(), "per file, no folding");
        assert_eq!(s.read(&s.home().join(lib).join("services/Theme.qml")).as_deref(), Some("x"));
        assert!(linked(".config/quickshell/astral/shell.qml"));
        // Unlinking takes the lib's links back out.
        let mut off = Vec::new();
        for (dir, pkgs) in links(&s.sys, &n, &p).unwrap() {
            off.extend(crate::link::plan::unlink(&s.sys, &dir, &pkgs).unwrap().ops());
        }
        let mut t = crate::txn::Txn::new(&s.sys, "shell", "test", false);
        t.extend(off);
        t.run().unwrap();
        assert!(!linked(&format!("{lib}/Othala.qml")));
    }

    #[test]
    fn the_astral_profile_parses() {
        let s = Sandbox::new();
        s.from_fixture("shells/astral/profile.json");
        read(&s.sys, &BackendName::try_from("astral").unwrap()).unwrap();
    }
}
