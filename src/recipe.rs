//! A module's `install` recipes beyond `pkg`.
//!
//! Every recipe that applies on this machine runs, in list order. [`plan`]
//! turns the non-`pkg` ones into ops; `pkg` is left out because the package
//! backend installs the packages of all modules in one command.
//!
//! A `repo` recipe adds a package source, so it has to run before the `pkg`
//! batch: the caller splits the plan with [`is_repo`], runs the repository
//! ops first, then the package install, then the rest.

use std::time::Duration;

use anyhow::{Context, Result, bail};

use crate::error::hinted;
use crate::module::{Module, Recipe};
use crate::platform;
use crate::release::{self, home_loc};
use crate::sys::{Loc, Sys, net};
use crate::txn::Op;
use crate::txn::ops::recipe::{AddRepo, CloneInto, NpmInstall, installed_repo, parse_repo};
use crate::ui::prompt::Prompter;

const TIMEOUT: Duration = Duration::from_secs(60);
const REPO_FILE_CAP: u64 = 64 * 1024;

/// An npm package name, optionally scoped; it ends up in a path and on npm's
/// command line, so no version, no leading `-`.
fn check_npm(name: &str) -> Result<()> {
    let segment = |s: &str| {
        !s.is_empty()
            && !s.starts_with(['-', '.'])
            && s.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b"-._".contains(&b))
    };
    let ok = match name.strip_prefix('@') {
        Some(rest) => rest.split_once('/').is_some_and(|(scope, n)| segment(scope) && segment(n)),
        None => segment(name),
    };
    if !ok {
        bail!("{name:?} is not an npm package name (no version, lowercase)");
    }
    Ok(())
}

/// The `prefix` of an `npm` recipe as a location; `None` is `~/.local`.
pub fn npm_prefix(prefix: Option<&str>) -> Result<Option<Loc>> {
    prefix.map(|p| home_loc("prefix", p)).transpose()
}

fn check_https(what: &str, url: &str) -> Result<()> {
    let host = url.strip_prefix("https://").and_then(|r| r.split('/').next()).unwrap_or("");
    if host.is_empty() || url.contains(char::is_whitespace) || url.contains('\'') {
        bail!("{what} must be an https URL, not {url}");
    }
    Ok(())
}

/// What a manifest must satisfy to be loaded, for `npm`, `git` and `repo`.
pub fn validate(recipe: &Recipe) -> Result<()> {
    match recipe {
        Recipe::Npm { packages, prefix, .. } => {
            if packages.is_empty() {
                bail!("npm recipe lists no packages");
            }
            npm_prefix(prefix.as_deref())?;
            packages.iter().try_for_each(|p| check_npm(p))
        }
        Recipe::Git { url, dest, links, .. } => {
            check_https("git url", url)?;
            let dest = home_loc("dest", dest)?;
            for (link, file) in links {
                home_loc("link", link)?;
                dest.join(file).with_context(|| format!("link {link} -> {file}"))?;
            }
            Ok(())
        }
        Recipe::Repo { fedora } => check_https("repo fedora", fedora),
        _ => Ok(()),
    }
}

/// Whether `op` adds a package source: run it before the `pkg` batch.
pub fn is_repo(op: &Op) -> bool {
    matches!(op, Op::AddRepo(_))
}

/// The ops of the non-`pkg` recipes of `module` that apply here, in list
/// order. `assume_yes` is `--yes`: it answers the question a `repo` recipe
/// asks and permits an unverified `release`.
///
/// Fetches the `.repo` file of a `repo` recipe, and does what
/// [`release::plan`] does for a `release`; nothing else is downloaded.
pub fn plan(sys: &Sys, module: &Module, assume_yes: bool) -> Result<Vec<Op>> {
    let Some(distro) = platform::distro(sys) else { return Ok(Vec::new()) };
    let mut ops = Vec::new();
    for recipe in module.manifest.install.iter().filter(|r| r.applies(distro)) {
        let name = module.name.as_str();
        match recipe {
            Recipe::Pkg { .. } => {}
            Recipe::Npm { packages, prefix, manager, .. } => {
                let prefix = npm_prefix(prefix.as_deref())?;
                ops.push(NpmInstall { packages: packages.clone(), prefix, manager: *manager }.into());
            }
            Recipe::Git { url, dest, .. } => {
                ops.push(CloneInto { url: url.clone(), dest: home_loc("dest", dest)? }.into());
            }
            Recipe::Repo { fedora } => ops.extend(plan_repo(sys, name, fedora, assume_yes)?),
            Recipe::Release { .. } => {
                ops.extend(release::plan(sys, module, recipe, &Prompter::new(false, assume_yes))?);
            }
        }
    }
    Ok(ops)
}

/// Show what the repository file would configure and ask; no op when the
/// repository is already configured (the same section id or `baseurl`).
fn plan_repo(sys: &Sys, module: &str, url: &str, assume_yes: bool) -> Result<Option<Op>> {
    let body = net::get(url, REPO_FILE_CAP, TIMEOUT).with_context(|| format!("fetching the repository file {url}"))?;
    let sections = parse_repo(&String::from_utf8_lossy(&body));
    if sections.is_empty() {
        bail!("{url} has no repository section");
    }
    if let Some(found) = installed_repo(sys, &sections)? {
        tracing::info!("{module}: repository from {url} is already configured ({found})");
        return Ok(None);
    }
    tracing::info!("{module}: repository file {url}");
    for s in &sections {
        tracing::info!("  [{}] baseurl {}, gpgkey {}", s.id, s.baseurls.join(" "), s.gpgkeys.join(" "));
    }
    let ids: Vec<_> = sections.iter().map(|s| s.id.as_str()).collect();
    let question = format!("{module}: add the dnf repository {} from {url}?", ids.join(", "));
    if !Prompter::new(false, assume_yes).confirm(&question, false)? {
        return Err(hinted(format!("{module}: the repository {url} was not approved"), "pass --yes to add it"));
    }
    Ok(Some(AddRepo { url: url.to_owned(), sections }.into()))
}

#[cfg(test)]
mod tests;
