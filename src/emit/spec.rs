//! `modules/<layer>/<module>/emit/<app>/emit.toml`: what an emitter writes, from which templates,
//! and how the running application is told (config repo SPECS.md §3.5).
//!
//! ```toml
//! [[input]]                      # optional: a repository file the templates read
//! name = "base"
//! path = "modules/tools/starship/home/.config/starship.toml"
//! until = "# othala:palette"     # only the lines before this one
//!
//! [[output]]
//! path = "{{ paths.generated }}/foot.ini"   # a template itself
//! template = "foot.ini.j2"
//! each = "librewolf-profile"     # optional: one output per profile (or "preset")
//! vars = { tool = "qt5ct" }      # optional: extra template values
//! fallback = "foot.ini"          # optional: a file of the emitter's directory, written
//!                                # where the output is missing, until a theme renders it
//! merge = "kconfig"              # optional: set the rendered keys in the existing file
//!                                # (a `KConfig` one) instead of replacing it
//!
//! [[reload]]
//! hook = "tmux"                  # a built-in hook, never a command
//! ```

use serde::Deserialize;
use serde_json::{Map, Value};

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Spec {
    #[serde(default)]
    pub input: Vec<Input>,
    #[serde(default)]
    pub output: Vec<Output>,
    #[serde(default)]
    pub reload: Vec<HookSpec>,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Input {
    pub name: String,
    /// Relative to the repository.
    pub path: String,
    /// Keep only the lines before this one, which must be there.
    #[serde(default)]
    pub until: Option<String>,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Output {
    pub path: String,
    pub template: String,
    #[serde(default)]
    pub each: Option<Each>,
    #[serde(default)]
    pub vars: Map<String, Value>,
    /// A static file beside the template, for a machine with no theme yet.
    #[serde(default)]
    pub fallback: Option<String>,
    /// Set the rendered keys in the file that is there, keeping the rest.
    #[serde(default)]
    pub merge: Option<Merge>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum Merge {
    Kconfig,
}

/// Outputs whose number depends on the machine.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum Each {
    /// Every LibreWolf profile in `~/.librewolf/profiles.ini` that exists,
    /// as `profile`.
    LibrewolfProfile,
    /// Every shipped preset, by name, as `preset`.
    Preset,
}

/// A reload hook as a spec names it; [`crate::txn::ops::reload::Hook`] is
/// the same with the values it needs filled in from the theme.
#[derive(Clone, Debug, PartialEq, Eq, Deserialize)]
#[serde(tag = "hook", rename_all = "kebab-case", deny_unknown_fields)]
pub enum HookSpec {
    HyprctlReload,
    Hyprpaper,
    /// Sources the emitter's first output.
    Tmux,
    Nvim,
    Gsettings,
    BatCache,
    Makoctl,
    Signal {
        process: String,
        signal: String,
    },
    KwinReconfigure,
    PlasmaColorscheme,
    PlasmaWallpaper {
        path: String,
    },
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_spec_parses_and_typos_do_not() {
        let s: Spec = toml_edit::de::from_str(
            "[[output]]\npath = \"a\"\ntemplate = \"b\"\nvars = { tool = \"qt5ct\" }\n\n\
             [[reload]]\nhook = \"signal\"\nprocess = \"waybar\"\nsignal = \"USR2\"\n",
        )
        .unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(s.output[0].vars["tool"], "qt5ct");
        assert_eq!(s.reload, [HookSpec::Signal { process: "waybar".into(), signal: "USR2".into() }]);
        assert!(toml_edit::de::from_str::<Spec>("[[output]]\npath = \"a\"\ntemplate = \"b\"\neach = \"x\"\n").is_err());
        let f: Spec =
            toml_edit::de::from_str("[[output]]\npath = \"a\"\ntemplate = \"b\"\nfallback = \"c\"\n").unwrap();
        assert_eq!(f.output[0].fallback.as_deref(), Some("c"));
        let m: Spec =
            toml_edit::de::from_str("[[output]]\npath = \"a\"\ntemplate = \"b\"\nmerge = \"kconfig\"\n").unwrap();
        assert_eq!(m.output[0].merge, Some(Merge::Kconfig));
        assert!(
            toml_edit::de::from_str::<Spec>("[[output]]\npath = \"a\"\ntemplate = \"b\"\nmerge = \"json\"\n").is_err()
        );
        assert!(toml_edit::de::from_str::<Spec>("[[reload]]\nhook = \"sh\"\n").is_err());
        let k: Spec = toml_edit::de::from_str(
            "[[reload]]\nhook = \"kwin-reconfigure\"\n\n[[reload]]\nhook = \"plasma-colorscheme\"\n\n\
             [[reload]]\nhook = \"plasma-wallpaper\"\npath = \"/w\"\n",
        )
        .unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(
            k.reload,
            [HookSpec::KwinReconfigure, HookSpec::PlasmaColorscheme, HookSpec::PlasmaWallpaper { path: "/w".into() }]
        );
        assert!(toml_edit::de::from_str::<Spec>("[[reload]]\nhook = \"plasma-wallpaper\"\n").is_err());
        assert!(toml_edit::de::from_str::<Spec>("[[output]]\npaht = \"a\"\n").is_err());
    }
}
