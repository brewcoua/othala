//! The monitors Hyprland runs now, for `othala display` and the wallpaper
//! modes (config repo SPECS.md §5.1).

use anyhow::{Context, Result};
use serde::Deserialize;
use serde::de::DeserializeOwned;

use crate::sys::{Cmd, Loc, Root, Sys};

/// One entry of `hyprctl monitors all -j`, as much of it as othala reads.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Monitor {
    pub name: String,
    #[serde(default)]
    pub description: String,
    pub width: u32,
    pub height: u32,
    /// Millimetres; 0 when the display does not say (projectors, some TVs).
    #[serde(default)]
    pub physical_width: u32,
    #[serde(default)]
    pub physical_height: u32,
    pub refresh_rate: f64,
    pub x: i32,
    pub y: i32,
    pub scale: f64,
    pub transform: u8,
    #[serde(default)]
    pub disabled: bool,
    #[serde(default)]
    pub vrr: bool,
    /// The output this one mirrors; `none` when it mirrors nothing.
    #[serde(default)]
    pub mirror_of: Option<String>,
    /// The DRM format, such as `XRGB2101010` at 10 bits a channel.
    #[serde(default)]
    pub current_format: String,
    /// Colour management, as `cm` in a monitor rule.
    #[serde(default)]
    pub color_management_preset: Option<String>,
    #[serde(default)]
    pub sdr_brightness: Option<f64>,
    #[serde(default)]
    pub sdr_saturation: Option<f64>,
    #[serde(default)]
    pub sdr_min_luminance: Option<f64>,
    #[serde(default)]
    pub sdr_max_luminance: Option<f64>,
}

impl Monitor {
    /// Turned a quarter, so the panel shows its mode on its side.
    fn sideways(&self) -> bool {
        self.transform % 2 == 1
    }

    /// The pixels a wallpaper fills, upright.
    pub fn pixels(&self) -> (u32, u32) {
        if self.sideways() { (self.height, self.width) } else { (self.width, self.height) }
    }

    /// Millimetres, upright.
    pub fn millimetres(&self) -> (u32, u32) {
        if self.sideways() {
            (self.physical_height, self.physical_width)
        } else {
            (self.physical_width, self.physical_height)
        }
    }

    /// The layout's own units, which `x` and `y` are in.
    pub fn logical(&self) -> (f64, f64) {
        let (w, h) = self.pixels();
        (f64::from(w) / self.scale, f64::from(h) / self.scale)
    }
}

/// What `hyprctl <query> -j` prints, parsed.
pub fn hyprctl<T: DeserializeOwned>(sys: &Sys, query: &[&str]) -> Result<T> {
    let json = sys.run.stdout(&Cmd::new("hyprctl").args(query).arg("-j"))?;
    serde_json::from_str(&json).with_context(|| format!("reading hyprctl {}", query[0]))
}

/// Every monitor, the disabled ones included.
pub fn all(sys: &Sys) -> Result<Vec<Monitor>> {
    hyprctl(sys, &["monitors", "all"])
}

/// `display.json`: what othala keeps about the monitors that Hyprland does
/// not, which is which one is the primary.
pub fn display_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "display.json")?)
}

/// The primary set with `othala display primary`, by output name.
pub fn primary(sys: &Sys) -> Option<String> {
    super::read_json(sys, &display_loc().ok()?).ok().flatten()?.get("primary")?.as_str().map(str::to_owned)
}

/// The monitors showing a picture, the primary first: `primary` when it is
/// one of them, else the one at 0,0, else the first Hyprland lists.
pub fn enabled(mut monitors: Vec<Monitor>, primary: Option<&str>) -> Vec<Monitor> {
    monitors.retain(|m| !m.disabled);
    let i = primary
        .and_then(|p| monitors.iter().position(|m| m.name == p))
        .or_else(|| monitors.iter().position(|m| m.x == 0 && m.y == 0));
    if let Some(i) = i {
        monitors[..=i].rotate_right(1);
    }
    monitors
}
