//! A wallpaper's colours, so wallpapers can be searched by feel
//! (docs/cli.md#the-catalogue): `othala wallpaper list orange dark`.
//!
//! Every pixel of the thumbnail falls into one of a dozen named families, by
//! hue for a colourful pixel and by lightness for a neutral one. The families
//! that cover enough of the picture are its names; the average of each of
//! the biggest is a swatch. Coarse on purpose: a search wants "red", not a
//! colour science.

use anyhow::Result;

/// The share of the picture a family needs before the picture is called by it.
const NAMED: f64 = 0.08;
/// The share a family needs to be a swatch at all, and how many are kept.
const SWATCH: f64 = 0.02;
const SWATCHES: usize = 5;

const FAMILIES: [&str; 12] =
    ["red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "brown", "black", "grey", "white"];

#[derive(Debug, Default, PartialEq, Eq)]
pub struct Palette {
    /// The main colours as `#rrggbb`, the most of the picture first.
    pub colors: Vec<String>,
    /// The families the picture is mostly made of, the most first, then
    /// `dark` or `light` for a picture that is mostly either.
    pub names: Vec<String>,
}

/// The family of one pixel, as an index into `FAMILIES`.
fn family(r: f64, g: f64, b: f64) -> usize {
    let (max, min) = (r.max(g).max(b), r.min(g).min(b));
    let chroma = max - min;
    let light = f64::midpoint(max, min);
    if max < 0.15 {
        return 9;
    }
    if chroma < 0.12 {
        return if light > 0.8 {
            11
        } else if light < 0.25 {
            9
        } else {
            10
        };
    }
    let hue = if r >= g && r >= b {
        60.0 * ((g - b) / chroma).rem_euclid(6.0)
    } else if g >= b {
        60.0 * ((b - r) / chroma + 2.0)
    } else {
        60.0 * ((r - g) / chroma + 4.0)
    };
    match hue {
        h if !(15.0..345.0).contains(&h) => 0,
        h if h < 45.0 => {
            if light < 0.4 {
                8
            } else {
                1
            }
        }
        h if h < 70.0 => 2,
        h if h < 165.0 => 3,
        h if h < 195.0 => 4,
        h if h < 255.0 => 5,
        h if h < 290.0 => 6,
        _ => 7,
    }
}

/// The palette of an encoded image, a thumbnail in practice.
pub fn of(bytes: &[u8]) -> Result<Palette> {
    let img = image::load_from_memory(bytes)?.to_rgb8();
    let mut sums = [[0.0f64; 3]; FAMILIES.len()];
    let mut counts = [0u64; FAMILIES.len()];
    let mut lightness = 0.0;
    for p in img.pixels() {
        let [r, g, b] = p.0.map(|c| f64::from(c) / 255.0);
        let f = family(r, g, b);
        counts[f] += 1;
        for (s, c) in sums[f].iter_mut().zip(p.0) {
            *s += f64::from(c);
        }
        lightness += f64::midpoint(r.max(g).max(b), r.min(g).min(b));
    }
    let total = counts.iter().sum::<u64>();
    if total == 0 {
        return Ok(Palette::default());
    }
    #[allow(clippy::cast_precision_loss)] // a thumbnail's pixel count
    let share = |f: usize| counts[f] as f64 / total as f64;
    let mut order: Vec<usize> = (0..FAMILIES.len()).filter(|&f| counts[f] > 0).collect();
    order.sort_by(|&a, &b| counts[b].cmp(&counts[a]));

    let colors = order
        .iter()
        .filter(|&&f| share(f) >= SWATCH)
        .take(SWATCHES)
        .map(|&f| {
            #[allow(clippy::cast_precision_loss, clippy::cast_possible_truncation, clippy::cast_sign_loss)]
            let [r, g, b] = sums[f].map(|s| (s / counts[f] as f64).round() as u8);
            format!("#{r:02x}{g:02x}{b:02x}")
        })
        .collect();
    let mut names: Vec<String> =
        order.iter().filter(|&&f| share(f) >= NAMED).map(|&f| FAMILIES[f].to_owned()).collect();
    #[allow(clippy::cast_precision_loss)]
    let mean = lightness / total as f64;
    if mean < 0.3 {
        names.push("dark".into());
    } else if mean > 0.7 {
        names.push("light".into());
    }
    Ok(Palette { colors, names })
}

#[cfg(test)]
mod tests {
    use std::io::Cursor;

    use image::{DynamicImage, ImageFormat, Rgb, RgbImage};

    use super::*;

    fn png(img: RgbImage) -> Vec<u8> {
        let mut out = Cursor::new(Vec::new());
        DynamicImage::ImageRgb8(img).write_to(&mut out, ImageFormat::Png).unwrap_or_else(|e| panic!("{e}"));
        out.into_inner()
    }

    #[test]
    fn names_families_by_hue_and_lightness() {
        let cases = [
            ([220, 30, 30], "red"),
            ([240, 140, 30], "orange"),
            ([110, 60, 20], "brown"),
            ([230, 210, 40], "yellow"),
            ([40, 170, 60], "green"),
            ([30, 170, 170], "teal"),
            ([30, 80, 220], "blue"),
            ([130, 40, 200], "purple"),
            ([230, 60, 170], "pink"),
            ([10, 10, 14], "black"),
            ([128, 128, 128], "grey"),
            ([245, 245, 240], "white"),
        ];
        for ([r, g, b], name) in cases {
            let f = family(f64::from(r) / 255.0, f64::from(g) / 255.0, f64::from(b) / 255.0);
            assert_eq!(FAMILIES[f], name, "{r},{g},{b}");
        }
    }

    #[test]
    fn mostly_one_colour_leads_and_small_ones_are_not_named() {
        // 70% dark blue, 25% orange, 5% white.
        let img = RgbImage::from_fn(100, 100, |x, _| match x {
            0..70 => Rgb([20, 40, 120]),
            70..95 => Rgb([240, 140, 30]),
            _ => Rgb([250, 250, 250]),
        });
        let p = of(&png(img)).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(p.names, ["blue", "orange"]);
        assert_eq!(p.colors, ["#142878", "#f08c1e", "#fafafa"]);
    }

    #[test]
    fn a_dark_picture_says_so() {
        let p = of(&png(RgbImage::from_pixel(10, 10, Rgb([60, 20, 90])))).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(p.names, ["purple", "dark"]);
    }
}
