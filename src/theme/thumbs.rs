//! Wallpaper thumbnails for the Appearance page (docs/cli.md#thumbnails).
//!
//! They live in the cache, keyed by wallpaper id: the Appearance page opens
//! over the whole collection at once, and decoding the originals would make the
//! gallery wait on 100 MB of JPEG. A thumbnail that cannot be made is not an
//! error; the page falls back to the full-size image.

use std::io::Cursor;

use anyhow::{Context, Result};
use image::{DynamicImage, ImageDecoder, ImageFormat, ImageReader};

use crate::sys::{Kind, Loc, Root, Sys};
use crate::txn::ops::fs::WriteFile;

pub const WIDTH: u32 = 480;
pub const HEIGHT: u32 = 270;
/// Larger sources are not thumbnailed: nothing in the manifest comes close.
pub const MAX_SOURCE: u64 = 256 << 20;

pub fn loc(id: &str) -> Result<Loc> {
    Ok(Loc::new(Root::Cache, &format!("thumbs/{id}.png"))?)
}

/// A thumbnail for `src`: its path, and the write to plan when it is
/// missing or older than the source. `None` when one cannot be made.
pub fn plan(sys: &Sys, id: &str, src: &Loc) -> Option<(String, Option<WriteFile>)> {
    match build(sys, id, src) {
        Ok(r) => Some(r),
        Err(e) => {
            tracing::debug!("no thumbnail for {id}: {e:#}");
            None
        }
    }
}

fn build(sys: &Sys, id: &str, src: &Loc) -> Result<(String, Option<WriteFile>)> {
    let dest = loc(id)?;
    let shown = sys.fs.abs(&dest).display().to_string();
    let src_meta = sys.fs.stat(src)?.filter(|m| m.kind == Kind::File).context("source is not a file")?;
    if let Some(m) = sys.fs.stat(&dest)?
        && m.kind == Kind::File
        && (m.mtime.secs, m.mtime.nanos) > (src_meta.mtime.secs, src_meta.mtime.nanos)
    {
        return Ok((shown, None));
    }
    let bytes = sys.fs.read_capped(src, MAX_SOURCE)?.context("source vanished")?;
    let png = render(&bytes)?;
    Ok((shown, Some(WriteFile::new(dest, png, 0o644))))
}

/// Decode, turned upright, the first frame.
pub fn decode(bytes: &[u8]) -> Result<DynamicImage> {
    let mut decoder = ImageReader::new(Cursor::new(bytes)).with_guessed_format()?.into_decoder()?;
    let orientation = decoder.orientation()?;
    let mut img = DynamicImage::from_decoder(decoder)?;
    img.apply_orientation(orientation);
    Ok(img)
}

/// Decode, cover 480×270 from the centre, and encode as PNG.
pub fn render(bytes: &[u8]) -> Result<Vec<u8>> {
    let img = decode(bytes)?;

    // Crop to the target's aspect ratio around the centre, then scale down.
    let (w, h) = (u64::from(img.width()), u64::from(img.height()));
    let (cw, ch) = if w * u64::from(HEIGHT) > h * u64::from(WIDTH) {
        (h * u64::from(WIDTH) / u64::from(HEIGHT), h)
    } else {
        (w, w * u64::from(HEIGHT) / u64::from(WIDTH))
    };
    let (cw, ch) = (u32::try_from(cw.max(1))?, u32::try_from(ch.max(1))?);
    let img = img.crop_imm((img.width() - cw) / 2, (img.height() - ch) / 2, cw, ch);
    let img = img.thumbnail_exact(WIDTH, HEIGHT);

    let mut out = Cursor::new(Vec::new());
    img.write_to(&mut out, ImageFormat::Png)?;
    Ok(out.into_inner())
}

#[cfg(test)]
mod tests {
    use image::{GenericImageView as _, RgbImage};

    use super::*;

    #[test]
    fn covers_the_frame_from_the_centre() {
        // Tall: red top, blue middle, green bottom. The crop keeps the middle.
        let img = RgbImage::from_fn(100, 300, |_, y| match y {
            0..100 => image::Rgb([255, 0, 0]),
            100..200 => image::Rgb([0, 0, 255]),
            _ => image::Rgb([0, 255, 0]),
        });
        let mut src = Cursor::new(Vec::new());
        DynamicImage::ImageRgb8(img).write_to(&mut src, ImageFormat::Png).unwrap_or_else(|e| panic!("{e}"));
        let png = render(src.get_ref()).unwrap_or_else(|e| panic!("{e}"));
        let out = image::load_from_memory(&png).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(out.dimensions(), (WIDTH, HEIGHT));
        assert_eq!(out.get_pixel(WIDTH / 2, HEIGHT / 2).0[..3], [0, 0, 255]);
    }

    #[test]
    fn garbage_is_an_error() {
        assert!(render(b"not an image").is_err());
    }
}
