//! `othala hardware`: what this machine's CPU and GPU need (config repo SPECS.md §2.4,
//! §9).
//!
//! Three things follow from detection, and each is re-runnable on its own:
//! the vendor's packages, two generated drop-ins under `/etc`, and the
//! session's environment fragment. The drop-ins are generated rather than
//! tracked under `system/`, because what they say depends on the machine —
//! and they are drop-ins rather than edits to `mkinitcpio.conf` and
//! `/etc/default/grub`, so that a hand-written line in either survives.

use std::process::ExitCode;

use anyhow::Result;

use crate::context::Ctx;
use crate::hardware::{self, Hardware};
use crate::pkg;
use crate::sys::{Kind, Loc, Root, Sys};
use crate::txn::ops::exec::{Argv, Exec};
use crate::txn::ops::fs::WriteFile;
use crate::txn::ops::pkg::{PackageInstall, Tool};
use crate::txn::ops::system::{InstallSystemFile, same_content};

/// `/etc/mkinitcpio.conf.d/` arrived in mkinitcpio 38. Without it there is
/// nothing to write: editing `mkinitcpio.conf` itself would fight whatever
/// the machine put there.
const MKINITCPIO_DIR: &str = "mkinitcpio.conf.d";
const MKINITCPIO_DROPIN: &str = "mkinitcpio.conf.d/00-othala-hardware.conf";
const GRUB_DROPIN: &str = "default/grub.hardware";

/// Where the generated content is staged before `sudo install` copies it
/// into `/etc`: `InstallSystemFile` installs a file othala can read, and
/// these have no file in the checkout.
fn staged(rel: &str) -> Result<Loc> {
    Ok(Loc::new(Root::Cache, &format!("hardware/{rel}"))?)
}

pub fn hardware(ctx: &Ctx) -> Result<ExitCode> {
    let _span = tracing::info_span!("hardware").entered();
    let hw = hardware::detect();
    tracing::info!("{hw}");
    packages(ctx, &hw)?;
    dropins(ctx, &hw)?;
    fragment(ctx, &hw)?;
    Ok(ExitCode::SUCCESS)
}

/// The groups in `modules/system/hardware/hardware.json` that match. The op is a no-op
/// when they are all installed, so this is safe to re-run.
fn packages(ctx: &Ctx, hw: &Hardware) -> Result<()> {
    let sets = pkg::read_hardware(&ctx.sys)?;
    let packages = pkg::hardware_packages(&sets, hw);
    if packages.is_empty() {
        tracing::warn!("nothing in modules/system/hardware/hardware.json matches {hw}");
        return Ok(());
    }
    tracing::info!("packages for {hw}: {}", packages.join(" "));
    let mut txn = ctx.txn("hardware");
    txn.push(PackageInstall { tool: Tool::Pacman, packages, noconfirm: pkg::noconfirm(ctx.prompt.assume_yes()) });
    txn.run()?;
    Ok(())
}

/// The two drop-ins, and the regeneration a changed one needs: an
/// initramfs and a `grub.cfg` are both generated, so a drop-in that is not
/// read by anything changes nothing at the next boot.
fn dropins(ctx: &Ctx, hw: &Hardware) -> Result<()> {
    let sys = &ctx.sys;
    let stamp = super::link::stamp();
    let mut txn = ctx.txn("hardware");
    let mut regen: Vec<Exec> = Vec::new();

    if has_dir(sys, MKINITCPIO_DIR) {
        if let Some(op) = install(ctx, MKINITCPIO_DROPIN, &hardware::mkinitcpio_dropin(hw), &stamp)? {
            txn.push(op);
            regen.push(Exec::interactive("initramfs", Argv::new("mkinitcpio", ["-P"]).privileged()));
        }
    } else {
        tracing::warn!(
            "/etc/{MKINITCPIO_DIR} does not exist (mkinitcpio is older than 38); no early-KMS module is set"
        );
    }

    if let Some(op) = install(ctx, GRUB_DROPIN, &hardware::grub_dropin(hw), &stamp)? {
        txn.push(op);
        regen.push(Exec::interactive(
            "boot menu",
            Argv::new("grub-mkconfig", ["-o", "/boot/grub/grub.cfg"]).privileged(),
        ));
    }

    if txn.is_empty() {
        tracing::info!("the /etc drop-ins are current");
        return Ok(());
    }
    txn.extend(regen.into_iter().map(Into::into));
    txn.run()?;
    Ok(())
}

fn has_dir(sys: &Sys, rel: &str) -> bool {
    Loc::new(Root::Etc, rel).is_ok_and(|l| sys.fs.lstat(&l).is_ok_and(|m| m.is_some_and(|m| m.kind == Kind::Dir)))
}

/// Stage `content` and return the op that installs it, or `None` when
/// `/etc` already holds exactly this. The staging write happens under a
/// `--dry-run` too: `InstallSystemFile` prechecks that its source is a
/// regular file, and the cache is othala's own scratch, not the machine.
fn install(ctx: &Ctx, rel: &str, content: &str, stamp: &str) -> Result<Option<InstallSystemFile>> {
    let sys = &ctx.sys;
    let src = staged(rel)?;
    if let Some(parent) = src.parent() {
        sys.fs.create_dir_all(&parent, 0o700)?;
    }
    sys.fs.write_atomic(&src, content.as_bytes(), 0o644)?;
    let dest = Loc::new(Root::Etc, rel)?;
    if same_content(sys, &src, &dest)? {
        return Ok(None);
    }
    if sys.fs.lstat(&dest)?.is_some() {
        let verb = if ctx.dry_run { "would back it up" } else { "backing it up" };
        tracing::warn!("/etc/{rel} differs from what detection says, {verb}");
    }
    let backup = Loc::new(Root::State, &format!("backup/{stamp}/etc/{rel}"))?;
    Ok(Some(InstallSystemFile { src, dest, backup }))
}

/// `generated/hypr-hardware.lua`, which `hyprland.lua` requires between
/// `conf.d` and `local.lua`, and the `environment.d` file Plasma's session
/// reads. Both are written until the Hyprland one is removed.
fn fragment(ctx: &Ctx, hw: &Hardware) -> Result<()> {
    let mut txn = ctx.txn("hardware");
    txn.push(WriteFile::new(fragment_loc()?, hardware::hypr_fragment(hw), 0o644));
    txn.push(WriteFile::new(environment_loc()?, hardware::environment_fragment(hw), 0o644));
    txn.run()?;
    Ok(())
}

pub fn fragment_loc() -> Result<Loc> {
    Ok(Loc::new(Root::State, "generated/hypr-hardware.lua")?)
}

fn environment_loc() -> Result<Loc> {
    Ok(Loc::new(Root::Home, ".config/environment.d/90-othala-hardware.conf")?)
}

/// What `othala doctor` reports: the drop-in paths and whether `/etc` holds
/// what detection would write now.
pub fn dropin_states(sys: &Sys, hw: &Hardware) -> Vec<(String, bool)> {
    let mut out = Vec::new();
    for (rel, content) in
        [(MKINITCPIO_DROPIN, hardware::mkinitcpio_dropin(hw)), (GRUB_DROPIN, hardware::grub_dropin(hw))]
    {
        let current = Loc::new(Root::Etc, rel)
            .ok()
            .and_then(|l| sys.fs.read(&l).ok().flatten())
            .is_some_and(|b| b == content.as_bytes());
        out.push((rel.to_owned(), current));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::hardware::Vendor;
    use crate::testing::Sandbox;

    fn amd() -> Hardware {
        Hardware { cpu: Some(Vendor::Amd), gpus: vec![Vendor::Amd] }
    }

    #[test]
    fn a_drop_in_is_staged_once_and_then_current() {
        let s = Sandbox::new();
        let ctx = s.ctx("othala hardware");
        let content = hardware::mkinitcpio_dropin(&amd());

        let op = install(&ctx, MKINITCPIO_DROPIN, &content, "20260925-120000").unwrap().expect("not installed yet");
        assert_eq!(op.dest.rel_str(), MKINITCPIO_DROPIN);
        assert_eq!(s.read(&s.sys.fs.abs(&op.src)).as_deref(), Some(content.as_str()));

        s.put(&s.etc().join(MKINITCPIO_DROPIN), &content);
        assert!(install(&ctx, MKINITCPIO_DROPIN, &content, "20260925-120000").unwrap().is_none());
    }

    #[test]
    fn the_drop_in_directory_has_to_exist() {
        let s = Sandbox::new();
        assert!(!has_dir(&s.sys, MKINITCPIO_DIR));
        s.put(&s.etc().join(MKINITCPIO_DROPIN), "x\n");
        assert!(has_dir(&s.sys, MKINITCPIO_DIR));
    }

    #[test]
    fn the_fragment_is_written_where_hyprland_requires_it() {
        let s = Sandbox::new();
        fragment(&s.ctx("othala hardware"), &amd()).unwrap();
        let text = s.read(&s.home().join(".local/state/othala/generated/hypr-hardware.lua")).unwrap();
        assert!(text.starts_with("-- Generated by othala"), "{text}");
    }

    #[test]
    fn the_environment_fragment_is_written_for_the_user_manager() {
        let s = Sandbox::new();
        fragment(&s.ctx("othala hardware"), &amd()).unwrap();
        let text = s.read(&s.home().join(".config/environment.d/90-othala-hardware.conf")).unwrap();
        assert!(text.starts_with("# Generated by othala"), "{text}");
    }

    #[test]
    fn the_environment_fragment_per_hardware_case() {
        let env =
            |gpus: &[Vendor]| hardware::environment_fragment(&Hardware { cpu: Some(Vendor::Amd), gpus: gpus.to_vec() });
        insta::assert_snapshot!("environment_mesa", env(&[Vendor::Amd]));
        insta::assert_snapshot!("environment_nvidia", env(&[Vendor::Nvidia]));
        insta::assert_snapshot!("environment_hybrid", env(&[Vendor::Amd, Vendor::Nvidia]));
        insta::assert_snapshot!("environment_two_mesa", env(&[Vendor::Amd, Vendor::Intel]));
        insta::assert_snapshot!("environment_no_gpu", env(&[]));
    }

    #[test]
    fn doctor_sees_a_current_drop_in() {
        let s = Sandbox::new();
        let hw = amd();
        assert!(dropin_states(&s.sys, &hw).iter().all(|(_, current)| !current));
        s.put(&s.etc().join(MKINITCPIO_DROPIN), &hardware::mkinitcpio_dropin(&hw));
        s.put(&s.etc().join(GRUB_DROPIN), &hardware::grub_dropin(&hw));
        assert!(dropin_states(&s.sys, &hw).iter().all(|(_, current)| *current));
    }
}
