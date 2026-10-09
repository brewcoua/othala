//! `othala shell …`: shell backends.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;

use crate::cli::ShellCmd;
use crate::context::Ctx;
use crate::desktop::{self, Fragments};
use crate::error::{hinted, user};
use crate::link;
use crate::names::BackendName;
use crate::pkg::Package;
use crate::shell::{self, Hook, Profile, Vars};
use crate::theme::local_toml::LocalToml;
use crate::txn::op::Op;
use crate::txn::ops::reload::{Hook as Reload, Reload as ReloadOp};

pub fn run(ctx: &Ctx, cmd: Option<ShellCmd>) -> Result<ExitCode> {
    let _span = tracing::info_span!("shell").entered();
    match cmd.unwrap_or(ShellCmd::List) {
        ShellCmd::List => list(ctx),
        ShellCmd::Use { name } => use_backend(ctx, &name),
        ShellCmd::Show { name } => show(ctx, name),
        ShellCmd::Restart => hooks(ctx, &[Hook::Stop, Hook::Start], "restarted"),
        ShellCmd::Stop => hooks(ctx, &[Hook::Stop], "stopped"),
    }
}

fn list(ctx: &Ctx) -> Result<ExitCode> {
    let active = shell::active(&ctx.sys)?;
    let mut out = std::io::stdout().lock();
    for name in shell::names(&ctx.sys)? {
        let p = shell::read(&ctx.sys, &name)?;
        let marker = if active.as_ref() == Some(&name) { "* " } else { "  " };
        writeln!(out, "{marker}{:<10} {}", name.as_str(), p.description.as_deref().unwrap_or("-"))?;
    }
    Ok(ExitCode::SUCCESS)
}

fn active_or_hint(ctx: &Ctx) -> Result<BackendName> {
    shell::active(&ctx.sys)?.ok_or_else(|| hinted("no shell backend is active", "run othala shell use <name>"))
}

fn show(ctx: &Ctx, name: Option<BackendName>) -> Result<ExitCode> {
    let name = match name {
        Some(n) => n,
        None => active_or_hint(ctx)?,
    };
    let p = shell::read(&ctx.sys, &name)?;
    write!(std::io::stdout().lock(), "{}", shell::show(&p))?;
    Ok(ExitCode::SUCCESS)
}

fn hooks(ctx: &Ctx, which: &[Hook], done: &str) -> Result<ExitCode> {
    let name = active_or_hint(ctx)?;
    let p = shell::read(&ctx.sys, &name)?;
    let vars = Vars::from_sys(&ctx.sys)?;
    let _lock = ctx.mutating()?;
    let mut txn = ctx.txn("shell");
    for h in which {
        txn.extend(shell::hook_ops(&name, &p, *h, &vars));
    }
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("{done} {name}");
    }
    Ok(ExitCode::SUCCESS)
}

/// The backend's packages are its own: sync leaves the other backends' sets
/// alone (docs/contract.md), so installing this one's is part of switching to
/// it. It runs before the links and the start hook, because the hook calls
/// a binary that has to exist by then.
fn install_packages(ctx: &Ctx, name: &BackendName, p: &Profile) -> Result<()> {
    if p.packages.is_empty() {
        return Ok(());
    }
    if !ctx.sys.run.has("pacman") {
        let all: Vec<&str> = p.packages.iter().map(Package::name).collect();
        tracing::warn!("no pacman on this machine; {name}'s packages ({}) are not installed", all.join(" "));
        return Ok(());
    }
    super::sync::packages(ctx, Vec::new(), &p.packages)
}

fn use_backend(ctx: &Ctx, name: &BackendName) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let profile = shell::read(sys, name)?;
    let vars = Vars::from_sys(sys)?;
    let _lock = ctx.mutating()?;
    install_packages(ctx, name, &profile)?;

    let previous = shell::active(sys)?;
    let switching = previous.as_ref() != Some(name);
    let mut files: Vec<Op> = Vec::new();
    // Stopping, reloading and starting are side effects no revert can take
    // back, so they run once the files are in place.
    let mut after: Vec<Op> = Vec::new();

    if let Some(prev) = previous.as_ref().filter(|_| switching) {
        // A backend deleted from the repository leaves its links behind. Say
        // so rather than failing: the switch asked for is still right.
        if let Some(old) = shell::try_read(sys, prev)? {
            after.extend(shell::hook_ops(prev, &old, Hook::Stop, &vars));
            for (dir, pkgs) in shell::links(sys, prev, &old)? {
                if !pkgs.is_empty() {
                    files.extend(link::plan::unlink(sys, &dir, &pkgs)?.ops());
                }
            }
        } else {
            tracing::warn!(
                "the previous backend {prev} is gone from the repository; its links, if any, are left in place"
            );
        }
    }

    let links = shell::links(sys, name, &profile)?;
    if links[0].1.is_empty() {
        return Err(user(format!("{name} declares no stow packages")));
    }
    let stamp = super::link::stamp();
    for (dir, pkgs) in &links {
        dir.require(sys, pkgs)?;
        files.extend(link::plan::link(sys, dir, pkgs, &stamp)?.ops());
    }
    files.push(shell::fragment(name, &profile, &vars)?.into());
    files.push(shell::record(name)?.into());
    // hypridle locks with the backend's lock program, so its config follows
    // the backend; the input fragment is written along so that it exists.
    let fragments = Fragments::render(&LocalToml::read(sys)?, &desktop::lock_cmd(Some(&profile), &vars))?;
    files.extend(fragments.files());

    // Hyprland only reads the fragment on a config reload, and only reloads
    // a bind by registering it again, so new keybinds need a reload.
    after.push(ReloadOp::new(Reload::HyprctlReload).into());
    after.extend(shell::hook_ops(name, &profile, if switching { Hook::Start } else { Hook::Reload }, &vars));
    after.extend(fragments.reloads(sys, false)?);

    let mut txn = ctx.txn("shell");
    txn.extend(files);
    txn.extend(after);
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("shell backend {name} installed");
    }
    Ok(ExitCode::SUCCESS)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Sandbox;

    #[test]
    fn use_writes_the_idle_config_with_the_backends_lock_program() {
        let mut s = Sandbox::new();
        s.put(
            &s.shell().join("shells/astral/profile.json"),
            r#"{"name": "astral", "stow": ["astral"], "programs": {"lock": "qs ipc -c astral call lock lock"}}"#,
        );
        s.put(&s.shell().join("shells/astral/stow/astral/.config/astral/x"), "x");
        s.sys.paths.session.hyprland = true;
        use_backend(&s.ctx("othala shell use astral"), &BackendName::try_from("astral").unwrap()).unwrap();

        let generated = s.home().join(".local/state/othala/generated");
        let idle = s.read(&generated.join("hypridle.conf")).unwrap();
        assert!(idle.contains("lock_cmd = qs ipc -c astral call lock lock\n"), "{idle}");
        assert!(s.read(&generated.join("hypr-input.lua")).is_some());
        assert!(s.commands().iter().any(|c| c.starts_with("setsid -f hypridle -c ")), "{:?}", s.commands());
    }
}
