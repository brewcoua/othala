//! The monitors Hyprland runs now, for `othala display` and the wallpaper
//! modes (SPECS.md §5.1).

use anyhow::{Context, Result};
use serde::Deserialize;

use crate::sys::{Cmd, Sys};

/// One entry of `hyprctl monitors all -j`, as much of it as othala reads.
#[derive(Clone, Debug, Deserialize)]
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

/// Every monitor, the disabled ones included.
pub fn all(sys: &Sys) -> Result<Vec<Monitor>> {
    let json = sys.run.stdout(&Cmd::new("hyprctl").args(["monitors", "all", "-j"]))?;
    serde_json::from_str(&json).context("reading hyprctl monitors")
}

/// The monitors showing a picture, the primary first: the one at 0,0, else
/// the first Hyprland lists.
pub fn enabled(mut monitors: Vec<Monitor>) -> Vec<Monitor> {
    monitors.retain(|m| !m.disabled);
    if let Some(i) = monitors.iter().position(|m| m.x == 0 && m.y == 0) {
        monitors[..=i].rotate_right(1);
    }
    monitors
}
