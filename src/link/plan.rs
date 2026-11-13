//! Desired links against what is in `$HOME`, as a list of changes and the
//! ops that make them.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

use anyhow::{Result, bail};

use super::{StowDir, normalize, resolve, stow_target};
use crate::error::hinted;
use crate::names::PackageName;
use crate::sys::{Kind, Loc, Root, Sys};
use crate::txn::Op;
use crate::txn::ops::fs::{Remove, Symlink};

/// One path under `$HOME` and what the plan does to it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Change {
    /// Already linked; `target` is the link as it is, which may be spelled
    /// differently from how this would write it.
    InPlace { link: Loc, target: PathBuf },
    /// Nothing there yet.
    Create { link: Loc, target: PathBuf },
    /// A link into the checkout, pointing somewhere else.
    Relink { link: Loc, target: PathBuf, was: PathBuf },
    /// Something that is not ours: moved to `backup`, then linked.
    Conflict { link: Loc, target: PathBuf, backup: Loc },
    /// A link into the stow directory whose file is gone. `prune` removes
    /// the directories that leaves empty, up to it.
    Stale { link: Loc, was: PathBuf, prune: Option<Loc> },
    /// A directory holding only stale links: they go first, then the link.
    Replace { link: Loc, target: PathBuf, backup: Loc },
    /// A link of the package, removed by `unlink`.
    Unlink { link: Loc, was: PathBuf },
}

impl Change {
    pub fn link(&self) -> &Loc {
        match self {
            Self::InPlace { link, .. }
            | Self::Create { link, .. }
            | Self::Relink { link, .. }
            | Self::Conflict { link, .. }
            | Self::Replace { link, .. }
            | Self::Stale { link, .. }
            | Self::Unlink { link, .. } => link,
        }
    }

    /// A short name for the kind of change, for `diff --json`.
    pub fn kind(&self) -> &'static str {
        match self {
            Self::InPlace { .. } => "in-place",
            Self::Create { .. } => "create",
            Self::Relink { .. } => "relink",
            Self::Conflict { .. } => "conflict",
            Self::Replace { .. } => "replace",
            Self::Stale { .. } => "stale",
            Self::Unlink { .. } => "unlink",
        }
    }

    pub fn op(&self) -> Op {
        let symlink = |link: &Loc, target: &PathBuf, backup: Option<&Loc>, replace_link: bool| {
            Symlink { link: link.clone(), target: target.clone(), backup: backup.cloned(), replace_link }.into()
        };
        match self {
            Self::InPlace { link, target } | Self::Create { link, target } => symlink(link, target, None, false),
            Self::Relink { link, target, .. } => symlink(link, target, None, true),
            // The backup is taken only if the directory is still there.
            Self::Conflict { link, target, backup } | Self::Replace { link, target, backup } => {
                symlink(link, target, Some(backup), false)
            }
            Self::Stale { link, prune, .. } => Remove { loc: link.clone(), prune_up_to: prune.clone() }.into(),
            Self::Unlink { link, .. } => Remove { loc: link.clone(), prune_up_to: None }.into(),
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct Plan {
    pub changes: Vec<Change>,
}

impl Plan {
    /// Everything but what is already in place.
    pub fn pending(&self) -> impl Iterator<Item = &Change> {
        self.changes.iter().filter(|c| !matches!(c, Change::InPlace { .. }))
    }

    /// The ops, removals first, as stow unlinked before it linked. What is in
    /// place is kept as an op that prechecks as done, so the summary counts it.
    pub fn ops(&self) -> Vec<Op> {
        let removal = |c: &&Change| matches!(c, Change::Stale { .. } | Change::Unlink { .. });
        let (first, rest): (Vec<&Change>, Vec<&Change>) = self.changes.iter().partition(removal);
        first.into_iter().chain(rest).map(Change::op).collect()
    }
}

/// Absolute, normalised paths the planners compare links against.
struct Frame<'a> {
    sys: &'a Sys,
    home: PathBuf,
    /// The config and shell checkouts, and the clones of `dir`'s `git`
    /// recipes.
    roots: Vec<PathBuf>,
}

impl<'a> Frame<'a> {
    fn new(sys: &'a Sys, dir: &StowDir) -> Self {
        let mut roots = vec![normalize(&sys.paths.root), normalize(&sys.paths.shell_root)];
        roots.extend(dir.clones.iter().map(|c| normalize(&sys.fs.abs(c))));
        Self { sys, home: normalize(&sys.paths.home), roots }
    }

    /// Whether `to` is inside a checkout.
    fn ours(&self, to: &Path) -> bool {
        self.roots.iter().any(|r| to.starts_with(r))
    }

    fn abs(&self, loc: &Loc) -> PathBuf {
        normalize(&self.sys.fs.abs(loc))
    }

    /// Where the link at `link` points, if it is a symlink.
    fn points_at(&self, link: &Loc) -> Result<Option<(PathBuf, PathBuf)>> {
        Ok(self.sys.fs.read_link(link)?.map(|contents| {
            let to = resolve(&self.abs(link), &contents);
            (contents, to)
        }))
    }

    /// Whether `to` names nothing: the file a link was for has gone.
    fn dangling(&self, to: &Path) -> Result<bool> {
        match self.sys.fs.locate(to) {
            Some(loc) => Ok(self.sys.fs.lstat(&loc)?.is_none()),
            None => Ok(false),
        }
    }

    /// The links into `checkout` below `dir` whose file is gone, each pruning up
    /// to `stop`, and whether nothing else is there. `skip` names paths
    /// other plans own. Below the `top` directory, one holding a file or
    /// another link is not ours: its subdirectories are left unread, so a
    /// large foreign tree costs one listing.
    fn sweep(
        &self,
        dir: &Loc,
        top: bool,
        checkout: &Path,
        stop: &Loc,
        skip: &dyn Fn(&str) -> bool,
    ) -> Result<(Vec<Change>, bool)> {
        let (mut stale, mut subdirs) = (Vec::new(), Vec::new());
        let (mut gone, mut foreign) = (true, false);
        for name in self.sys.fs.list(dir)? {
            let link = dir.join(&name)?;
            if skip(link.rel_str()) {
                gone = false;
                continue;
            }
            match self.sys.fs.lstat(&link)?.map(|m| m.kind) {
                Some(Kind::Dir) => subdirs.push(link),
                Some(Kind::Symlink) => match self.points_at(&link)? {
                    Some((was, to)) if to.starts_with(checkout) && self.dangling(&to)? => {
                        stale.push(Change::Stale { link, was, prune: Some(stop.clone()) });
                    }
                    _ => foreign = true,
                },
                _ => foreign = true,
            }
        }
        if foreign && !top {
            return Ok((stale, false));
        }
        for sub in subdirs {
            let (more, all) = self.sweep(&sub, false, checkout, stop, skip)?;
            stale.extend(more);
            gone &= all;
        }
        Ok((stale, gone && !foreign))
    }

    /// Refuse to link below a symlinked directory: the link would land
    /// somewhere else, and a relative target would be wrong there. Stow
    /// refused too.
    fn check_parents(&self, link: &Loc, seen: &mut BTreeSet<Loc>) -> Result<()> {
        let mut cur = link.parent();
        while let Some(dir) = cur {
            if dir.is_root() || !seen.insert(dir.clone()) {
                break;
            }
            if let Some((contents, to)) = self.points_at(&dir)? {
                let shown = self.sys.show(&dir);
                if self.ours(&to) {
                    return Err(hinted(
                        format!("{shown} is a link into the checkout (a folded stow directory)"),
                        format!("remove the link (rm {shown}) and run othala link again"),
                    ));
                }
                return Err(hinted(
                    format!(
                        "{shown} is a link to {}; othala does not link inside a linked directory",
                        contents.display()
                    ),
                    format!("make {shown} a real directory, then run othala link again"),
                ));
            }
            cur = dir.parent();
        }
        Ok(())
    }
}

/// Link `pkgs` from `dir`, backing up what is in the way under
/// `state/backup/<stamp>/`.
pub fn link(sys: &Sys, dir: &StowDir, pkgs: &[PackageName], stamp: &str) -> Result<Plan> {
    let f = Frame::new(sys, dir);
    let stow_abs = f.abs(&dir.loc);
    let mut owner: BTreeMap<String, &PackageName> = BTreeMap::new();
    let mut seen = BTreeSet::new();
    let mut plan = Plan::default();
    let mut dirs = BTreeSet::new();

    for pkg in pkgs {
        let tree = dir.tree(sys, pkg)?;
        dirs.extend(tree.dirs.iter().map(|d| dir.home_rel(d)));
        for (rel, src) in dir.sources(pkg, &tree)? {
            if let Some(other) = owner.insert(rel.clone(), pkg) {
                bail!("~/{rel} is in two stow packages: {other} and {pkg}");
            }
            // Only a clone's file can be missing: the recipe has not run.
            if sys.fs.lstat(&src)?.is_none() {
                tracing::warn!("{} is not there; run othala sync pkg {pkg}, then othala link", sys.show(&src));
                continue;
            }
            let link = Loc::new(Root::Home, &rel)?;
            f.check_parents(&link, &mut seen)?;
            let source = f.abs(&src);
            let target = stow_target(&f.home, &rel, &source);
            let change = match sys.fs.lstat(&link)? {
                None => Change::Create { link, target },
                Some(m) if m.kind == Kind::Symlink => {
                    let (was, to) = f.points_at(&link)?.unwrap_or_default();
                    if to == source {
                        Change::InPlace { link, target: was }
                    } else if f.ours(&to) {
                        Change::Relink { link, target, was }
                    } else {
                        let backup = Loc::new(Root::State, &format!("backup/{stamp}/{rel}"))?;
                        Change::Conflict { link, target, backup }
                    }
                }
                Some(m) => {
                    let backup = Loc::new(Root::State, &format!("backup/{stamp}/{rel}"))?;
                    let parent = link.parent().unwrap_or_else(|| Loc::root_of(Root::Home));
                    match m.kind {
                        Kind::Dir => match f.sweep(&link, false, &stow_abs, &parent, &|_| false)? {
                            (stale, true) => {
                                plan.changes.extend(stale);
                                Change::Replace { link, target, backup }
                            }
                            _ => Change::Conflict { link, target, backup },
                        },
                        _ => Change::Conflict { link, target, backup },
                    }
                }
            };
            plan.changes.push(change);
        }
    }

    // Links left behind by files that left the package: stow cleaned up
    // dangling links into its directory in every directory it walked. A
    // subdirectory no package has any more is swept too, and the
    // directories it leaves empty go.
    let skip = |rel: &str| owner.contains_key(rel) || dirs.contains(rel);
    for d in &dirs {
        let here = Loc::new(Root::Home, d)?;
        if !sys.fs.lstat(&here)?.is_some_and(|m| m.kind == Kind::Dir) {
            continue;
        }
        let (stale, _) = f.sweep(&here, true, &stow_abs, &here, &skip)?;
        plan.changes.extend(stale);
    }
    Ok(plan)
}

/// Remove the links of `pkgs`. What is not a link of theirs is left alone,
/// and so are the directories: stow kept them too.
pub fn unlink(sys: &Sys, dir: &StowDir, pkgs: &[PackageName]) -> Result<Plan> {
    let f = Frame::new(sys, dir);
    let mut plan = Plan::default();
    for pkg in pkgs {
        let tree = dir.tree(sys, pkg)?;
        let mut files = BTreeSet::new();
        for (rel, src) in dir.sources(pkg, &tree)? {
            let link = Loc::new(Root::Home, &rel)?;
            let source = f.abs(&src);
            match f.points_at(&link)? {
                Some((was, to)) if to == source => plan.changes.push(Change::Unlink { link, was }),
                Some(_) => tracing::debug!("{} is not a link of {pkg}; leaving it", sys.show(&link)),
                None => {}
            }
            files.insert(rel);
        }
        if tree.dirs.is_empty() {
            continue;
        }
        let pkg_abs = f.abs(&dir.package(pkg)?);
        for d in tree.dirs {
            let here = Loc::new(Root::Home, &dir.home_rel(&d))?;
            if !sys.fs.lstat(&here)?.is_some_and(|m| m.kind == Kind::Dir) {
                continue;
            }
            for name in sys.fs.list(&here)? {
                let link = here.join(&name)?;
                if files.contains(link.rel_str()) {
                    continue;
                }
                if let Some((was, to)) = f.points_at(&link)?
                    && to.starts_with(&pkg_abs)
                    && f.dangling(&to)?
                {
                    plan.changes.push(Change::Stale { link, was, prune: None });
                }
            }
        }
    }
    Ok(plan)
}
