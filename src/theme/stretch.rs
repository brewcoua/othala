//! One wallpaper across every monitor (config repo SPECS.md §5.1). hyprpaper shows a
//! picture per monitor, so the picture is cut into a piece per monitor,
//! each at that monitor's resolution, kept in the cache.

use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;
use std::io::Cursor;
use std::path::Path;

use anyhow::{Context, Result, anyhow, bail};
use image::imageops::{self, FilterType};
use image::{DynamicImage, ImageFormat, Rgb, RgbImage};
use serde::Deserialize;
use serde_json::Value;

use super::screens::Monitor;
use super::thumbs;
use crate::sys::fs::{ambient_file, ambient_read, sha256, sha256_hex};
use crate::sys::{Loc, Root, Sys};
use crate::txn::Op;
use crate::txn::ops::fs::{Remove, WriteFile};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Fit {
    /// Fill every monitor, cutting off what overhangs.
    #[default]
    Cover,
    /// Show the whole picture, the rest in the scheme's base colour.
    Contain,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Anchor {
    Top,
    #[default]
    Center,
    Bottom,
}

/// `[overrides.stretch]`.
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Stretch {
    pub fit: Fit,
    pub anchor: Anchor,
    /// What the frames between two monitors hide: millimetres when
    /// `physical`, layout pixels otherwise.
    pub bezel: f64,
    /// Size the monitors by their panels, so a line crosses from a small
    /// dense one to a big coarse one without a step.
    pub physical: bool,
}

impl Stretch {
    pub fn parse(v: Option<&Value>) -> Result<Self> {
        let s: Self = v.map(|v| serde_json::from_value(v.clone())).transpose()?.unwrap_or_default();
        if !(s.bezel.is_finite() && s.bezel >= 0.0) {
            bail!("stretch.bezel must be 0 or more");
        }
        Ok(s)
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Rect {
    pub x: f64,
    pub y: f64,
    pub w: f64,
    pub h: f64,
}

/// Each monitor on the canvas the picture is fitted to, in layout pixels
/// or millimetres, with the bezels between them. Monitors are placed from
/// the first by the edges they share in Hyprland's layout; one sharing
/// none keeps its layout offset from the first.
#[allow(clippy::many_single_char_names)]
fn place(ms: &[Monitor], o: &Stretch) -> Vec<Rect> {
    let logical: Vec<(f64, f64)> = ms.iter().map(Monitor::logical).collect();
    let mm = |i: usize| f64::from(ms[i].millimetres().0);
    // Canvas units per layout pixel. A monitor that does not give its size
    // gets the others' average.
    let known: Vec<f64> = (0..ms.len()).filter(|&i| o.physical && mm(i) > 0.0).map(|i| mm(i) / logical[i].0).collect();
    #[allow(clippy::cast_precision_loss)]
    let avg = if known.is_empty() { 1.0 } else { known.iter().sum::<f64>() / known.len() as f64 };
    let k: Vec<f64> =
        (0..ms.len()).map(|i| if o.physical && mm(i) > 0.0 { mm(i) / logical[i].0 } else { avg }).collect();
    let size = |i: usize| (logical[i].0 * k[i], logical[i].1 * k[i]);

    let mut at: Vec<Option<(f64, f64)>> = vec![None; ms.len()];
    if let Some(first) = at.first_mut() {
        *first = Some((0.0, 0.0));
    }
    let mut moved = true;
    while moved {
        moved = false;
        for i in 0..ms.len() {
            let Some((ax, ay)) = at[i] else { continue };
            let (ix, iy, (iw, ih)) = (f64::from(ms[i].x), f64::from(ms[i].y), logical[i]);
            for j in 0..ms.len() {
                if at[j].is_some() {
                    continue;
                }
                let (jx, jy, (jw, jh)) = (f64::from(ms[j].x), f64::from(ms[j].y), logical[j]);
                let beside = jy < iy + ih && iy < jy + jh;
                let stacked = jx < ix + iw && ix < jx + jw;
                let touch = |a: f64, b: f64| (a - b).abs() < 1.0;
                let (cw, ch) = size(i);
                let (jcw, jch) = size(j);
                at[j] = if beside && touch(jx, ix + iw) {
                    Some((ax + cw + o.bezel, ay + (jy - iy) * k[i]))
                } else if beside && touch(ix, jx + jw) {
                    Some((ax - o.bezel - jcw, ay + (jy - iy) * k[i]))
                } else if stacked && touch(jy, iy + ih) {
                    Some((ax + (jx - ix) * k[i], ay + ch + o.bezel))
                } else if stacked && touch(iy, jy + jh) {
                    Some((ax + (jx - ix) * k[i], ay - o.bezel - jch))
                } else {
                    None
                };
                moved |= at[j].is_some();
            }
        }
    }
    (0..ms.len())
        .map(|i| {
            let (x, y) =
                at[i].unwrap_or_else(|| (f64::from(ms[i].x - ms[0].x) * avg, f64::from(ms[i].y - ms[0].y) * avg));
            let (w, h) = size(i);
            Rect { x, y, w, h }
        })
        .collect()
}

/// What each monitor shows of an `iw`×`ih` picture, in the picture's
/// pixels. Under `contain` a crop runs past the picture's edges.
pub fn crops(ms: &[Monitor], o: &Stretch, iw: u32, ih: u32) -> Vec<Rect> {
    let rects = place(ms, o);
    let x0 = rects.iter().map(|r| r.x).fold(f64::INFINITY, f64::min);
    let y0 = rects.iter().map(|r| r.y).fold(f64::INFINITY, f64::min);
    let bw = rects.iter().map(|r| r.x + r.w).fold(f64::NEG_INFINITY, f64::max) - x0;
    let bh = rects.iter().map(|r| r.y + r.h).fold(f64::NEG_INFINITY, f64::max) - y0;
    let (iw, ih) = (f64::from(iw), f64::from(ih));
    let s = match o.fit {
        Fit::Cover => (bw / iw).max(bh / ih),
        Fit::Contain => (bw / iw).min(bh / ih),
    };
    let (dw, dh) = (iw * s, ih * s);
    let ox = x0 + (bw - dw) / 2.0;
    let oy = y0
        + match o.anchor {
            Anchor::Top => 0.0,
            Anchor::Center => (bh - dh) / 2.0,
            Anchor::Bottom => bh - dh,
        };
    rects.iter().map(|r| Rect { x: (r.x - ox) / s, y: (r.y - oy) / s, w: r.w / s, h: r.h / s }).collect()
}

/// A non-negative pixel count or offset.
#[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
fn px(v: f64) -> u32 {
    v.max(0.0) as u32
}

fn rgb(hex: &str) -> Result<Rgb<u8>> {
    let n = u32::from_str_radix(hex.trim_start_matches('#'), 16).with_context(|| format!("not a colour: {hex}"))?;
    let [_, r, g, b] = n.to_be_bytes();
    Ok(Rgb([r, g, b]))
}

/// `crop` of `img`, scaled to `size`, as PNG; what lies off the picture is
/// `fill`.
fn cut(img: &DynamicImage, crop: Rect, size: (u32, u32), fill: Rgb<u8>) -> Result<Vec<u8>> {
    let (ow, oh) = size;
    let mut out = RgbImage::from_pixel(ow, oh, fill);
    let (iw, ih) = (f64::from(img.width()), f64::from(img.height()));
    let (sx0, sy0) = (crop.x.max(0.0), crop.y.max(0.0));
    let (sx1, sy1) = ((crop.x + crop.w).min(iw), (crop.y + crop.h).min(ih));
    let (fx, fy) = (f64::from(ow) / crop.w, f64::from(oh) / crop.h);
    let (dx0, dy0) = (((sx0 - crop.x) * fx).round(), ((sy0 - crop.y) * fy).round());
    let (dx1, dy1) =
        (((sx1 - crop.x) * fx).round().min(f64::from(ow)), ((sy1 - crop.y) * fy).round().min(f64::from(oh)));
    if dx1 > dx0 && dy1 > dy0 {
        let (cx, cy) = (px(sx0.floor()), px(sy0.floor()));
        let piece = img
            .crop_imm(cx, cy, px(sx1.ceil()) - cx, px(sy1.ceil()) - cy)
            .resize_exact(px(dx1 - dx0), px(dy1 - dy0), FilterType::CatmullRom)
            .to_rgb8();
        imageops::replace(&mut out, &piece, i64::from(px(dx0)), i64::from(px(dy0)));
    }
    let mut buf = Cursor::new(Vec::new());
    out.write_to(&mut buf, ImageFormat::Png)?;
    Ok(buf.into_inner())
}

fn dir() -> Result<Loc> {
    Ok(Loc::new(Root::Cache, "stretch")?)
}

/// The pieces of `src` for `monitors`, by monitor name, and the cache
/// writes and removals that leave `stretch/` holding just those. Pieces
/// already cut for the same picture, layout and options are kept.
pub fn plan(
    sys: &Sys,
    src: &Path,
    monitors: &[Monitor],
    o: &Stretch,
    fill: &str,
) -> Result<(BTreeMap<String, String>, Vec<Op>)> {
    let (canon, meta) = ambient_file(src)?.ok_or_else(|| anyhow!("no such wallpaper: {}", src.display()))?;
    let mut stamp = format!("{}\n{}:{}\n{o:?}\n{fill}\n", canon.display(), meta.mtime.secs, meta.len);
    for m in monitors {
        let _ = writeln!(
            stamp,
            "{} {}x{} {}x{}mm at {},{} scale {} transform {}",
            m.name, m.width, m.height, m.physical_width, m.physical_height, m.x, m.y, m.scale, m.transform
        );
    }
    let key = sha256_hex(&sha256(stamp.as_bytes()));
    let dir = dir()?;

    let mut screens = BTreeMap::new();
    let mut ops: Vec<Op> = Vec::new();
    let mut keep = BTreeSet::new();
    let mut decoded: Option<(DynamicImage, Vec<Rect>)> = None;
    for (i, m) in monitors.iter().enumerate() {
        let name = format!("{}-{}.png", &key[..16], m.name);
        let loc = dir.join(&name)?;
        if !sys.fs.exists(&loc)? {
            if decoded.is_none() {
                let bytes = ambient_read(&canon, thumbs::MAX_SOURCE)
                    .found()
                    .ok_or_else(|| anyhow!("could not read {}", canon.display()))?;
                let img = thumbs::decode(&bytes).with_context(|| format!("{} is not an image", canon.display()))?;
                let c = crops(monitors, o, img.width(), img.height());
                decoded = Some((img, c));
            }
            let Some((img, c)) = &decoded else { unreachable!() };
            ops.push(WriteFile::new(loc.clone(), cut(img, c[i], m.pixels(), rgb(fill)?)?, 0o644).into());
        }
        screens.insert(m.name.clone(), sys.fs.abs(&loc).display().to_string());
        keep.insert(name);
    }
    for n in sys.fs.list(&dir)? {
        if !keep.contains(&n) {
            ops.push(Remove { loc: dir.join(&n)?, prune_up_to: None }.into());
        }
    }
    Ok((screens, ops))
}

/// The cache holds pieces only while stretching.
pub fn clear(sys: &Sys) -> Result<Vec<Op>> {
    let dir = dir()?;
    sys.fs.list(&dir)?.iter().map(|n| Ok(Remove { loc: dir.join(n)?, prune_up_to: None }.into())).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mon(name: &str, (w, h): (u32, u32), (x, y): (i32, i32), scale: f64, mm: (u32, u32)) -> Monitor {
        Monitor {
            name: name.into(),
            description: String::new(),
            width: w,
            height: h,
            physical_width: mm.0,
            physical_height: mm.1,
            refresh_rate: 60.0,
            x,
            y,
            scale,
            transform: 0,
            ..Monitor::default()
        }
    }

    fn close(a: Rect, b: Rect) {
        let d = (a.x - b.x).abs() + (a.y - b.y).abs() + (a.w - b.w).abs() + (a.h - b.h).abs();
        assert!(d < 1e-6, "{a:?} != {b:?}");
    }

    #[test]
    fn side_by_side_covers_the_pair() {
        let ms = [mon("A", (1920, 1080), (0, 0), 1.0, (0, 0)), mon("B", (1920, 1080), (1920, 0), 1.0, (0, 0))];
        // A 3840×1080 picture fits exactly.
        let c = crops(&ms, &Stretch::default(), 3840, 1080);
        close(c[0], Rect { x: 0.0, y: 0.0, w: 1920.0, h: 1080.0 });
        close(c[1], Rect { x: 1920.0, y: 0.0, w: 1920.0, h: 1080.0 });
    }

    #[test]
    fn cover_crops_the_middle_and_anchors_move_it() {
        let ms = [mon("A", (1000, 500), (0, 0), 1.0, (0, 0)), mon("B", (1000, 500), (1000, 0), 1.0, (0, 0))];
        // A square 1000 picture over a 2000×500 canvas: scaled ×2, 500 rows
        // of 2000 shown.
        let c = crops(&ms, &Stretch::default(), 1000, 1000);
        close(c[0], Rect { x: 0.0, y: 375.0, w: 500.0, h: 250.0 });
        let top = crops(&ms, &Stretch { anchor: Anchor::Top, ..Stretch::default() }, 1000, 1000);
        assert!(top[0].y.abs() < 1e-9);
        let bottom = crops(&ms, &Stretch { anchor: Anchor::Bottom, ..Stretch::default() }, 1000, 1000);
        close(bottom[1], Rect { x: 500.0, y: 750.0, w: 500.0, h: 250.0 });
    }

    #[test]
    fn contain_letterboxes() {
        let ms = [mon("A", (1000, 500), (0, 0), 1.0, (0, 0)), mon("B", (1000, 500), (1000, 0), 1.0, (0, 0))];
        let c = crops(&ms, &Stretch { fit: Fit::Contain, ..Stretch::default() }, 1000, 1000);
        // Scaled ×0.5: 500×500 centred in 2000×500, so A starts 1500 source
        // pixels left of the picture.
        close(c[0], Rect { x: -1500.0, y: 0.0, w: 2000.0, h: 1000.0 });
    }

    #[test]
    fn bezels_hide_part_of_the_picture() {
        let ms = [mon("A", (1000, 500), (0, 0), 1.0, (0, 0)), mon("B", (1000, 500), (1000, 0), 1.0, (0, 0))];
        let c = crops(&ms, &Stretch { bezel: 100.0, ..Stretch::default() }, 2100, 500);
        close(c[1], Rect { x: 1100.0, y: 0.0, w: 1000.0, h: 500.0 });
    }

    #[test]
    fn stacked_and_scaled_monitors_meet_in_layout_pixels() {
        // A 4K panel at scale 2 is 1920 layout pixels wide, the same as the
        // 1080p one under it.
        let ms = [mon("A", (3840, 2160), (0, 0), 2.0, (0, 0)), mon("B", (1920, 1080), (0, 1080), 1.0, (0, 0))];
        let c = crops(&ms, &Stretch::default(), 1920, 2160);
        close(c[0], Rect { x: 0.0, y: 0.0, w: 1920.0, h: 1080.0 });
        close(c[1], Rect { x: 0.0, y: 1080.0, w: 1920.0, h: 1080.0 });
    }

    #[test]
    fn physical_sizes_the_monitors_by_their_panels() {
        // Same pixels, but B is twice as big: under physical it takes twice
        // the picture.
        let ms = [mon("A", (1000, 500), (0, 0), 1.0, (300, 150)), mon("B", (1000, 500), (1000, 0), 1.0, (600, 300))];
        let o = Stretch { physical: true, ..Stretch::default() };
        let c = crops(&ms, &o, 900, 300);
        close(c[0], Rect { x: 0.0, y: 0.0, w: 300.0, h: 150.0 });
        close(c[1], Rect { x: 300.0, y: 0.0, w: 600.0, h: 300.0 });
    }

    #[test]
    fn a_rotated_monitor_is_upright() {
        let mut m = mon("A", (1920, 1080), (0, 0), 1.0, (0, 0));
        m.transform = 1;
        assert_eq!(m.pixels(), (1080, 1920));
    }

    #[test]
    fn cut_fills_what_lies_off_the_picture() {
        let img = DynamicImage::ImageRgb8(RgbImage::from_pixel(10, 10, Rgb([255, 0, 0])));
        let png = cut(&img, Rect { x: -10.0, y: 0.0, w: 20.0, h: 10.0 }, (20, 10), Rgb([0, 0, 255])).unwrap();
        let out = image::load_from_memory(&png).unwrap().to_rgb8();
        assert_eq!(out.get_pixel(2, 5).0, [0, 0, 255]);
        assert_eq!(out.get_pixel(17, 5).0, [255, 0, 0]);
    }

    #[test]
    fn bad_options_are_refused() {
        assert!(Stretch::parse(Some(&serde_json::json!({ "fit": "zoom" }))).is_err());
        assert!(Stretch::parse(Some(&serde_json::json!({ "bezel": -1 }))).is_err());
        assert_eq!(Stretch::parse(None).unwrap(), Stretch::default());
    }
}
