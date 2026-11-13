//! `othala sync`: packages and plugins.

use std::collections::BTreeMap;
use std::process::ExitCode;

use anyhow::{Result, bail};

use crate::cli::SyncTarget;
use crate::context::Ctx;
use crate::error::UsageError;
use crate::module::{self, Module};
use crate::names::ModuleName;
use crate::pkg::{self, Package};
use crate::recipe;
use crate::shell;
use crate::txn::Op;
use crate::txn::ops::guard::GuardFiles;

pub fn run(ctx: &Ctx, target: SyncTarget, modules: Vec<ModuleName>) -> Result<ExitCode> {
    let _span = tracing::info_span!("sync").entered();
    if !modules.is_empty() && target != SyncTarget::Pkg {
        return Err(UsageError("usage: othala sync pkg [<module>…]; only pkg takes modules".into()).into());
    }
    let _lock = ctx.mutating()?;
    if target != SyncTarget::Plugins {
        packages(ctx, modules, &[])?;
    }
    if target != SyncTarget::Pkg {
        plugins(ctx)?;
    }
    Ok(ExitCode::SUCCESS)
}

/// Install what `modules` (with what they require) and `inline` declare.
/// Given neither, every enabled module and the active shell backend's own
/// packages: `othala shell use` installs a backend's, and installing every
/// backend's would defeat having backends. Used by `shell use` too.
pub fn packages(ctx: &Ctx, modules: Vec<ModuleName>, inline: &[Package]) -> Result<()> {
    let sys = &ctx.sys;
    let all = module::all(sys)?;
    let active;
    let (modules, inline) = if modules.is_empty() && inline.is_empty() {
        let mut own = Vec::new();
        if let Some(name) = shell::active(sys)?
            && let Some(p) = shell::try_read(sys, &name)?
        {
            own = p.packages;
        }
        active = own;
        (module::enabled(sys, &all)?, active.as_slice())
    } else {
        (modules, inline)
    };
    let ops = install_ops(ctx, &all, &modules, inline)?;
    let mut txn = ctx.txn("packages");
    txn.extend(ops);
    txn.run()?;
    Ok(())
}

/// What installing `modules` (with what they require) and `inline` takes, in
/// order: every module's repository ops, the package batch, then the other
/// recipes in module and list order. Those run between a pair of
/// [`GuardFiles`] ops, so an installer's append to a shell rc file does not
/// land in the config checkout.
pub(crate) fn install_ops(ctx: &Ctx, all: &[Module], modules: &[ModuleName], inline: &[Package]) -> Result<Vec<Op>> {
    let sys = &ctx.sys;
    let assume_yes = ctx.prompt.assume_yes();
    let plan = pkg::plan(sys, all, modules, inline, pkg::noconfirm(assume_yes))?;
    for line in &plan.info {
        tracing::info!("{line}");
    }
    for w in &plan.warnings {
        tracing::warn!("{w}");
    }
    let (mut ops, mut rest) = (Vec::new(), Vec::new());
    // Modules that link into the same clone each name it; it is cloned once.
    let mut clones = BTreeMap::new();
    for n in module::closure(all, modules)? {
        for op in recipe::plan(sys, module::find(all, &n)?, assume_yes)? {
            if let Op::CloneInto(c) = &op {
                match clones.insert(c.dest.clone(), c.url.clone()) {
                    Some(url) if url != c.url => bail!("{} is cloned from both {url} and {}", sys.show(&c.dest), c.url),
                    Some(_) => continue,
                    None => {}
                }
            }
            if recipe::is_repo(&op) { ops.push(op) } else { rest.push(op) }
        }
    }
    ops.extend(plan.ops.into_iter().map(Op::from));
    if !rest.is_empty() {
        ops.push(GuardFiles::begin().into());
        ops.append(&mut rest);
        ops.push(GuardFiles::end().into());
    }
    Ok(ops)
}

fn plugins(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("plugins").entered();
    let sys = &ctx.sys;
    let (ops, warnings) = pkg::plugins(sys)?;
    for w in &warnings {
        tracing::warn!("{w}");
    }
    let mut txn = ctx.txn("plugins");
    txn.extend(ops);
    txn.run()?;

    // After tpm is there: in a dry run it may not be yet.
    match pkg::tmux_plugins(sys) {
        Ok(None) => {}
        Ok(Some(op)) => {
            let mut txn = ctx.txn("plugins");
            txn.push(op);
            txn.run()?;
        }
        Err(_) if ctx.dry_run => tracing::info!("would install the tmux plugins tmux.conf declares"),
        Err(w) => tracing::warn!("{w}"),
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::net::fake;
    use crate::testing::Sandbox;
    use crate::ui::Prompter;

    const REPO_URL: &str = "https://repo.sync.test/x.repo";

    fn kinds(ops: &[Op]) -> Vec<&'static str> {
        ops.iter()
            .map(|o| match o {
                Op::AddRepo(_) => "repo",
                Op::PackageInstall(_) => "pkg",
                Op::GuardFiles(g) if g.phase == crate::txn::ops::guard::Phase::Begin => "begin",
                Op::GuardFiles(_) => "end",
                Op::NpmInstall(_) => "npm",
                Op::CloneInto(_) => "git",
                Op::ReleaseFetch(_) => "release",
                Op::Symlink(_) => "link",
                _ => "other",
            })
            .collect()
    }

    #[test]
    fn repo_then_pkg_then_the_rest_inside_a_guard() {
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        let s = Sandbox::new();
        s.put(&s.etc().join("os-release"), "ID=fedora\n");
        fake::serve(REPO_URL, b"[syncrepo]\nbaseurl=https://repo.sync.test/rpm\ngpgkey=https://repo.sync.test/key\n");
        s.put(
            &s.repo().join("modules/tools/a/module.json"),
            r#"{"label":"A","description":"d","install":[
                {"kind":"pkg","fedora":["a"]},
                {"kind":"npm","packages":["pyright"]},
                {"kind":"git","url":"https://h/z.git","dest":"~/.local/share/z"},
                {"kind":"release","version":"https://r.sync.test/stable","url":"https://r.sync.test/{version}/{platform}/t",
                 "platforms":{"x86_64":"x","aarch64":"a"},"dest":"~/.local/share/t/{version}",
                 "links":{"~/.local/bin/t":"{dir}"}}]}"#,
        );
        fake::serve("https://r.sync.test/stable", b"1.2.3\n");
        s.put(
            &s.repo().join("modules/tools/b/module.json"),
            &format!(
                r#"{{"label":"B","description":"d","install":[{{"kind":"pkg","fedora":["b"]}},{{"kind":"repo","fedora":"{REPO_URL}"}}]}}"#
            ),
        );
        let mut ctx = s.ctx("othala sync");
        ctx.prompt = Prompter::non_interactive(true);
        let all = module::all(&s.sys).unwrap();
        let names = ["a", "b"].map(|n| n.parse().unwrap());
        let ops = install_ops(&ctx, &all, &names, &[]).unwrap();
        assert_eq!(kinds(&ops), ["repo", "pkg", "begin", "npm", "git", "release", "link", "end"]);
    }

    #[test]
    fn modules_sharing_a_clone_clone_it_once() {
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        let s = Sandbox::new();
        s.put(&s.etc().join("os-release"), "ID=arch\n");
        let git = |url: &str| {
            format!(r#"{{"label":"X","description":"d","install":[{{"kind":"git","url":"{url}","dest":"~/z"}}]}}"#)
        };
        s.put(&s.repo().join("modules/tools/a/module.json"), &git("https://h/z.git"));
        s.put(&s.repo().join("modules/tools/b/module.json"), &git("https://h/z.git"));
        let names = ["a", "b"].map(|n| n.parse().unwrap());
        let all = module::all(&s.sys).unwrap();
        let ops = install_ops(&s.ctx("othala sync"), &all, &names, &[]).unwrap();
        assert_eq!(kinds(&ops), ["begin", "git", "end"]);
        s.put(&s.repo().join("modules/tools/b/module.json"), &git("https://h/other.git"));
        let all = module::all(&s.sys).unwrap();
        let err = install_ops(&s.ctx("othala sync"), &all, &names, &[]).unwrap_err();
        assert!(err.to_string().contains("~/z"), "{err}");
    }

    #[test]
    fn no_guard_without_other_recipes() {
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        let s = Sandbox::new();
        s.put(&s.etc().join("os-release"), "ID=fedora\n");
        s.put(
            &s.repo().join("modules/tools/a/module.json"),
            r#"{"label":"A","description":"d","install":[{"kind":"pkg","fedora":["a"]}]}"#,
        );
        let all = module::all(&s.sys).unwrap();
        let ops = install_ops(&s.ctx("othala sync"), &all, &["a".parse().unwrap()], &[]).unwrap();
        assert_eq!(kinds(&ops), ["pkg"]);
    }
}
