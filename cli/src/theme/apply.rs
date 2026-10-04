//! Planning a theme change: everything `othala theme use` and friends write,
//! in one transaction.
//!
//! The order is the bash's: local.toml (for `set`/`unset`), the matugen
//! cache, theme.json, every emitter's files, the switcher catalogue, and the
//! reloads last. The reloads cannot be undone, so nothing reversible may
//! come after them; they run only for emitters whose files changed, which
//! keeps a reapply of the same theme quiet.

use std::collections::BTreeSet;
use std::path::PathBuf;

use anyhow::{Context, Result};
use serde_json::{Map, Value};

use super::local_toml::{self, LocalToml};
use super::model::State;
use super::resolve::{keep_stamp, resolve};
use super::{index, read_state_value, state_loc, wallpaper_override};
use crate::emit;
use crate::names::ThemeName;
use crate::sys::{Loc, Sys};
use crate::txn::op::{Action, Op, Precheck};
use crate::txn::ops::fs::WriteFile;
use crate::txn::ops::reload::{Hook, Reload};

/// State and generated files are readable by the shell and the apps.
const MODE: u32 = 0o644;

/// Which wallpaper the theme gets.
#[derive(Clone, Debug)]
pub enum Wallpaper {
    /// The theme's own (`theme use`).
    Own,
    /// The one set with `theme wallpaper`, when there is one (`reapply`,
    /// `set`, `unset`).
    Carry,
    /// This file (`theme wallpaper <path>`).
    Force(PathBuf),
}

pub struct Request {
    pub theme: ThemeName,
    pub wallpaper: Wallpaper,
    /// The new `[overrides]`, for `set` and `unset`.
    pub overrides: Option<Map<String, Value>>,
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

/// Resolve the theme and render every emitter. Nothing is written.
pub fn plan(sys: &Sys, req: &Request) -> Result<Plan> {
    let local = LocalToml::read(sys)?;
    let mut ops: Vec<Op> = Vec::new();

    // local.toml first: the theme resolves against the overrides it will hold.
    let (overrides, local_changed) = match &req.overrides {
        Some(new) => {
            let text = local.render_with(new)?;
            let w = WriteFile::new(local_toml::loc(), text.clone(), MODE);
            let changed = changed(sys, &w)?;
            if changed {
                ops.push(w.into());
            }
            // In file order, as the file will be read back.
            (LocalToml::parse(&text)?.overrides(), changed)
        }
        None => (local.overrides(), false),
    };
    if req.overrides.is_none() && local.migrated {
        ops.push(WriteFile::new(local_toml::loc(), local.doc.to_string(), MODE).into());
    }
    ops.extend(super::migrate::stale(sys)?);

    let forced = match &req.wallpaper {
        Wallpaper::Own => None,
        Wallpaper::Carry => wallpaper_override(sys),
        Wallpaper::Force(p) => Some(p.clone()),
    };
    let mut r = resolve(sys, &req.theme, forced.as_deref(), &overrides)?;
    let prev: Option<State> = read_state_value(sys).and_then(|v| serde_json::from_value(v).ok());
    keep_stamp(&mut r.state, prev.as_ref());

    let mut seen = BTreeSet::new();
    for w in r.cache {
        if seen.insert(w.loc.clone()) {
            ops.push(w.into());
        }
    }
    let mut drift = Vec::new();
    let state = WriteFile::new(state_loc(), r.state.to_bytes()?, MODE);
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

    // The switcher shows what it would get, so the catalogue follows an
    // override or a new theme rather than waiting to be rebuilt by hand.
    if local_changed || index::stale(sys)? {
        let idx = index::build(sys, &overrides).context("could not build the theme catalogue")?;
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
