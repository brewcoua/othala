//! One function per section, in the order doctor prints them. Each says
//! what it finds and what command fixes it. They share one signature, so
//! the ones that cannot fail still return a `Result`.
#![allow(clippy::unnecessary_wraps)]

use std::path::Path;

use anyhow::Result;

use super::Section;
use crate::compat;
use crate::link::plan::Change;
use crate::link::{self, StowDir};
use crate::merge;
use crate::repo::Checkout;
use crate::sys::fs::{Ambient, ambient_list, ambient_stat};
use crate::sys::{Cmd, Fs, Kind, Loc, Root, Sys};
use crate::theme::apply::{self, Request, Wallpaper};
use crate::theme::local_toml::{self, LocalToml};
use crate::txn::Journal;
use crate::{assets, module, platform, repo, shell, system, theme};

/// A backup stamp for plans doctor makes and never runs.
const STAMP: &str = "doctor";

pub fn deps(sys: &Sys, s: &mut Section) -> Result<()> {
    if sys.run.has("git") {
        s.ok("git present");
    } else {
        s.problem("required command missing: git");
    }
    Ok(())
}

pub fn repo(sys: &Sys, s: &mut Section) -> Result<()> {
    for c in Checkout::all(&sys.paths) {
        let (label, root) = (c.label(), sys.paths.tilde(c.path(&sys.paths)));
        if repo::is_checkout(sys, c) {
            s.ok(format!("{label} checkout at {root}"));
        } else {
            s.problem(format!("{root} is not a git checkout of othala's {label} repository; run othala bootstrap"));
        }
        match compat::read(sys, c) {
            Ok(Some(m)) => match compat::check_manifest(c, &m) {
                None => {
                    s.ok(format!(
                        "othala {} fits the {label} checkout (needs {}, schema {})",
                        compat::VERSION,
                        m.cli,
                        m.schema
                    ));
                }
                Some(mm) => {
                    s.problem(format!("{}; {}", mm.message(), mm.hint()));
                }
            },
            Ok(None) => {
                s.warn(format!(
                    "the {label} checkout has no othala.toml, so compatibility is not checked; run othala repo pull"
                ));
            }
            Err(e) => {
                s.problem(format!("{e:#}"));
            }
        }
    }
    match crate::sys::proc::current_exe() {
        Ok(exe) => binary(sys, &exe, s),
        Err(e) => {
            s.warn(format!("cannot tell where this othala is: {e:#}"));
        }
    }
    leftover_links(sys, s)
}

/// Where the running binary is, and whether `self update` may replace it.
pub fn binary(sys: &Sys, exe: &Path, s: &mut Section) {
    let shown = sys.paths.tilde(exe);
    if exe.parent() == Some(sys.paths.bin_dir.as_path()) {
        s.ok(format!("othala {} at {shown}", compat::VERSION));
    } else {
        s.warn(format!(
            "othala runs from {shown}, not {}; othala self update only replaces a binary there",
            sys.paths.tilde(&sys.paths.bin_dir)
        ));
    }
    if sys.run.has("pacman") {
        let owner = Cmd::new("pacman").args(["-Qo", "--quiet"]).arg(exe);
        if let Ok(out) = sys.run.run(&owner)
            && out.ok()
        {
            s.warn(format!(
                "{shown} belongs to the {} package; update it with pacman, not othala self update",
                out.stdout_str().trim()
            ));
        }
    }
}

/// The bash othala was `~/.local/bin/othala`, a link into the checkout's
/// `bin/`. Once `bin/` is gone the link dangles, and whatever shadows it on
/// PATH decides which othala runs.
fn leftover_links(sys: &Sys, s: &mut Section) -> Result<()> {
    for name in ["othala", "oth"] {
        let Some(loc) = sys.fs.locate(&sys.paths.bin_dir.join(name)) else { continue };
        if link::is_repo_link(sys, &loc)? {
            s.problem(format!(
                "{} is a link into the checkout, left from the shell othala; run install.sh again to replace it",
                sys.show(&loc)
            ));
        }
    }
    Ok(())
}

pub fn platform(sys: &Sys, s: &mut Section) -> Result<()> {
    if platform::is_arch(sys) {
        s.ok("running on Arch Linux");
    } else {
        s.warn(format!("not Arch Linux (found {}); package and service commands will not work", platform::os_id(sys)));
    }
    if !Fs::has_openat2() {
        s.warn("the kernel has no openat2; confined paths fall back to a slower check that is resolved in userspace");
    }
    Ok(())
}

/// What `link` would do, counted per package.
#[derive(Default)]
struct LinkCounts {
    unlinked: usize,
    elsewhere: usize,
    foreign: usize,
    stale: usize,
}

fn count_links(sys: &Sys, dir: &StowDir, pkg: &crate::names::PackageName) -> Result<LinkCounts> {
    let plan = link::plan::link(sys, dir, std::slice::from_ref(pkg), STAMP)?;
    let mut c = LinkCounts::default();
    for change in plan.pending() {
        match change {
            Change::Create { .. } => c.unlinked += 1,
            Change::Relink { .. } => c.elsewhere += 1,
            Change::Conflict { .. } => c.foreign += 1,
            Change::Stale { .. } | Change::Replace { .. } => c.stale += 1,
            Change::InPlace { .. } | Change::Unlink { .. } => {}
        }
    }
    Ok(c)
}

/// Every file a package owns must be a link back into the checkout.
/// What detection says, and whether the machine has what follows from it.
/// Warnings throughout: a machine missing its microcode or its Vulkan
/// driver works, slowly and without acceleration, and `othala hardware` is
/// one command away.
pub fn hardware(sys: &Sys, s: &mut Section) -> Result<()> {
    let hw = crate::hardware::detect();
    if hw.cpu.is_none() && hw.gpus.is_empty() {
        s.warn("no CPU or GPU vendor detected; OTHALA_HARDWARE overrides detection (config repo SPECS.md §9)");
        return Ok(());
    }
    s.ok(hw.to_string());

    match crate::pkg::read_hardware(sys) {
        Ok(sets) => {
            let packages = crate::pkg::hardware_packages(&sets, &hw);
            if packages.is_empty() {
                s.warn(format!("modules/system/hardware/hardware.json declares nothing for {hw}"));
            } else if crate::platform::distro(sys) == Some(crate::platform::Distro::Fedora) {
                // hardware.json lists pacman packages only.
                s.ok("hardware packages are not checked on Fedora");
            } else if !sys.run.has("pacman") {
                s.warn("pacman is missing; cannot tell whether the hardware packages are installed");
            } else if crate::txn::ops::pkg::installed(sys, &crate::txn::ops::pkg::Tool::Pacman, &packages)
                .unwrap_or(false)
            {
                s.ok(format!("{} hardware package(s) installed", packages.len()));
            } else {
                s.warn(format!("missing hardware package(s) from {}; run othala hardware", packages.join(" ")));
            }
        }
        Err(e) => {
            s.warn(format!("cannot read modules/system/hardware/hardware.json: {e:#}"));
        }
    }

    for (rel, current) in crate::cmd::hardware::dropin_states(sys, &hw) {
        if current {
            s.ok(format!("/etc/{rel} matches what detection says"));
        } else {
            s.warn(format!("/etc/{rel} is missing or stale; run othala hardware"));
        }
    }
    initramfs(sys, s);
    Ok(())
}

/// A drop-in nothing has read is a drop-in that changes nothing at the next
/// boot, the same failure `grub()` checks for below.
fn initramfs(sys: &Sys, s: &mut Section) {
    let Ok(dropin) = crate::sys::Loc::new(crate::sys::Root::Etc, "mkinitcpio.conf.d/00-othala-hardware.conf") else {
        return;
    };
    let Ok(Some(meta)) = sys.fs.lstat(&dropin) else { return };
    let Ambient::Found(entries) = ambient_list(Path::new("/boot")) else {
        return;
    };
    let stale: Vec<&String> = entries
        .iter()
        .filter(|(n, m)| n.starts_with("initramfs-") && !n.ends_with("-fallback.img") && m.mtime < meta.mtime)
        .map(|(n, _)| n)
        .collect();
    if stale.is_empty() {
        return;
    }
    s.warn(format!(
        "{} is older than /etc/mkinitcpio.conf.d/00-othala-hardware.conf; run sudo mkinitcpio -P",
        stale.iter().map(|n| n.as_str()).collect::<Vec<_>>().join(", ")
    ));
}

pub fn links(sys: &Sys, s: &mut Section) -> Result<()> {
    let all = module::all(sys)?;
    let dir = StowDir::modules(sys, &module::enabled(sys, &all)?)?;
    for pkg in dir.packages(sys)? {
        let c = match count_links(sys, &dir, &pkg) {
            Ok(c) => c,
            Err(e) => {
                s.problem(format!("{pkg}: {e:#}"));
                continue;
            }
        };
        if c.stale > 0 {
            s.problem(format!("{pkg}: {} link(s) point at a missing file; run othala link", c.stale));
        }
        if c.foreign > 0 {
            s.problem(format!(
                "{pkg}: {} path(s) occupied by something othala does not own; run othala link",
                c.foreign
            ));
        }
        if c.elsewhere > 0 {
            s.warn(format!("{pkg}: {} link(s) point elsewhere in the checkout; run othala link {pkg}", c.elsewhere));
        }
        if c.unlinked > 0 {
            s.warn(format!("{pkg}: {} file(s) not linked; run othala link {pkg}", c.unlinked));
        }
        if c.stale + c.foreign + c.elsewhere + c.unlinked == 0 {
            s.ok(format!("{pkg}: linked"));
        }
    }
    match merge::plan(sys, &module::enabled(sys, &all)?, &mut |_| Ok(merge::Choice::Keep)) {
        Ok(plan) => {
            for p in plan.files {
                s.warn(format!("{}: a module's keys are not merged in; run othala link", sys.show(&p.loc)));
            }
            for e in plan.edits {
                s.warn(format!(
                    "{} {}: changed by hand; othala link asks whether to keep it",
                    sys.show(&e.target),
                    e.key
                ));
            }
        }
        Err(e) => _ = s.problem(format!("merge: {e:#}")),
    }
    Ok(())
}

/// Vendor install scripts (rustup, bun, deno, nvm, the various curl | sh
/// installers) append to shell rc files. Ours are links into the checkout,
/// so an append edits tracked content. ZDOTDIR blunts this by moving the
/// file zsh actually reads, which turns most appends into a stray, inert
/// `~/.zshrc`.
pub fn installer(sys: &Sys, s: &mut Section) -> Result<()> {
    if link::is_repo_link(sys, &Loc::new(Root::Home, ".zshenv")?)? {
        for stray in [".zshrc", ".zprofile", ".zlogin", ".zlogout"] {
            let loc = Loc::new(Root::Home, stray)?;
            if sys.fs.lstat(&loc)?.is_some() && !link::is_repo_link(sys, &loc)? {
                s.warn(format!(
                    "{} exists, and zsh never reads it: ZDOTDIR points at ~/.config/zsh. An installer most likely \
                     wrote it; move anything worth keeping into ~/.config/zsh/conf.d/99-local.zsh and delete the file",
                    sys.show(&loc)
                ));
            }
        }
    }
    if repo::is_checkout(sys, Checkout::Config) && sys.run.has("git") {
        let changes = repo::changes(sys, Checkout::Config, &["modules"])?;
        if !changes.is_empty() {
            s.warn("modules/ has uncommitted changes. If they are not yours, something wrote through a link:")
                .details = changes;
        }
    }
    Ok(())
}

/// A section that belongs to a module has nothing to check while that
/// module is off: a machine without it has no preset, wallpapers or shell.
fn disabled(sys: &Sys, name: &str, s: &mut Section) -> Result<bool> {
    let all = module::all(sys)?;
    if module::enabled(sys, &all)?.iter().any(|n| n.as_str() == name) {
        return Ok(false);
    }
    s.ok(format!("the {name} module is not enabled; nothing to check"));
    Ok(true)
}

/// Is a theme applied, and is every file it generates on disk and current?
pub fn theme(sys: &Sys, s: &mut Section) -> Result<()> {
    if disabled(sys, "theme", s)? {
        return Ok(());
    }
    let Some(recorded) = theme::read_state_value(sys) else {
        s.warn("no preset applied yet; run othala preset use <name>");
        return Ok(());
    };
    let active = recorded.get("preset").and_then(|v| v.as_str()).unwrap_or("?").to_owned();
    let applied = recorded.get("applied_at").and_then(|v| v.as_str()).unwrap_or("?");
    let exists = crate::names::PresetName::try_from(active.as_str())
        .ok()
        .map(|n| sys.fs.exists(&theme::shipped_loc(&n)?))
        .transpose()?
        .unwrap_or(false);
    if !exists {
        s.problem(format!(
            "preset {active} is active but presets/{active} no longer exists; run othala preset use <name>"
        ));
        return Ok(());
    }
    s.ok(format!("preset {active} applied {applied}"));

    let request = Request {
        preset: theme::default_preset(sys, &LocalToml::read(sys)?)?,
        wallpaper: Wallpaper::Carry,
        overrides: None,
        pin: false,
    };
    match apply::plan(sys, &request) {
        Ok(plan) => {
            let (missing, stale): (Vec<_>, Vec<_>) = plan.pending.iter().partition(|p| p.new);
            for p in &missing {
                s.problem(format!("{} is missing; run othala theme reapply", sys.show(&p.loc)));
            }
            if !stale.is_empty() {
                s.warn(format!(
                    "{} generated file(s) differ from what the theme renders now; run othala theme reapply",
                    stale.len()
                ))
                .details = stale.iter().map(|p| sys.show(&p.loc)).collect();
            }
            if plan.pending.is_empty() {
                s.ok("every generated file is present and current");
            }
        }
        Err(e) => {
            s.problem(format!("the theme does not render: {e:#}"));
        }
    }

    if !sys.run.has("matugen") && any_preset_matches_wallpaper(sys)? {
        s.warn("matugen is not installed; presets that match colours to their wallpaper cannot be applied");
    }
    Ok(())
}

fn any_preset_matches_wallpaper(sys: &Sys) -> Result<bool> {
    for name in theme::shipped_names(sys)? {
        let Some(v) = theme::read_shipped(sys, &name)? else { continue };
        if v.get("match_wallpaper").and_then(serde_json::Value::as_bool) == Some(true) {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Wallpapers and fonts. Sizes rather than checksums: doctor is run often,
/// and hashing the whole collection takes a while. `othala assets verify`
/// is the thorough one, and this points at it.
pub fn assets(sys: &Sys, s: &mut Section) -> Result<()> {
    if disabled(sys, "theme", s)? {
        return Ok(());
    }
    let manifest = theme::read_manifest(sys)?;
    let (mut missing, mut wrong) = (0, 0);
    for (id, meta) in &manifest {
        match theme::wallpaper_file(sys, id)? {
            None => missing += 1,
            Some(loc) => {
                if sys.fs.stat(&loc)?.is_none_or(|m| m.len != meta.bytes) {
                    wrong += 1;
                }
            }
        }
    }
    if wrong > 0 {
        s.problem(format!("{wrong} wallpaper(s) are not the size the manifest records; run othala assets verify"));
    } else if missing > 0 {
        s.warn(format!("{missing} wallpaper(s) are not installed; run othala assets fetch"));
    } else {
        s.ok("every wallpaper in the manifest is installed");
    }

    match assets::missing_fonts(sys)? {
        None => {
            s.warn("fontconfig is not installed; cannot tell whether the themes' fonts are available");
        }
        Some(fonts) if fonts.is_empty() => s.ok("every font the themes name is installed"),
        Some(fonts) => {
            for (family, f) in fonts {
                s.warn(format!("font {family} is missing; install {}", f.package));
            }
        }
    }
    Ok(())
}

/// The shell backend: is one installed, are its links in place, does
/// Hyprland know it, and is anything it replaces running alongside it?
pub fn shell(sys: &Sys, s: &mut Section) -> Result<()> {
    if disabled(sys, "shell", s)? {
        return Ok(());
    }
    let Some(name) = shell::active(sys)? else {
        s.warn("no shell backend installed; run othala shell use astral");
        return Ok(());
    };
    let Some(profile) = shell::try_read(sys, &name)? else {
        s.problem(format!("shell backend {name} is recorded as active but shells/{name} no longer exists"));
        return Ok(());
    };
    s.ok(format!("shell backend {name}"));

    let mut unlinked = 0;
    for (dir, pkgs) in shell::links(sys, &name, &profile)? {
        unlinked += link::plan::link(sys, &dir, &pkgs, STAMP)?.pending().count();
    }
    if unlinked > 0 {
        s.problem(format!("{name}: {unlinked} file(s) not linked; run othala shell use {name}"));
    } else {
        s.ok(format!("{name}: linked"));
    }

    let fragment = shell::fragment_loc()?;
    if sys.fs.exists(&fragment)? {
        s.ok(format!("Hyprland knows about {name} ({})", sys.show(&fragment)));
    } else {
        s.problem(format!("{} is missing; run othala shell use {name}", sys.show(&fragment)));
    }

    // Two notification daemons is not an error either can report: the
    // second to ask for the D-Bus name never receives anything, and the
    // symptom is notifications silently going to the wrong place.
    if sys.run.has("pgrep") {
        for stray in &profile.replaces {
            if sys.run.run(&Cmd::new("pgrep").args(["-x", stray])).is_ok_and(|o| o.ok()) {
                s.problem(format!("{stray} is running, and {name} replaces it; stop and disable it"));
            }
        }
    }
    Ok(())
}

/// Is a Plasma session running? A warning only: doctor also runs from a TTY or over ssh.
pub fn plasma(sys: &Sys, s: &mut Section) -> Result<()> {
    if disabled(sys, "plasma", s)? {
        return Ok(());
    }
    if crate::theme::screens::plasma_runs(sys) {
        s.ok("a Plasma session is running");
    } else {
        s.warn("no Plasma session is running; the reload hooks and display commands skip Plasma until one is");
    }
    Ok(())
}

/// The root-owned side: the files under `system/` and the units.
pub fn system(sys: &Sys, s: &mut Section) -> Result<()> {
    match system::plan(sys, STAMP) {
        Ok(files) => {
            let mut matched = 0;
            for f in &files {
                if f.current {
                    matched += 1;
                } else if f.differs {
                    s.warn(format!(
                        "/{} differs from the repository; othala system backs it up and replaces it",
                        f.rel
                    ));
                } else {
                    s.warn(format!("/{} is not installed; run othala system", f.rel));
                }
            }
            if !files.is_empty() && matched == files.len() {
                s.ok(format!("{matched} system file(s) match the repository"));
            }
        }
        Err(e) => {
            s.warn(format!("cannot compare the system files without sudo: {e:#}"));
        }
    }

    // Warnings rather than problems: a machine with no greeter still has a
    // TTY, and one with no cleanup timer still boots — it just fills up
    // eventually. UNITS says what each absence actually costs.
    if !sys.run.has("systemctl") {
        return Ok(());
    }
    for (unit, missing) in system::UNITS {
        if !system::unit_installed(sys, unit) {
            s.warn(format!("{unit} is not installed; {missing}"));
        } else if crate::txn::ops::system::unit_state(sys, unit).is_ok_and(|st| st == "enabled") {
            s.ok(format!("{unit} is enabled"));
        } else {
            s.warn(format!("{unit} is not enabled; run othala system"));
        }
    }
    Ok(())
}

fn findmnt(sys: &Sys, target: &str) -> Option<String> {
    sys.run.stdout(&Cmd::new("findmnt").args(["-no", "FSTYPE", target])).ok().filter(|t| !t.is_empty())
}

/// The boot and snapshot stack (docs/00-arch-install.md §4, §11, §12).
pub fn boot(sys: &Sys, s: &mut Section) -> Result<()> {
    let Some(fstype) = sys.run.has("findmnt").then(|| findmnt(sys, "/")).flatten() else {
        s.warn("cannot tell what filesystem / is on; skipping the snapshot checks");
        return Ok(());
    };
    if fstype != "btrfs" {
        s.warn(format!(
            "/ is {fstype}, not btrfs; snapper and grub-btrfs have nothing to snapshot (docs/00-arch-install.md §4)"
        ));
        return Ok(());
    }
    s.ok("/ is btrfs");

    // No output means /boot is not a mount point of its own, which is what
    // this layout wants. A separate filesystem there is almost always an ESP
    // left mounted at /boot, and it breaks the snapshot entries rather than
    // the boot: grub-btrfs reads the kernel out of the snapshot, so with the
    // ESP there every snapshot in the menu has no kernel to load.
    if let Some(boot_fs) = findmnt(sys, "/boot")
        && boot_fs != "btrfs"
    {
        s.problem(format!(
            "/boot is a separate {boot_fs} filesystem; it must be inside the btrfs volume, with the ESP at /efi \
             (docs/00-arch-install.md §4)"
        ));
    }

    match ambient_list(Path::new("/.snapshots")) {
        Ambient::Missing => {
            s.warn("/.snapshots does not exist; run snapper -c root create-config / (docs/00-arch-install.md §12)");
        }
        Ambient::Unreadable => {
            s.warn("/.snapshots is not readable without sudo; cannot count snapshots");
        }
        Ambient::Found(entries) => {
            // NUMBER_LIMIT plus NUMBER_LIMIT_IMPORTANT plus the timeline puts
            // a healthy machine around thirty, and snapper-cleanup runs
            // hourly. Sixty means nothing is expiring them, which is the one
            // failure that fills the disk.
            let count = entries.iter().filter(|(_, m)| m.kind == Kind::Dir).count();
            if count > 60 {
                s.warn(format!(
                    "{count} snapshots in /.snapshots; snapper-cleanup does not appear to be expiring them \
                     (docs/91-troubleshooting.md)"
                ));
            } else {
                s.ok(format!("{count} snapshot(s) in /.snapshots"));
            }
        }
    }
    grub(sys, s);
    Ok(())
}

/// The kernel list in the boot menu is generated, so a kernel installed
/// without the 95-grub-mkconfig hook firing is on disk and absent from the
/// menu. Comparing timestamps is what catches that.
fn grub(sys: &Sys, s: &mut Section) {
    if !sys.run.has("grub-mkconfig") {
        s.warn("grub is not installed; this machine boots with something else");
        return;
    }
    let cfg = "/boot/grub/grub.cfg";
    let cfg_meta = match ambient_stat(Path::new(cfg)) {
        Ambient::Found(m) => m,
        Ambient::Unreadable => {
            s.warn("/boot/grub is not readable; cannot check whether the boot menu is current");
            return;
        }
        Ambient::Missing => {
            s.problem(format!("{cfg} is missing; run sudo grub-mkconfig -o {cfg}"));
            return;
        }
    };
    let Ambient::Found(entries) = ambient_list(Path::new("/boot")) else {
        s.warn("/boot is not readable; cannot check whether the boot menu is current");
        return;
    };
    let newer = entries.iter().find(|(n, m)| n.starts_with("vmlinuz-") && m.mtime > cfg_meta.mtime);
    match newer {
        Some((name, _)) => {
            s.problem(format!(
                "{name} is newer than {cfg}; the 95-grub-mkconfig hook did not run, so the boot menu does not list it"
            ));
        }
        None => s.ok(format!("{cfg} is newer than every kernel in /boot")),
    }
}

pub fn state(sys: &Sys, s: &mut Section) -> Result<()> {
    let loc = local_toml::loc()?;
    if sys.fs.exists(&loc)? {
        s.ok(format!("machine config at {}", sys.show(&loc)));
    } else {
        s.warn(format!("no {} yet (config repo SPECS.md §9)", sys.show(&loc)));
    }
    for j in Journal::pending(sys)? {
        s.problem(format!(
            "transaction {} ({}) did not finish; run othala txn show {id}, then othala txn rollback {id}",
            j.id,
            j.command,
            id = j.id
        ));
    }
    Ok(())
}
