//! What a theme is made of, and what resolving one produces (config repo SPECS.md §3).

use std::collections::BTreeMap;

use indexmap::IndexMap;
use serde::{Deserialize, Serialize};
use serde_json::{Number, Value};

use crate::names::{SchemeName, ThemeName};

/// The role vocabulary (config repo SPECS.md §3.2). Every scheme defines all of it and
/// every emitter may rely on all of it; a scheme missing one fails here
/// rather than producing an unreadable widget somewhere nobody looks.
pub const ROLES: [&str; 34] = [
    "base",
    "surface",
    "surface_alt",
    "overlay",
    "on_surface",
    "on_surface_dim",
    "primary",
    "on_primary",
    "secondary",
    "on_secondary",
    "tertiary",
    "accent",
    "success",
    "warning",
    "error",
    "on_error",
    "border",
    "border_active",
    "ansi0",
    "ansi1",
    "ansi2",
    "ansi3",
    "ansi4",
    "ansi5",
    "ansi6",
    "ansi7",
    "ansi8",
    "ansi9",
    "ansi10",
    "ansi11",
    "ansi12",
    "ansi13",
    "ansi14",
    "ansi15",
];

/// Role → `#rrggbb`, in role order.
pub type Colors = IndexMap<String, String>;

/// `#rrggbb`, either case.
pub fn is_hex(s: &str) -> bool {
    let b = s.as_bytes();
    b.len() == 7 && b[0] == b'#' && b[1..].iter().all(u8::is_ascii_hexdigit)
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Shape {
    pub radius: u32,
    pub gap: u32,
    pub border: u32,
    pub blur: bool,
    /// Kept as written: `1.0` stays `1.0` in the state file.
    pub opacity: Number,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Layout {
    pub bar: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub density: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub dock: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bar_modules: Option<Vec<String>>,
    /// `all` or `primary`: which monitors show the bar.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bar_screens: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Fonts {
    pub ui: String,
    pub mono: String,
    pub size: Number,
}

/// `themes/<name>/theme.json`, merged with the overrides, before resolution.
/// The three tables stay loose until resolution checks they are all there,
/// so a theme missing one gets the message that says so.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ThemeSpec {
    #[serde(default)]
    pub name: Option<String>,
    #[serde(default)]
    pub scheme: Option<SchemeName>,
    #[serde(default)]
    pub match_wallpaper: Option<bool>,
    #[serde(default)]
    pub wallpaper: Option<String>,
    /// A machine's choice, set as an override rather than by a theme.
    #[serde(default)]
    pub wallpaper_mode: Option<Mode>,
    #[serde(default)]
    pub stretch: Option<Value>,
    #[serde(default)]
    pub shape: Option<Value>,
    #[serde(default)]
    pub layout: Option<Value>,
    #[serde(default)]
    pub fonts: Option<Value>,
}

/// `schemes/<name>.json`.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Scheme {
    #[serde(default)]
    pub name: Option<String>,
    #[serde(default)]
    pub variant: Option<String>,
    #[serde(default)]
    pub description: Option<String>,
    #[serde(default)]
    pub palette: IndexMap<String, String>,
    #[serde(default)]
    pub roles: IndexMap<String, String>,
}

impl Scheme {
    pub fn variant(&self) -> &str {
        self.variant.as_deref().unwrap_or("dark")
    }
}

/// One entry of `assets/wallpapers.json`.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WallpaperMeta {
    pub source_url: String,
    pub sha256: String,
    pub bytes: u64,
    #[serde(default)]
    pub themes: Vec<String>,
    #[serde(default)]
    pub attribution: String,
    /// The source's own tags (wallhaven's), for searching the switcher.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub tags: Vec<String>,
}

pub type Manifest = IndexMap<String, WallpaperMeta>;

/// How the wallpaper covers several monitors (config repo SPECS.md §5.1).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    /// The same picture on every monitor.
    #[default]
    Duplicate,
    /// A picture per monitor.
    Split,
    /// One picture across them all.
    Stretch,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Wallpaper {
    pub id: Option<String>,
    /// The picture: the primary monitor's under `split`, the one cut up
    /// under `stretch`. Colours matched to the wallpaper come from it.
    pub path: Option<String>,
    /// Set by `othala theme wallpaper <file>`, not by the theme; `reapply`
    /// carries it over.
    #[serde(rename = "override")]
    pub forced: bool,
    #[serde(default)]
    pub mode: Mode,
    /// Monitor name to the file hyprpaper shows there: the picks under
    /// `split`, the cut pieces under `stretch`, nothing under `duplicate`.
    #[serde(default)]
    pub screens: BTreeMap<String, String>,
}

/// The format of `theme.json` and `themes.json`, for the shell to compare
/// against. Raise it with a change to either that the shell would misread.
pub const SCHEMA: u32 = 1;

/// `$XDG_STATE_HOME/othala/theme.json`: a theme resolved. Read by the shell
/// (`Theme.qml`), Hyprland and the prompt, so its shape is a contract.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct State {
    /// [`SCHEMA`] when written; 0 in a file from before it, which makes
    /// `keep_stamp` see a change and write it once.
    #[serde(default)]
    pub schema: u32,
    pub theme: ThemeName,
    pub name: String,
    pub scheme: SchemeName,
    pub variant: String,
    pub match_wallpaper: bool,
    pub wallpaper: Wallpaper,
    pub colors: Colors,
    pub shape: Shape,
    pub layout: Layout,
    pub fonts: Fonts,
    /// Absent from a catalogue entry, which is how `emit --stdin` gets one.
    #[serde(default)]
    pub applied_at: String,
}

impl State {
    /// The file's bytes: pretty JSON and a newline, as jq wrote it.
    pub fn to_bytes(&self) -> anyhow::Result<Vec<u8>> {
        let mut s = serde_json::to_string_pretty(self)?;
        s.push('\n');
        Ok(s.into_bytes())
    }

    pub fn is_light(&self) -> bool {
        self.variant == "light"
    }

    /// The theme's opacity as two hex digits, for the formats that take a
    /// colour and its alpha as one word (mako, fuzzel).
    pub fn alpha_hex(&self) -> String {
        let o = self.shape.opacity.as_f64().unwrap_or(1.0);
        // awk's printf "%02x" truncates, as `as` does.
        #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
        let a = (o * 255.0 + 0.5).clamp(0.0, 255.0) as u8;
        format!("{a:02x}")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hex() {
        assert!(is_hex("#A0b1c2"));
        for s in ["", "#abc", "a0b1c2", "#a0b1cz", "#a0b1c2d"] {
            assert!(!is_hex(s), "{s}");
        }
    }

    #[test]
    fn roles_are_unique() {
        let mut r = ROLES.to_vec();
        r.sort_unstable();
        r.dedup();
        assert_eq!(r.len(), ROLES.len());
    }
}
