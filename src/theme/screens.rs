//! The monitors Hyprland (or Plasma, when it runs) shows now, for `othala display` and the wallpaper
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

/// One entry of `kscreen-doctor -j`'s `outputs`, as much of it as othala reads.
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct KOutput {
    name: String,
    connected: bool,
    enabled: bool,
    /// 1 is the primary.
    #[serde(default)]
    priority: u32,
    pos: KPoint,
    scale: f64,
    /// A `KScreen` enum: 1 none, 2 left, 4 inverted, 8 right.
    rotation: u8,
    current_mode_id: String,
    size: KSize,
    #[serde(rename = "sizeMM", default)]
    size_mm: KSize,
    modes: Vec<KMode>,
}

#[derive(Deserialize)]
struct KPoint {
    x: i32,
    y: i32,
}

#[derive(Default, Deserialize)]
struct KSize {
    width: u32,
    height: u32,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct KMode {
    id: String,
    refresh_rate: f64,
    size: KSize,
}

impl From<KOutput> for Monitor {
    fn from(o: KOutput) -> Self {
        let mode = o.modes.iter().find(|m| m.id == o.current_mode_id);
        let size = mode.map_or(&o.size, |m| &m.size);
        Self {
            transform: match o.rotation {
                2 => 1,
                4 => 2,
                8 => 3,
                _ => 0,
            },
            width: size.width,
            height: size.height,
            physical_width: o.size_mm.width,
            physical_height: o.size_mm.height,
            refresh_rate: mode.map_or(0.0, |m| m.refresh_rate),
            x: o.pos.x,
            y: o.pos.y,
            scale: o.scale,
            disabled: !o.enabled,
            name: o.name,
            ..Self::default()
        }
    }
}

#[derive(Deserialize)]
struct KScreen {
    outputs: Vec<KOutput>,
}

/// Whether Plasma shows the monitors: Hyprland is not up and `plasmashell` runs, as the Plasma
/// reload hooks check. The pid on stdout tells a real answer from a fake runner's silent success.
fn plasma_runs(sys: &Sys) -> bool {
    !sys.paths.session.hyprland
        && sys.run.has("pgrep")
        && sys
            .run
            .run(&Cmd::new("pgrep").args(["-x", "plasmashell"]))
            .is_ok_and(|o| o.ok() && !o.stdout_str().trim().is_empty())
}

/// The connected outputs `kscreen-doctor -j` lists.
fn kscreen(sys: &Sys) -> Result<Vec<KOutput>> {
    let json = sys.run.stdout(&Cmd::new("kscreen-doctor").arg("-j"))?;
    let all: KScreen = serde_json::from_str(&json).context("reading kscreen-doctor")?;
    Ok(all.outputs.into_iter().filter(|o| o.connected).collect())
}

/// Every monitor, the disabled ones included.
pub fn all(sys: &Sys) -> Result<Vec<Monitor>> {
    if plasma_runs(sys) {
        return Ok(kscreen(sys)?.into_iter().map(Monitor::from).collect());
    }
    hyprctl(sys, &["monitors", "all"])
}

/// `display.json`: what othala keeps about the monitors that Hyprland does
/// not, which is which one is the primary.
pub fn display_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "display.json")?)
}

/// The primary set with `othala display primary`, by output name; under Plasma, when none is
/// set, the one it makes the primary.
pub fn primary(sys: &Sys) -> Option<String> {
    let set = super::read_json(sys, &display_loc().ok()?).ok().flatten();
    if let Some(p) = set.as_ref().and_then(|d| d.get("primary")?.as_str()) {
        return Some(p.to_owned());
    }
    if !plasma_runs(sys) {
        return None;
    }
    kscreen(sys).ok()?.into_iter().find(|o| o.priority == 1).map(|o| o.name)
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    const KSCREEN: &str = r#"{"outputs":[
      {"id":3,"name":"DP-2","connected":true,"enabled":true,"priority":1,"pos":{"x":1920,"y":0},"scale":1,"rotation":1,
       "currentModeId":"65","size":{"height":1080,"width":1920},"sizeMM":{"height":293,"width":521},
       "modes":[{"id":"64","name":"1920x1080@60","refreshRate":60.0,"size":{"height":1080,"width":1920}},
                {"id":"65","name":"1920x1080@180","refreshRate":180.0030059814453,"size":{"height":1080,"width":1920}}]},
      {"id":1,"name":"HDMI-A-2","connected":true,"enabled":false,"priority":2,"pos":{"x":0,"y":0},"scale":1,"rotation":1,
       "currentModeId":"","size":{"height":0,"width":0},"modes":[]},
      {"id":2,"name":"DP-1","connected":true,"enabled":true,"priority":3,"pos":{"x":0,"y":0},"scale":1.5,"rotation":8,
       "currentModeId":"7","size":{"height":2160,"width":3840},"sizeMM":{"height":340,"width":600},
       "modes":[{"id":"7","name":"3840x2160@60","refreshRate":60.0,"size":{"height":2160,"width":3840}}]},
      {"id":4,"name":"DP-3","connected":false,"enabled":false,"priority":0,"pos":{"x":0,"y":0},"scale":1,"rotation":1,
       "currentModeId":"","size":{"height":0,"width":0},"modes":[]}]}"#;

    fn plasma(s: &Sandbox) {
        s.fake.on("pgrep -x plasmashell", FakeRunner::stdout(0, "123\n"));
        s.fake.on("kscreen-doctor -j", FakeRunner::stdout(0, KSCREEN));
    }

    #[test]
    fn plasma_outputs_become_monitors_and_the_primary_is_priority_one() {
        let s = Sandbox::new();
        plasma(&s);
        let ms = all(&s.sys).unwrap();
        let names: Vec<_> = ms.iter().map(|m| m.name.as_str()).collect();
        assert_eq!(names, ["DP-2", "HDMI-A-2", "DP-1"], "a disconnected output is skipped");
        let dp2 = &ms[0];
        assert_eq!((dp2.width, dp2.height, dp2.x, dp2.y, dp2.transform), (1920, 1080, 1920, 0, 0));
        assert_eq!((dp2.physical_width, dp2.physical_height), (521, 293));
        assert!((dp2.refresh_rate - 180.003).abs() < 0.001, "the current mode's rate, not the first");
        assert!(ms[1].disabled && !dp2.disabled);
        assert_eq!((ms[2].transform, ms[2].scale), (3, 1.5));
        assert_eq!(primary(&s.sys).as_deref(), Some("DP-2"));
        let shown = enabled(ms, primary(&s.sys).as_deref());
        assert_eq!(shown.iter().map(|m| m.name.as_str()).collect::<Vec<_>>(), ["DP-2", "DP-1"]);
    }

    #[test]
    fn display_json_still_names_the_primary_under_plasma() {
        let s = Sandbox::new();
        plasma(&s);
        s.put(&s.sys.paths.state.join("display.json"), r#"{"primary":"DP-1"}"#);
        assert_eq!(primary(&s.sys).as_deref(), Some("DP-1"));
    }

    #[test]
    fn without_plasma_hyprctl_is_asked() {
        let s = Sandbox::new();
        s.fake.on("pgrep", FakeRunner::fail(1, ""));
        s.fake.on("hyprctl monitors all -j", FakeRunner::stdout(0, "[]"));
        assert!(all(&s.sys).unwrap().is_empty());
        assert!(s.commands().iter().all(|c| !c.starts_with("kscreen-doctor")));
        assert_eq!(primary(&s.sys), None);
    }
}
