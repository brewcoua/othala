//! Input and idle settings: the `[input]` and `[idle]` tables of local.toml
//! (docs/cli.md#desktop), rendered to the two files Hyprland and hypridle
//! read, `generated/hypr-input.lua` and `generated/hypridle.conf`.
//!
//! Only the keys in [`KEYS`] are settable. Each has a type, and the range or
//! choices that go with it, so a value Hyprland would ignore or choke on is
//! refused here, not found out at the next reload.

use std::fmt::Write as _;

use anyhow::{Result, bail};
use indexmap::IndexMap;
use serde_json::{Number, Value, json};

use crate::error::{hinted, user};
use crate::shell::{Profile, Vars};
use crate::sys::{Loc, Root, Sys};
use crate::theme::local_toml::LocalToml;
use crate::txn::op::{Action, Op, Precheck};
use crate::txn::ops::exec::{Argv, Exec};
use crate::txn::ops::fs::WriteFile;
use crate::txn::ops::reload::{Hook, Reload};

/// What hyprland.lua runs to lock when the backend names no program.
const DEFAULT_LOCK: &str = "hyprlock";

#[derive(Clone, Copy)]
enum Kind {
    Str,
    /// A whole number, 0 or more.
    Int,
    /// A number, with what it has to be said in words.
    Float(&'static str, fn(f64) -> bool),
    Bool,
    Choice(&'static [&'static str]),
}

const KEYS: [(&str, Kind); 15] = [
    ("input.kb_layout", Kind::Str),
    ("input.kb_variant", Kind::Str),
    ("input.kb_options", Kind::Str),
    ("input.repeat_rate", Kind::Int),
    ("input.repeat_delay", Kind::Int),
    ("input.sensitivity", Kind::Float("a number from -1 to 1", |f| (-1.0..=1.0).contains(&f))),
    ("input.accel_profile", Kind::Choice(&["flat", "adaptive"])),
    ("input.natural_scroll", Kind::Bool),
    ("input.touchpad.natural_scroll", Kind::Bool),
    ("input.touchpad.tap_to_click", Kind::Bool),
    ("input.touchpad.disable_while_typing", Kind::Bool),
    ("input.touchpad.scroll_factor", Kind::Float("a number above 0", |f| f.is_finite() && f > 0.0)),
    ("idle.lock", Kind::Int),
    ("idle.screen_off", Kind::Int),
    ("idle.suspend", Kind::Int),
];

fn kind(key: &str) -> Result<Kind> {
    KEYS.iter().find(|(k, _)| *k == key).map(|(_, kind)| *kind).ok_or_else(|| {
        let all: Vec<&str> = KEYS.iter().map(|(k, _)| *k).collect();
        hinted(format!("{key} is not a desktop setting"), format!("one of: {}", all.join(" ")))
    })
}

/// Whether `v` is what `kind` asks for, else what it asks for in words.
fn check(kind: Kind, v: &Value) -> Result<(), String> {
    let (ok, want) = match kind {
        Kind::Str => (v.is_string(), "text".to_owned()),
        Kind::Int => (v.as_u64().is_some(), "a whole number, 0 or more".to_owned()),
        Kind::Float(want, in_range) => (v.as_f64().is_some_and(in_range), want.to_owned()),
        Kind::Bool => (v.is_boolean(), "true or false".to_owned()),
        Kind::Choice(of) => (v.as_str().is_some_and(|s| of.contains(&s)), of.join(" or ")),
    };
    if ok { Ok(()) } else { Err(want) }
}

/// A command-line value as the type its key wants.
fn parse(key: &str, text: &str) -> Result<Value> {
    let k = kind(key)?;
    let v = match k {
        Kind::Str | Kind::Choice(_) => Value::String(text.to_owned()),
        Kind::Int => text.parse::<u64>().map_or(Value::Null, Value::from),
        Kind::Float(..) => text.parse::<f64>().ok().and_then(Number::from_f64).map_or(Value::Null, Value::Number),
        Kind::Bool => match text {
            "true" => Value::Bool(true),
            "false" => Value::Bool(false),
            _ => Value::Null,
        },
    };
    match check(k, &v) {
        Ok(()) => Ok(v),
        Err(want) => Err(user(format!("{key} takes {want}, not {text}"))),
    }
}

fn path(key: &str) -> Vec<&str> {
    key.split('.').collect()
}

/// `desktop set <key> <value>…` applied to local.toml. Nothing changes
/// unless every pair is good.
pub fn set(local: &mut LocalToml, pairs: &[String]) -> Result<()> {
    if pairs.len() < 2 || !pairs.len().is_multiple_of(2) {
        return Err(crate::error::UsageError("usage: othala desktop set <key> <value> [<key> <value>…]".into()).into());
    }
    let parsed: Vec<(&String, Value)> =
        pairs.chunks_exact(2).map(|p| Ok((&p[0], parse(&p[0], &p[1])?))).collect::<Result<_>>()?;
    for (key, v) in parsed {
        local.set_path(&path(key), &v)?;
    }
    Ok(())
}

/// `desktop unset <key>…` applied to local.toml.
pub fn unset(local: &mut LocalToml, keys: &[String]) -> Result<()> {
    for key in keys {
        kind(key)?;
    }
    for key in keys {
        local.unset_path(&path(key));
    }
    Ok(())
}

/// The keys that are set, in [`KEYS`] order, as `(dotted key, value)`.
pub struct Settings(IndexMap<&'static str, Value>);

impl Settings {
    /// Read from local.toml. A hand-edited value of the wrong type is an
    /// error naming it; a key that is not a setting is not read.
    pub fn read(local: &LocalToml) -> Result<Self> {
        let doc = json!({ "input": local.section("input"), "idle": local.section("idle") });
        let mut out = IndexMap::new();
        for (key, k) in KEYS {
            let v = key.split('.').fold(&doc, |cur, p| &cur[p]);
            if v.is_null() {
                continue;
            }
            if let Err(want) = check(k, v) {
                bail!("local.toml: {key} = {v} is not valid; it takes {want}");
            }
            out.insert(key, v.clone());
        }
        Ok(Self(out))
    }

    /// `{"input": {…}, "idle": {…}}`, with touchpad's keys under `touchpad`.
    pub fn to_json(&self) -> Value {
        let mut doc = json!({ "input": {}, "idle": {} });
        for (key, v) in &self.0 {
            *key.split('.').fold(&mut doc, |cur, p| &mut cur[p]) = v.clone();
        }
        doc
    }

    pub fn iter(&self) -> impl Iterator<Item = (&str, &Value)> {
        self.0.iter().map(|(k, v)| (*k, v))
    }

    fn minutes(&self, key: &str) -> u64 {
        self.0.get(key).and_then(Value::as_u64).unwrap_or(0)
    }
}

pub fn input_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "generated/hypr-input.lua")?)
}

pub fn idle_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "generated/hypridle.conf")?)
}

/// `generated/hypr-input.lua`: the keys that are set, in the shape of
/// conf.d/30-input.lua, which it follows and so overrides.
fn render_input(s: &Settings) -> String {
    let mut out = String::from(
        "-- Generated by othala desktop set. Rewritten on every change; `othala desktop unset` drops a key.\n",
    );
    let pick = |prefix: &str| -> Vec<String> {
        s.iter()
            .filter_map(|(k, v)| Some((k.strip_prefix(prefix)?, v)))
            .filter(|(k, _)| !k.contains('.'))
            .map(|(k, v)| format!("{k} = {v}"))
            .collect()
    };
    let (input, touchpad) = (pick("input."), pick("input.touchpad."));
    if input.is_empty() && touchpad.is_empty() {
        return out;
    }
    out.push_str("\nhl.config({\n    input = {\n");
    for l in &input {
        let _ = writeln!(out, "        {l},");
    }
    if !touchpad.is_empty() {
        if !input.is_empty() {
            out.push('\n');
        }
        out.push_str("        touchpad = {\n");
        for l in &touchpad {
            let _ = writeln!(out, "            {l},");
        }
        out.push_str("        },\n");
    }
    out.push_str("    },\n})\n");
    out
}

/// `generated/hypridle.conf`. Always written, so hypridle has a config to
/// be started with; a timeout of 0 or unset has no listener.
fn render_idle(s: &Settings, lock_cmd: &str) -> String {
    let mut out = String::from(
        "# Generated by othala desktop set. Rewritten on every change; `othala desktop unset` drops a timeout.\n",
    );
    let _ = write!(
        out,
        "\ngeneral {{\n    lock_cmd = {lock_cmd}\n    before_sleep_cmd = loginctl lock-session\n    after_sleep_cmd = hyprctl dispatch dpms on\n}}\n"
    );
    for (key, on_timeout, on_resume) in [
        ("idle.lock", "loginctl lock-session", None),
        ("idle.screen_off", "hyprctl dispatch dpms off", Some("hyprctl dispatch dpms on")),
        ("idle.suspend", "systemctl suspend", None),
    ] {
        let minutes = s.minutes(key);
        if minutes == 0 {
            continue;
        }
        let _ = write!(out, "\nlistener {{\n    timeout = {}\n    on-timeout = {on_timeout}\n", minutes * 60);
        if let Some(r) = on_resume {
            let _ = writeln!(out, "    on-resume = {r}");
        }
        out.push_str("}\n");
    }
    out
}

/// What hypridle locks the screen with: the backend's `lock` program, so
/// that no shell is named here.
pub fn lock_cmd(profile: Option<&Profile>, vars: &Vars) -> String {
    profile.and_then(|p| p.programs.get("lock")).map_or_else(|| DEFAULT_LOCK.into(), |c| vars.expand(c))
}

/// The two generated files for what local.toml holds.
pub struct Fragments {
    pub input: WriteFile,
    pub idle: WriteFile,
}

impl Fragments {
    pub fn render(local: &LocalToml, lock_cmd: &str) -> Result<Self> {
        let s = Settings::read(local)?;
        Ok(Self {
            input: WriteFile::new(input_loc()?, render_input(&s), 0o644),
            idle: WriteFile::new(idle_loc()?, render_idle(&s, lock_cmd), 0o644),
        })
    }

    pub fn files(&self) -> Vec<Op> {
        vec![self.input.clone().into(), self.idle.clone().into()]
    }

    /// Reloads for the files that changed, for when they are written. None
    /// outside a Hyprland session. `hyprland` leaves out Hyprland's own, for
    /// a caller that reloads it anyway.
    pub fn reloads(&self, sys: &Sys, hyprland: bool) -> Result<Vec<Op>> {
        let changed = |w: &WriteFile| w.precheck(sys).map(|p| !matches!(p, Precheck::AlreadyDone));
        let mut ops: Vec<Op> = Vec::new();
        if hyprland && changed(&self.input)? {
            ops.push(Reload::new(Hook::HyprctlReload).into());
        }
        if sys.paths.session.hyprland && changed(&self.idle)? {
            let conf = sys.fs.abs(&self.idle.loc).display().to_string();
            // setsid, so that hypridle outlives the command, as the
            // backends' start steps do for theirs.
            ops.push(Exec::hook("hypridle: stop", Argv::new("pkill", ["-x", "hypridle"]), true).into());
            ops.push(Exec::hook("hypridle: start", Argv::new("setsid", ["-f", "hypridle", "-c", &conf]), true).into());
        }
        Ok(ops)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args(a: &[&str]) -> Vec<String> {
        a.iter().map(|s| (*s).to_owned()).collect()
    }

    fn local(text: &str) -> LocalToml {
        LocalToml::parse(text).unwrap_or_else(|e| panic!("{e}"))
    }

    fn settings(l: &LocalToml) -> Settings {
        Settings::read(l).unwrap_or_else(|e| panic!("{e:#}"))
    }

    fn err(pairs: &[&str]) -> String {
        let mut l = local("");
        format!("{:#}", set(&mut l, &args(pairs)).unwrap_err())
    }

    #[test]
    fn only_listed_keys_are_settable() {
        for key in ["input.nope", "idle.hibernate", "input.touchpad", "input", "overrides.shape.radius", "preset"] {
            assert!(err(&[key, "1"]).contains(&format!("{key} is not a desktop setting")), "{key}");
        }
        let mut l = local("");
        assert!(unset(&mut l, &args(&["input.nope"])).is_err());
    }

    #[test]
    fn values_are_checked_against_the_key() {
        for (pairs, want) in [
            (["input.sensitivity", "1.5"], "input.sensitivity takes a number from -1 to 1, not 1.5"),
            (["input.sensitivity", "fast"], "takes a number from -1 to 1, not fast"),
            (["input.sensitivity", "nan"], "takes a number from -1 to 1, not nan"),
            (["input.touchpad.scroll_factor", "0"], "takes a number above 0, not 0"),
            (["input.accel_profile", "custom"], "takes flat or adaptive, not custom"),
            (["input.natural_scroll", "yes"], "takes true or false, not yes"),
            (["input.repeat_rate", "-3"], "takes a whole number, 0 or more, not -3"),
            (["input.repeat_delay", "0.5"], "takes a whole number, 0 or more, not 0.5"),
            (["idle.lock", "soon"], "idle.lock takes a whole number, 0 or more, not soon"),
        ] {
            assert!(err(&pairs).contains(want), "{pairs:?}: {}", err(&pairs));
        }
    }

    #[test]
    fn a_set_with_one_bad_pair_changes_nothing() {
        let mut l = local("[input]\nkb_layout = \"us\"\n");
        let e = set(&mut l, &args(&["input.kb_layout", "fr", "idle.lock", "x"])).unwrap_err();
        assert!(e.to_string().contains("idle.lock"), "{e}");
        assert_eq!(l.render(), "[input]\nkb_layout = \"us\"\n");
        assert!(set(&mut l, &args(&["input.kb_layout"])).is_err(), "a key without a value");
    }

    #[test]
    fn set_and_unset_keep_the_rest_of_the_file() {
        let src = "# mine\npreset = \"ember\" # base\n\n[input]\n# fr for the laptop\nkb_layout = \"us\" # was us\n\n[overrides.shape]\nradius = 4\n";
        let mut l = local(src);
        set(&mut l, &args(&["input.kb_layout", "fr", "input.touchpad.tap_to_click", "true", "idle.lock", "5"]))
            .unwrap();
        let text = l.render();
        assert!(text.contains("# fr for the laptop\nkb_layout = \"fr\" # was us\n"), "{text}");
        assert!(
            text.contains("# mine\npreset = \"ember\" # base\n") && text.contains("[overrides.shape]\nradius = 4\n")
        );
        let back = local(&text);
        assert_eq!(
            settings(&back).to_json(),
            json!({
                "input": { "kb_layout": "fr", "touchpad": { "tap_to_click": true } },
                "idle": { "lock": 5 },
            })
        );

        let mut l = back;
        unset(&mut l, &args(&["input.touchpad.tap_to_click", "idle.lock", "idle.suspend"])).unwrap();
        let text = l.render();
        assert!(!text.contains("touchpad") && !text.contains("idle"), "emptied tables go: {text}");
        assert_eq!(settings(&local(&text)).to_json(), json!({ "input": { "kb_layout": "fr" }, "idle": {} }));
    }

    #[test]
    fn a_new_file_gets_the_header_and_tables_in_any_order() {
        let mut l = LocalToml { doc: toml_edit::DocumentMut::new(), exists: false };
        set(&mut l, &args(&["input.touchpad.scroll_factor", "0.3"])).unwrap();
        set(&mut l, &args(&["input.kb_layout", "fr"])).unwrap();
        let text = l.render();
        assert!(text.starts_with(crate::theme::local_toml::HEADER), "{text}");
        assert_eq!(
            settings(&local(&text)).to_json(),
            json!({ "input": { "kb_layout": "fr", "touchpad": { "scroll_factor": 0.3 } }, "idle": {} })
        );
    }

    #[test]
    fn a_hand_edited_wrong_type_is_named() {
        let e = Settings::read(&local("[input]\nsensitivity = 3.0\n")).err().unwrap();
        assert_eq!(e.to_string(), "local.toml: input.sensitivity = 3.0 is not valid; it takes a number from -1 to 1");
        assert!(Settings::read(&local("[input]\nunknown = 1\n")).is_ok(), "keys that are not settings are left alone");
    }

    #[test]
    fn the_input_fragment_has_only_what_is_set() {
        let all = settings(&local(
            "[input]\nkb_layout = \"fr\"\nkb_options = \"caps:escape\"\nrepeat_rate = 40\nsensitivity = -0.25\naccel_profile = \"flat\"\nnatural_scroll = true\n\n[input.touchpad]\nnatural_scroll = true\nscroll_factor = 0.5\n",
        ));
        insta::assert_snapshot!(render_input(&all), @r#"
        -- Generated by othala desktop set. Rewritten on every change; `othala desktop unset` drops a key.

        hl.config({
            input = {
                kb_layout = "fr",
                kb_options = "caps:escape",
                repeat_rate = 40,
                sensitivity = -0.25,
                accel_profile = "flat",
                natural_scroll = true,

                touchpad = {
                    natural_scroll = true,
                    scroll_factor = 0.5,
                },
            },
        })
        "#);
        let pad = settings(&local("[input.touchpad]\ntap_to_click = false\n"));
        insta::assert_snapshot!(render_input(&pad), @r#"
        -- Generated by othala desktop set. Rewritten on every change; `othala desktop unset` drops a key.

        hl.config({
            input = {
                touchpad = {
                    tap_to_click = false,
                },
            },
        })
        "#);
        assert_eq!(render_input(&settings(&local(""))).lines().count(), 1, "just the banner when nothing is set");
    }

    #[test]
    fn idle_listeners_are_one_per_timeout_and_zero_has_none() {
        let s = settings(&local("[idle]\nlock = 5\nscreen_off = 6\nsuspend = 0\n"));
        insta::assert_snapshot!(render_idle(&s, "hyprlock"), @r"
        # Generated by othala desktop set. Rewritten on every change; `othala desktop unset` drops a timeout.

        general {
            lock_cmd = hyprlock
            before_sleep_cmd = loginctl lock-session
            after_sleep_cmd = hyprctl dispatch dpms on
        }

        listener {
            timeout = 300
            on-timeout = loginctl lock-session
        }

        listener {
            timeout = 360
            on-timeout = hyprctl dispatch dpms off
            on-resume = hyprctl dispatch dpms on
        }
        ");
        let none = render_idle(&settings(&local("")), "hyprlock");
        assert!(none.contains("general {") && !none.contains("listener"), "{none}");
        assert!(
            render_idle(&settings(&local("[idle]\nsuspend = 30\n")), "x")
                .contains("timeout = 1800\n    on-timeout = systemctl suspend\n}")
        );
    }

    #[test]
    fn the_lock_command_is_the_backends_program() {
        let vars = Vars { bin: "/opt/othala".into(), shell_root: "/srv/shell".into() };
        let profile: Profile =
            serde_json::from_str(r#"{"name": "x", "programs": {"lock": "{bin} lock", "menu": "m"}}"#).unwrap();
        assert_eq!(lock_cmd(Some(&profile), &vars), "/opt/othala lock");
        let bare: Profile = serde_json::from_str(r#"{"name": "x"}"#).unwrap();
        assert_eq!(lock_cmd(Some(&bare), &vars), "hyprlock");
        assert_eq!(lock_cmd(None, &vars), "hyprlock");
    }
}
