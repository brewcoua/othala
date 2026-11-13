//! The native linker: what `stow --no-folding` did, as planned ops.
//!
//! A stow directory (a shell's `shells/<name>/stow/`) holds packages, and a
//! module's `home/` is a package of its own; a package mirrors `$HOME`. Every file and symlink in it gets a symlink at the
//! same place under `$HOME`, and every directory a real directory (no
//! folding: a directory is never replaced by one link). The links are
//! relative, computed from the link's own directory, exactly as stow wrote
//! them, so a tree stow linked is already in the state this plans.
//!
//! Stow's default ignore list applies, and nothing else: `.git`, the other
//! version-control names, editor backups (`*~`, `#*#`, `.#*`) anywhere, and
//! `README*`, `LICENSE*` and `COPYING` at a package's top level only.
//!
//! A module's `git` recipes add the files their `links` name: a link under
//! `$HOME` to a file in the clone, planned like a file of `home/`. The clone
//! then counts as a checkout, so such a link is ours.
//!
//! This module only themes; [`plan`] turns what it sees into ops.

pub mod plan;

#[cfg(test)]
mod tests;

use std::collections::BTreeMap;
use std::path::{Component, Path, PathBuf};

use anyhow::{Result, bail};

use crate::error::hinted;
use crate::module::{self, Recipe};
use crate::names::{ModuleName, PackageName};
use crate::platform;
use crate::release::home_loc;
use crate::sys::{Kind, Loc, Root, Sys};

pub use plan::{Change, Plan};

/// A directory of stow packages in the checkout.
#[derive(Clone, Debug)]
pub struct StowDir {
    pub loc: Loc,
    /// Where under `$HOME` a package's files go: empty for a real stow
    /// directory, whose packages mirror `$HOME` themselves.
    pub home: String,
    /// Where each package is, when they are not directories of `loc`: the
    /// modules' `home/`.
    homes: Option<BTreeMap<PackageName, Loc>>,
    /// Per module, the `links` of its `git` recipes: a path under `$HOME`
    /// and the file in the clone.
    cloned: BTreeMap<PackageName, Vec<(String, Loc)>>,
    /// The `dest` of each of those recipes.
    pub clones: Vec<Loc>,
}

/// What a package holds, relative to the package (and so to `$HOME`).
#[derive(Clone, Debug, Default)]
pub struct Tree {
    /// Files and symlinks: each becomes a link.
    pub files: Vec<String>,
    /// Directories, the package's top (`""`) included.
    pub dirs: Vec<String>,
}

impl StowDir {
    /// The `home/` of each of `names` that has one, as packages named after
    /// their module; the rest have nothing to link. An unknown name is an
    /// error.
    pub fn modules(sys: &Sys, names: &[ModuleName]) -> Result<Self> {
        let all = module::all(sys)?;
        let distro = platform::distro(sys);
        let mut dir = Self::at(Loc::new(Root::Repo, "modules")?);
        let mut homes = BTreeMap::new();
        for name in names {
            let m = module::find(&all, name)?;
            let pkg = PackageName::try_from(name.as_str())?;
            let home = m.home()?;
            if sys.fs.lstat(&home)?.is_some_and(|m| m.kind == Kind::Dir) {
                homes.insert(pkg.clone(), home);
            }
            for recipe in &m.manifest.install {
                let Recipe::Git { dest, links, distros, .. } = recipe else { continue };
                // On a distribution othala does not know, only a recipe for every one.
                if links.is_empty() || !distro.map_or(distros.is_empty(), |d| recipe.applies(d)) {
                    continue;
                }
                let dest = home_loc("dest", dest)?;
                for (link, file) in links {
                    let rel = home_loc("link", link)?.rel_str().to_owned();
                    dir.cloned.entry(pkg.clone()).or_default().push((rel, dest.join(file)?));
                }
                dir.clones.push(dest);
            }
        }
        dir.homes = Some(homes);
        Ok(dir)
    }

    pub fn at(loc: Loc) -> Self {
        Self { loc, home: String::new(), homes: None, cloned: BTreeMap::new(), clones: Vec::new() }
    }

    /// A directory whose packages are linked below `home` instead of at the
    /// top of `$HOME`: a shell's `lib/`, as the package `lib`.
    pub fn below(loc: Loc, home: &str) -> Self {
        Self { loc, home: home.to_owned(), homes: None, cloned: BTreeMap::new(), clones: Vec::new() }
    }

    /// The path under `$HOME` for `rel`, a path inside a package.
    fn home_rel(&self, rel: &str) -> String {
        match (self.home.as_str(), rel) {
            ("", _) => rel.to_owned(),
            (h, "") => h.to_owned(),
            (h, _) => format!("{h}/{rel}"),
        }
    }

    fn package(&self, pkg: &PackageName) -> Result<Loc> {
        match &self.homes {
            Some(homes) => homes.get(pkg).cloned().ok_or_else(|| anyhow::anyhow!("{pkg} has no home/")),
            None => Ok(self.loc.join(pkg.as_str())?),
        }
    }

    /// Every package, sorted.
    pub fn packages(&self, sys: &Sys) -> Result<Vec<PackageName>> {
        if let Some(homes) = &self.homes {
            let all: std::collections::BTreeSet<_> = homes.keys().chain(self.cloned.keys()).cloned().collect();
            return Ok(all.into_iter().collect());
        }
        if !sys.fs.lstat(&self.loc)?.is_some_and(|m| m.kind == Kind::Dir) {
            bail!("no stow directory at {}", sys.show(&self.loc));
        }
        let mut out = Vec::new();
        for name in sys.fs.list(&self.loc)? {
            if sys.fs.lstat(&self.loc.join(&name)?)?.is_some_and(|m| m.kind == Kind::Dir) {
                out.push(PackageName::try_from(name)?);
            }
        }
        Ok(out)
    }

    pub fn has(&self, sys: &Sys, pkg: &PackageName) -> Result<bool> {
        if let Some(homes) = &self.homes {
            return Ok(homes.contains_key(pkg) || self.cloned.contains_key(pkg));
        }
        Ok(sys.fs.lstat(&self.package(pkg)?)?.is_some_and(|m| m.kind == Kind::Dir))
    }

    /// Fail on the first package that is not here.
    pub fn require(&self, sys: &Sys, pkgs: &[PackageName]) -> Result<()> {
        for pkg in pkgs {
            if !self.has(sys, pkg)? {
                let known = self.packages(sys)?.iter().map(PackageName::as_str).collect::<Vec<_>>().join(", ");
                return Err(hinted(
                    format!("unknown stow package: {pkg} (in {})", sys.show(&self.loc)),
                    format!("the packages are: {known}"),
                ));
            }
        }
        Ok(())
    }

    /// What `pkg` holds, less what stow ignores. Empty for a module whose
    /// links all come from a clone.
    pub fn tree(&self, sys: &Sys, pkg: &PackageName) -> Result<Tree> {
        if self.homes.as_ref().is_some_and(|h| !h.contains_key(pkg)) {
            return Ok(Tree::default());
        }
        let top = self.package(pkg)?;
        if sys.fs.lstat(&top.join(".stow-local-ignore")?)?.is_some() {
            bail!("{}: .stow-local-ignore is not supported; stow's default ignore list applies", sys.show(&top));
        }
        let mut tree = Tree { files: Vec::new(), dirs: vec![String::new()] };
        for (loc, meta) in sys.fs.walk(&top)? {
            let rel = loc.rel_str().strip_prefix(top.rel_str()).unwrap_or_default().trim_start_matches('/');
            if ignored(rel) {
                continue;
            }
            match meta.kind {
                Kind::Dir => tree.dirs.push(rel.to_owned()),
                Kind::File | Kind::Symlink => tree.files.push(rel.to_owned()),
                Kind::Other => {
                    bail!("{} is a special file; a package holds files, links and directories", sys.show(&loc))
                }
            }
        }
        Ok(tree)
    }

    /// Each link of `pkg` as a path under `$HOME` and the file it is for:
    /// the files of `tree`, then the clones' `links`.
    pub fn sources(&self, pkg: &PackageName, tree: &Tree) -> Result<Vec<(String, Loc)>> {
        let mut out = Vec::new();
        if !tree.files.is_empty() {
            let top = self.package(pkg)?;
            for src in &tree.files {
                out.push((self.home_rel(src), top.join(src)?));
            }
        }
        out.extend(self.cloned.get(pkg).into_iter().flatten().cloned());
        Ok(out)
    }
}

/// Whether stow's default ignore list covers `rel`, a path inside a package.
/// An ignored directory hides everything under it.
pub fn ignored(rel: &str) -> bool {
    let top = rel.split('/').next().unwrap_or_default();
    if top.starts_with("README") || top.starts_with("LICENSE") || top == "COPYING" {
        return true;
    }
    rel.split('/').any(|seg| {
        matches!(seg, "RCS" | "CVS" | ".cvsignore" | ".svn" | "_darcs" | ".hg" | ".git" | ".gitignore" | ".gitmodules")
            || (seg.len() > 2 && seg.ends_with(",v"))
            || (seg.len() > 2 && seg.starts_with(".#"))
            || (seg.len() > 1 && seg.ends_with('~'))
            || (seg.len() > 1 && seg.starts_with('#') && seg.ends_with('#'))
    })
}

/// `p` without `.` and with each `..` taking off the component before it,
/// without asking the filesystem.
pub fn normalize(p: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for c in p.components() {
        match c {
            Component::CurDir => {}
            Component::ParentDir => {
                if !out.pop() {
                    out.push("..");
                }
            }
            other => out.push(other),
        }
    }
    out
}

/// The link stow writes at `rel` (relative to the target directory
/// `home`) for the file at `source`: up to `home`, then down from `home` to
/// `source`. Not the shortest path — `~/.local/bin/x` gets `../../.local/…`,
/// not `../share/…` — but the one stow wrote, so its links are in place.
pub fn stow_target(home: &Path, rel: &str, source: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for _ in 1..rel.split('/').count() {
        out.push("..");
    }
    out.push(relative(home, source));
    out
}

/// The shortest relative path from the directory `from` to `to`, both
/// absolute and normalised.
pub fn relative(from: &Path, to: &Path) -> PathBuf {
    let f: Vec<_> = from.components().collect();
    let t: Vec<_> = to.components().collect();
    let common = f.iter().zip(&t).take_while(|(a, b)| a == b).count();
    let mut out = PathBuf::new();
    for _ in common..f.len() {
        out.push("..");
    }
    for c in &t[common..] {
        out.push(c);
    }
    out
}

/// Whether `loc` is a symlink that resolves into a checkout: one of ours.
pub fn is_repo_link(sys: &Sys, loc: &Loc) -> Result<bool> {
    let Some(contents) = sys.fs.read_link(loc)? else { return Ok(false) };
    let to = resolve(&normalize(&sys.fs.abs(loc)), &contents);
    Ok([&sys.paths.root, &sys.paths.shell_root].into_iter().any(|r| to.starts_with(normalize(r))))
}

/// Where a link at `link` (absolute) with `contents` points, lexically.
pub fn resolve(link: &Path, contents: &Path) -> PathBuf {
    normalize(&link.parent().unwrap_or(link).join(contents))
}
