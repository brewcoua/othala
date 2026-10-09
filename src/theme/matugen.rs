//! Colours derived from a wallpaper by matugen.
//!
//! matugen supplies the Material 3 roles; the scheme keeps success, warning
//! and ansi0-15, because matugen's own base16 block is a set of near-greys
//! and would leave a terminal unreadable.
//!
//! Material 3 offers three accent hues and othala's vocabulary has four, so
//! accent follows the tertiary tone. In a dark scheme the `*_fixed_dim`
//! variants collapse onto their base role, which is why accent is not
//! `primary_fixed_dim`.
//!
//! The result is cached under `~/.cache/othala/matugen`, keyed by the image,
//! its size and mtime, and the mode: deriving a palette takes about a second,
//! and the switcher catalogue resolves every theme at once.

use std::path::Path;
use std::time::Duration;

use anyhow::{Context, Result, anyhow, bail};
use serde_json::Value;

use super::model::Colors;
use crate::sys::fs::{ambient_file, sha256, sha256_hex};
use crate::sys::{Cmd, Loc, Root, Sys};
use crate::txn::ops::fs::WriteFile;

/// othala role ← matugen colour.
const MAP: [(&str, &str); 16] = [
    ("base", "background"),
    ("surface", "surface_container_low"),
    ("surface_alt", "surface_container_high"),
    ("overlay", "surface_container_highest"),
    ("on_surface", "on_surface"),
    ("on_surface_dim", "on_surface_variant"),
    ("primary", "primary"),
    ("on_primary", "on_primary"),
    ("secondary", "secondary"),
    ("on_secondary", "on_secondary"),
    ("tertiary", "tertiary"),
    ("accent", "tertiary_fixed_dim"),
    ("error", "error"),
    ("on_error", "on_error"),
    ("border", "outline_variant"),
    ("border_active", "primary"),
];

/// Where the colours for `image` in `mode` are cached.
fn cache_loc(image: &Path, mode: &str) -> Result<Loc> {
    let stamp = match ambient_file(image)? {
        Some((_, m)) => format!("{}:{}", m.mtime.secs, m.len),
        None => "?".to_owned(),
    };
    let key = sha256_hex(&sha256(format!("{}\n{mode}\n{stamp}\n", image.display()).as_bytes()));
    Ok(Loc::new(Root::Cache, &format!("matugen/{}.json", &key[..32]))?)
}

/// Pick othala's roles out of matugen's JSON.
fn pick(json: &Value, mode: &str) -> Result<Colors> {
    let mut out = Colors::new();
    for (role, k) in MAP {
        let c = json
            .pointer(&format!("/colors/{k}/{mode}/color"))
            .and_then(Value::as_str)
            .ok_or_else(|| anyhow!("matugen output has no {k}"))?;
        out.insert(role.to_owned(), c.to_ascii_lowercase());
    }
    Ok(out)
}

/// The derived colours, and the cache write to plan when they were not
/// cached yet.
pub fn colors(sys: &Sys, image: &Path, mode: &str) -> Result<(Colors, Option<WriteFile>)> {
    let cache = cache_loc(image, mode)?;
    if let Some(text) = sys.fs.read_string(&cache)?
        && let Ok(c) = serde_json::from_str::<Colors>(&text)
    {
        return Ok((c, None));
    }

    if !sys.run.has("matugen") {
        bail!("required command missing: matugen");
    }
    let cmd = Cmd::new("matugen")
        .arg("image")
        .arg(image)
        .args(["--json", "hex", "--dry-run", "--quiet", "--mode", mode, "--prefer", "saturation"])
        .timeout(Duration::from_secs(60));
    let out = sys.run.run(&cmd)?;
    if !out.ok() {
        bail!("matugen could not derive colours from {}", image.display());
    }
    let json: Value = serde_json::from_slice(&out.stdout)
        .with_context(|| format!("could not read matugen output for {}", image.display()))?;
    let colors = pick(&json, mode).with_context(|| format!("could not read matugen output for {}", image.display()))?;
    let text = serde_json::to_string_pretty(&colors)?;
    Ok((colors, Some(WriteFile::new(cache, text, 0o644))))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn picks_every_role_for_the_mode() {
        let mut colors = serde_json::Map::new();
        for (_, k) in MAP {
            colors.insert(
                k.to_owned(),
                serde_json::json!({ "dark": { "color": "#ABCDEF" }, "light": { "color": "#000000" } }),
            );
        }
        let json = serde_json::json!({ "colors": colors });
        let c = pick(&json, "dark").unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(c.len(), 16);
        assert_eq!(c["accent"], "#abcdef");

        let e = pick(&serde_json::json!({ "colors": {} }), "dark").unwrap_err();
        assert_eq!(e.to_string(), "matugen output has no background");
    }
}
