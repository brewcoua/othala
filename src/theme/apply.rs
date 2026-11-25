//! Planning a look change: everything `othala preset use` and friends write,
//! in one transaction.
//!
//! The order is the bash's: local.toml (for `set`/`unset`), the matugen
//! cache, theme.json, every emitter's files, the catalogue, and the
//! reloads last. The reloads cannot be undone, so nothing reversible may
//! come after them; they run only for emitters whose files changed, which
//! keeps a reapply of the same theme quiet.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

use anyhow::{Context, Result};
use serde_json::{Map, Value};

use super::local_toml::{self, LocalToml};
use super::model::{Mode, State};
use super::resolve::{keep_stamp, resolve};
use super::{index, read_state, screens, state_loc, stretch, wallpaper_override};
use crate::emit;
use crate::names::PresetName;
use crate::sys::fs::ambient_file;
use crate::sys::{Kind, Loc, Sys};
use crate::txn::op::{Action, Op, Precheck};
use crate::txn::ops::fs::WriteFile;
use crate::txn::ops::reload::{Hook, Reload};

/// State and generated files are readable by the shell and the apps.
const MODE: u32 = 0o644;

/// Which wallpaper the preset gets.
#[derive(Clone, Debug)]
pub enum Wallpaper {
    /// The preset's own (`preset use`, `theme wallpaper --own`).
    Own,
    /// The one set with `theme wallpaper`, when there is one (`reapply`,
    /// `set`, `unset`).
    Carry,
    /// This file (`theme wallpaper <path>`), on one monitor under `split`
    /// (`--screen`).
    Force { path: PathBuf, screen: Option<String> },
    /// A user preset's (`preset use`): its wallpaper, or the base's own, and
    /// its picks under split.
    Preset { path: Option<PathBuf>, screens: BTreeMap<String, String> },
}

pub struct Request {
    pub preset: PresetName,
    pub wallpaper: Wallpaper,
    /// The new `[overrides]`, for `set`, `unset` and `preset use`.
    pub overrides: Option<Map<String, Value>>,
    /// Whether local.toml's `preset` becomes `preset` (`preset use`).
    pub pin: bool,
}

pub struct Plan {
    pub state: State,
    pub ops: Vec<Op>,
    pub warnings: Vec<String>,
    /// theme.json and the generated files that would change, for `othala
    /// diff`. The caches and the catalogue are not drift.
    pub pending: Vec<Pending>,
}

/// A file the plan would write.
pub struct Pending {
    pub loc: Loc,
    /// Whether it does not exist yet.
    pub new: bool,
}

fn changed(sys: &Sys, w: &WriteFile) -> Result<bool> {
    Ok(!matches!(w.precheck(sys)?, Precheck::AlreadyDone))
}

fn pending(sys: &Sys, w: &WriteFile) -> Result<Option<Pending>> {
    if !changed(sys, w)? {
        return Ok(None);
    }
    Ok(Some(Pending { loc: w.loc.clone(), new: !sys.fs.exists(&w.loc)? }))
}

/// Resolve the preset and render every emitter. Nothing is written.
pub fn plan(sys: &Sys, req: &Request) -> Result<Plan> {
    let local = LocalToml::read(sys)?;
    let mut ops: Vec<Op> = Vec::new();

    // local.toml first: the preset resolves against the overrides it will hold.
    let (overrides, local_changed) = match &req.overrides {
        Some(new) => {
            let text = local.render_with(new, req.pin.then(|| req.preset.as_str()))?;
            let w = WriteFile::new(local_toml::loc()?, text.clone(), MODE);
            let changed = changed(sys, &w)?;
            if changed {
                ops.push(w.into());
            }
            // In file order, as the file will be read back.
            (LocalToml::parse(&text)?.overrides(), changed)
        }
        None => (local.overrides(), false),
    };

    let prev = read_state(sys);
    // Resolving checks the value; a bad one fails there.
    let mode: Mode =
        overrides.get("wallpaper_mode").and_then(|v| serde_json::from_value(v.clone()).ok()).unwrap_or_default();
    let mut warnings = Vec::new();
    let monitors = if mode == Mode::Duplicate {
        Vec::new()
    } else {
        screens::all(sys).map_or_else(
            |e| {
                warnings.push(format!("no monitors to lay the wallpaper out on ({e:#}); it shows on all of them"));
                Vec::new()
            },
            |ms| screens::enabled(ms, screens::primary(sys).as_deref()),
        )
    };
    let primary = monitors.first().map(|m| m.name.as_str());
    let (picks, forced) = picks(sys, &req.wallpaper, mode, primary, prev.as_ref())?;
    let mut r = resolve(sys, &req.preset, forced.as_deref(), &overrides)?;
    if mode == Mode::Split
        && let Some(own) = primary.and_then(|p| picks.get(p))
        && r.state.wallpaper.path.as_ref() != Some(own)
    {
        // The primary moved to a monitor showing another pick.
        r = resolve(sys, &req.preset, Some(Path::new(own)), &overrides)?;
    }
    r.warnings.extend(warnings);

    let mut seen = BTreeSet::new();
    for w in r.cache {
        if seen.insert(w.loc.clone()) {
            ops.push(w.into());
        }
    }
    ops.extend(lay_out(sys, &mut r.state, &r.stretch, &monitors, picks, &mut r.warnings)?);
    keep_stamp(&mut r.state, prev.as_ref());
    let mut drift = Vec::new();
    let state = WriteFile::new(state_loc()?, r.state.to_bytes()?, MODE);
    drift.extend(pending(sys, &state)?);
    ops.push(state.into());

    let mut hooks: Vec<Hook> = Vec::new();
    for e in emit::all(sys)? {
        let out = emit::render(sys, &e, &r.state)?;
        let mut any = false;
        for w in out.files {
            if let Some(p) = pending(sys, &w)? {
                any = true;
                drift.push(p);
            }
            ops.push(w.into());
        }
        if any {
            for h in out.hooks {
                if !hooks.contains(&h) {
                    hooks.push(h);
                }
            }
        }
    }

    // The Appearance page shows what it would get, so the catalogue follows an
    // override or a new preset rather than waiting to be rebuilt by hand.
    if local_changed || index::stale(sys)? {
        let idx = index::build(sys, &overrides).context("could not build the catalogue")?;
        for w in idx.cache {
            if seen.insert(w.loc.clone()) {
                ops.push(w.into());
            }
        }
        ops.push(idx.file.into());
    }

    ops.extend(hooks.into_iter().map(|h| Reload::new(h).into()));
    Ok(Plan { state: r.state, ops, warnings: r.warnings, pending: drift })
}

fn canonical(path: &Path) -> Result<PathBuf> {
    let (canon, m) = ambient_file(path)?.ok_or_else(|| anyhow::anyhow!("no such wallpaper: {}", path.display()))?;
    if m.kind != Kind::File {
        anyhow::bail!("no such wallpaper: {}", path.display());
    }
    Ok(canon)
}

/// Under split, each monitor's pick, carried over from the last apply; and
/// the wallpaper to resolve with, which is the primary's pick.
fn picks(
    sys: &Sys,
    wallpaper: &Wallpaper,
    mode: Mode,
    primary: Option<&str>,
    prev: Option<&State>,
) -> Result<(BTreeMap<String, String>, Option<PathBuf>)> {
    let carried = || {
        prev.filter(|p| p.wallpaper.mode == Mode::Split)
            .map(|p| p.wallpaper.screens.iter().map(|(k, v)| (k.clone(), super::current_path(sys, v))).collect())
            .unwrap_or_default()
    };
    Ok(match wallpaper {
        Wallpaper::Own => (BTreeMap::new(), None),
        Wallpaper::Carry => (carried(), wallpaper_override(sys)),
        Wallpaper::Force { path, screen: Some(s) } if mode == Mode::Split => {
            let canon = canonical(path)?;
            let mut picks = carried();
            picks.insert(s.clone(), canon.display().to_string());
            let forced = if primary.is_none_or(|p| p == s) { Some(canon) } else { wallpaper_override(sys) };
            (picks, forced)
        }
        Wallpaper::Force { path, .. } => (BTreeMap::new(), Some(path.clone())),
        Wallpaper::Preset { path, screens } => (screens.clone(), path.clone()),
    })
}

/// What each monitor shows, into the state, and the stretched pieces to
/// cut or drop.
fn lay_out(
    sys: &Sys,
    state: &mut State,
    how: &stretch::Stretch,
    monitors: &[screens::Monitor],
    mut picks: BTreeMap<String, String>,
    warnings: &mut Vec<String>,
) -> Result<Vec<Op>> {
    let mut ops = Vec::new();
    let wp = &mut state.wallpaper;
    match (wp.mode, &wp.path) {
        (Mode::Split, Some(path)) => {
            // Entering split, every monitor starts on the wallpaper. A
            // monitor unplugged keeps its pick for when it is back.
            for m in monitors {
                picks.entry(m.name.clone()).or_insert_with(|| path.clone());
            }
            wp.screens = picks;
        }
        (Mode::Stretch, Some(path)) if !monitors.is_empty() => {
            let base = state.colors.get("base").map_or("#000000", String::as_str);
            match stretch::plan(sys, Path::new(path), monitors, how, base) {
                Ok((pieces, cut)) => {
                    wp.screens = pieces;
                    ops.extend(cut);
                }
                Err(e) => warnings.push(format!("could not stretch the wallpaper ({e:#}); it shows on every monitor")),
            }
        }
        _ => {}
    }
    if wp.mode != Mode::Stretch {
        ops.extend(stretch::clear(sys)?);
    }
    Ok(ops)
}
