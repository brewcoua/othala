//! Package reconciliation and plugins: `othala sync` (config repo SPECS.md §9).
//!
//! What is declared lives in `packages/<set>.json`, one list that flags the
//! AUR's packages, plus `[packages] extra` in local.toml for what one machine
//! alone needs. Reconciling installs what is declared and missing. It never
//! removes anything: nothing here can tell a package this repository used
//! to declare from one installed by hand.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

use anyhow::{Context, Result, bail};
use serde::Deserialize;
use toml_edit::Item;

use crate::error::user;
use crate::hardware::Hardware;
use crate::names::SetName;
use crate::paths;
use crate::sys::{Cmd, Kind, Loc, Root, Sys};
use crate::theme::local_toml::LocalToml;
use crate::txn::op::Op;
use crate::txn::ops::exec::{Argv, Exec};
use crate::txn::ops::pkg::{PackageInstall, Tool};

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PackageSet {
    #[serde(default)]
    pub description: Option<String>,
    #[serde(default)]
    pub packages: Vec<Package>,
}

/// A name from the repositories, or `{"name": …, "aur": true}`.
#[derive(Clone, Debug, Deserialize)]
#[serde(untagged)]
pub enum Package {
    Repo(String),
    Flagged { name: String, aur: bool },
}

impl Package {
    pub fn name(&self) -> &str {
        match self {
            Self::Repo(name) | Self::Flagged { name, .. } => name,
        }
    }

    pub fn aur(&self) -> bool {
        matches!(self, Self::Flagged { aur: true, .. })
    }
}

/// `packages/hardware.json` is keyed by vendor rather than a list, because
/// what it declares depends on the machine. It is not a set: `othala
/// hardware` installs the groups that match what it detected, and nothing
/// installs the whole file.
pub const HARDWARE: &str = "hardware";

fn set_loc(name: &SetName) -> Result<Loc> {
    Ok(Loc::new(Root::Repo, &format!("packages/{name}.json"))?)
}

/// Every set under `packages/`, sorted.
pub fn set_names(sys: &Sys) -> Result<Vec<SetName>> {
    let dir = Loc::new(Root::Repo, "packages")?;
    let mut out: Vec<SetName> = sys
        .fs
        .list(&dir)?
        .iter()
        .filter_map(|f| f.strip_suffix(".json"))
        .filter(|n| *n != HARDWARE)
        .filter_map(|n| n.parse().ok())
        .collect();
    out.sort();
    Ok(out)
}

pub fn exists(sys: &Sys, name: &SetName) -> Result<bool> {
    Ok(sys.fs.lstat(&set_loc(name)?)?.is_some_and(|m| m.kind == Kind::File))
}

pub fn read_set(sys: &Sys, name: &SetName) -> Result<PackageSet> {
    if name.as_str() == HARDWARE {
        return Err(user(format!("{HARDWARE} is not a package set; othala hardware installs what it declares")));
    }
    let loc = set_loc(name)?;
    let Some(text) = sys.fs.read_string(&loc)? else {
        return Err(user(format!("unknown package set: {name} (packages/{name}.json does not exist)")));
    };
    let set: PackageSet = serde_json::from_str(&text).with_context(|| format!("{} is malformed", sys.show(&loc)))?;
    for p in &set.packages {
        check_package(p.name()).with_context(|| format!("in {}", sys.show(&loc)))?;
    }
    Ok(set)
}

/// Arch's rule for package names. It also keeps a name from reaching
/// pacman's command line as an option.
pub fn check_package(name: &str) -> Result<()> {
    let ok = name.bytes().enumerate().all(|(i, b)| {
        b.is_ascii_lowercase() || b.is_ascii_digit() || b"@_+".contains(&b) || (i > 0 && b"-.".contains(&b))
    });
    if name.is_empty() || !ok {
        bail!("{name:?} is not a valid package name");
    }
    Ok(())
}

/// One vendor's group in `packages/hardware.json`. Official repositories
/// only — a group needing the AUR would mean othala could not provision a
/// machine before it has a helper, so an `aur` key here is an error.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HardwareGroup {
    #[serde(default)]
    pub description: Option<String>,
    pub pacman: Vec<String>,
}

/// `packages/hardware.json`.
#[derive(Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HardwareSets {
    #[serde(default)]
    pub description: Option<String>,
    #[serde(default)]
    pub cpu: BTreeMap<String, HardwareGroup>,
    #[serde(default)]
    pub gpu: BTreeMap<String, HardwareGroup>,
}

pub fn read_hardware(sys: &Sys) -> Result<HardwareSets> {
    let loc = Loc::new(Root::Repo, &format!("packages/{HARDWARE}.json"))?;
    let Some(text) = sys.fs.read_string(&loc)? else {
        return Err(user(format!("{} does not exist", sys.show(&loc))));
    };
    let sets: HardwareSets = serde_json::from_str(&text).with_context(|| format!("{} is malformed", sys.show(&loc)))?;
    for g in sets.cpu.values().chain(sets.gpu.values()) {
        for p in &g.pacman {
            check_package(p).with_context(|| format!("in {}", sys.show(&loc)))?;
        }
    }
    Ok(sets)
}

/// What the detected hardware asks for: the CPU vendor's group and one per
/// GPU vendor, each package once. A vendor with no group is not an error —
/// othala simply has nothing to install for it.
pub fn hardware_packages(sets: &HardwareSets, hw: &Hardware) -> Vec<String> {
    let mut out = BTreeSet::new();
    let groups = hw
        .cpu
        .and_then(|v| sets.cpu.get(v.key()))
        .into_iter()
        .chain(hw.gpu_vendors().into_iter().filter_map(|v| sets.gpu.get(v.key())));
    for g in groups {
        out.extend(g.pacman.iter().cloned());
    }
    out.into_iter().collect()
}

/// `[packages] extra` in local.toml.
pub fn extras(sys: &Sys) -> Result<Vec<String>> {
    let local = LocalToml::read(sys)?;
    let Some(arr) = local.doc.get("packages").and_then(|p| p.get("extra")).and_then(Item::as_array) else {
        return Ok(Vec::new());
    };
    let mut out = Vec::new();
    for v in arr {
        let s = v.as_str().context("[packages] extra must be a list of package names")?;
        check_package(s).context("in [packages] extra")?;
        out.push(s.to_owned());
    }
    Ok(out)
}

/// What pacman has installed (`pacman -Qq`).
fn installed(sys: &Sys) -> Result<BTreeSet<String>> {
    let out = sys.run.run(&Cmd::new("pacman").arg("-Qq"))?;
    Ok(out.stdout_str().lines().map(str::to_owned).collect())
}

/// paru by preference, yay if that is what the machine has.
/// `OTHALA_AUR_HELPER` goes first. A helper that cannot run is not one:
/// see `helper_broken`.
pub fn helper(sys: &Sys) -> Option<String> {
    candidates(sys).into_iter().find(|h| runs(sys, h))
}

/// A helper that is installed and does not run. The usual cause is a
/// pacman upgrade that bumped libalpm's soname under a helper built
/// against the old one, which is why `bootstrap --only helper` builds paru
/// from source and can be run again to rebuild it.
pub fn helper_broken(sys: &Sys) -> Option<String> {
    candidates(sys).into_iter().find(|h| !runs(sys, h))
}

/// The helpers this machine has, in the order othala prefers them.
fn candidates(sys: &Sys) -> Vec<String> {
    let mut out: Vec<String> = paths::var("OTHALA_AUR_HELPER").into_iter().collect();
    for h in ["paru", "yay"] {
        if !out.iter().any(|o| o == h) {
            out.push(h.to_owned());
        }
    }
    out.retain(|h| sys.run.has(h));
    out
}

/// Whether the helper's own binary works. `--version` loads libalpm and
/// exits, so it fails exactly when the dynamic link is broken.
fn runs(sys: &Sys, helper: &str) -> bool {
    sys.run.run(&Cmd::new(helper).arg("--version")).is_ok_and(|o| o.ok())
}

/// Whether installs pass `--noconfirm`.
pub fn noconfirm(assume_yes: bool) -> bool {
    paths::flag("OTHALA_NOCONFIRM") || assume_yes
}

/// What a sync would do: the ops, and what to say about them.
#[derive(Debug, Default)]
pub struct Plan {
    pub ops: Vec<PackageInstall>,
    pub info: Vec<String>,
    pub warnings: Vec<String>,
}

/// What `sets` and `inline` (a shell profile's own packages) declare, less
/// what is installed.
pub fn plan(sys: &Sys, sets: &[SetName], inline: &[Package], noconfirm: bool) -> Result<Plan> {
    if sets.is_empty() && inline.is_empty() {
        bail!("no package sets found in {}/packages", sys.paths.root.display());
    }
    let mut declared = Vec::new();
    for s in sets {
        declared.extend(read_set(sys, s)?.packages);
    }
    declared.extend_from_slice(inline);
    if !sys.run.has("pacman") {
        return Err(user("pacman is missing; package sets are Arch-only (config repo SPECS.md §9)"));
    }
    let have = installed(sys)?;
    let missing = |names: &mut dyn Iterator<Item = &str>| -> Vec<String> {
        names.filter(|n| !have.contains(*n)).map(str::to_owned).collect::<BTreeSet<_>>().into_iter().collect()
    };
    let repo = missing(&mut declared.iter().filter(|p| !p.aur()).map(Package::name));
    let aur = missing(&mut declared.iter().filter(|p| p.aur()).map(Package::name));
    let extra = missing(&mut extras(sys)?.iter().map(String::as_str));

    let mut p = Plan::default();
    let names: Vec<&str> = sets.iter().map(SetName::as_str).collect();
    if !names.is_empty() {
        p.info.push(format!("package sets: {}", names.join(" ")));
    }
    if !inline.is_empty() {
        p.info.push("the shell's own packages".to_owned());
    }
    let pacman = |packages: Vec<String>| PackageInstall { tool: Tool::Pacman, packages, noconfirm };
    if !repo.is_empty() {
        p.info.push(format!("installing {} package(s) from the repositories", repo.len()));
        p.ops.push(pacman(repo.clone()));
    }
    // An extra goes through the helper when there is one: a helper covers
    // the repositories too, and local.toml does not say where it is from.
    if !aur.is_empty() || !extra.is_empty() {
        if let Some(h) = helper(sys) {
            p.info.push(format!("installing {} package(s) with {h}", aur.len() + extra.len()));
            let packages = aur.iter().chain(&extra).cloned().collect();
            p.ops.push(PackageInstall { tool: Tool::Helper { name: h }, packages, noconfirm });
        } else {
            if !aur.is_empty() {
                p.warnings
                    .push(format!("no AUR helper found; {} stay missing (install.sh installs paru)", aur.join(" ")));
            }
            if !extra.is_empty() {
                p.ops.push(pacman(extra.clone()));
            }
        }
    }
    if repo.is_empty() && aur.is_empty() && extra.is_empty() {
        p.info.push("every declared package is installed".into());
    }
    Ok(p)
}

// --- plugins ---------------------------------------------------------------

/// Where tmux.conf keeps tpm and its plugins, beside the config rather
/// than tpm's own `~/.tmux` default.
pub fn tmux_plugin_dir(sys: &Sys) -> PathBuf {
    sys.paths.config_home.join("tmux/plugins")
}

fn exists_at(sys: &Sys, path: &Path, kind: Kind) -> bool {
    sys.locate(path).ok().and_then(|l| sys.fs.stat(&l).ok().flatten()).is_some_and(|m| m.kind == kind)
}

/// The plugins' first half: Neovim's, and getting tpm. The ops, and the
/// warnings about what is skipped.
pub fn plugins(sys: &Sys) -> Result<(Vec<Op>, Vec<String>)> {
    let mut ops: Vec<Op> = Vec::new();
    let mut warnings = Vec::new();

    // lazy-lock.json is the declaration: restore, never update.
    let init = sys.paths.config_home.join("nvim/init.lua");
    if !sys.run.has("nvim") {
        warnings.push("nvim is not installed; skipping its plugins".into());
    } else if !exists_at(sys, &init, Kind::File) {
        warnings.push(format!("no {} yet; run othala link, then othala sync plugins", init.display()));
    } else {
        let argv = Argv::new("nvim", ["--headless", "+Lazy! restore", "+qa"]);
        ops.push(Exec::visible("restore Neovim plugins from lazy-lock.json", argv).into());
    }

    if !sys.run.has("tmux") {
        warnings.push("tmux is not installed; skipping its plugins".into());
        return Ok((ops, warnings));
    }
    if !sys.run.has("git") {
        bail!("git is not installed; it is needed to fetch tpm");
    }
    let dir = tmux_plugin_dir(sys);
    let tpm = dir.join("tpm");
    let tpm_s = tpm.to_string_lossy().into_owned();
    if exists_at(sys, &tpm.join(".git"), Kind::Dir) {
        let argv = Argv::new("git", ["-C", &tpm_s, "pull", "--quiet", "--ff-only"]);
        ops.push(Exec::visible("update tpm", argv).into());
    } else {
        let argv =
            Argv::new("git", ["clone", "--quiet", "--depth", "1", "https://github.com/tmux-plugins/tpm", &tpm_s]);
        ops.push(Exec::visible(format!("clone tpm into {}", dir.display()), argv).into());
    }
    Ok((ops, warnings))
}

/// The second half, once tpm is there: install what tmux.conf declares.
/// tpm reads its path from the tmux environment, which exists only once a
/// server has read tmux.conf; passing it works with no server at all.
pub fn tmux_plugins(sys: &Sys) -> Result<Option<Exec>, String> {
    if !sys.run.has("tmux") {
        return Ok(None);
    }
    let dir = tmux_plugin_dir(sys);
    let script = dir.join("tpm/bin/install_plugins");
    if !exists_at(sys, &script, Kind::File) {
        return Err(format!("{} is missing; run prefix + I inside tmux instead", script.display()));
    }
    let argv = Argv::new(&script.to_string_lossy(), Vec::<String>::new())
        .env("TMUX_PLUGIN_MANAGER_PATH", format!("{}/", dir.display()));
    Ok(Some(Exec { visible: false, ..Exec::visible("install tmux plugins", argv) }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    fn sets(s: &Sandbox) {
        s.put(
            &s.repo().join("packages/base.json"),
            r#"{"description":"b","packages":["git","zsh",{"name":"paru-bin","aur":true}]}"#,
        );
        s.put(&s.repo().join("packages/dev.json"), r#"{"packages":["git","rustup"]}"#);
    }

    fn names(v: &[&str]) -> Vec<SetName> {
        v.iter().map(|s| s.parse().unwrap()).collect()
    }

    #[test]
    fn the_hardware_file_declares_a_group_per_vendor() {
        let s = Sandbox::new();
        s.from_fixture("packages/hardware.json");
        let sets = read_hardware(&s.sys).unwrap();
        let hw = Hardware { cpu: Some(crate::hardware::Vendor::Amd), gpus: vec![crate::hardware::Vendor::Amd] };
        assert_eq!(hardware_packages(&sets, &hw), ["amd-ucode", "mesa", "rocm-smi-lib", "vulkan-radeon"]);
        assert!(hardware_packages(&sets, &Hardware::default()).is_empty());
    }

    #[test]
    fn hardware_is_not_a_package_set() {
        let s = Sandbox::new();
        sets(&s);
        s.from_fixture("packages/hardware.json");
        assert!(!set_names(&s.sys).unwrap().iter().any(|n| n.as_str() == HARDWARE));
        let name: SetName = HARDWARE.parse().unwrap();
        assert!(read_set(&s.sys, &name).is_err());
    }

    #[test]
    fn installs_what_is_missing_split_by_source() {
        let s = Sandbox::new();
        sets(&s);
        s.put(&s.home().join(".config/othala/local.toml"), "[packages]\nextra = [\"btop\"]\n");
        s.fake.on("pacman -Qq", FakeRunner::stdout(0, "git\n"));
        let p = plan(&s.sys, &names(&["base", "dev"]), &[], false).unwrap();
        let cmds: Vec<String> = p.ops.iter().map(|o| o.cmd().display()).collect();
        assert_eq!(cmds, ["sudo pacman -S --needed rustup zsh", "paru -S --needed paru-bin btop"]);
        assert_eq!(p.info[0], "package sets: base dev");
    }

    #[test]
    fn a_shells_inline_packages_install_with_the_sets() {
        let s = Sandbox::new();
        sets(&s);
        let inline = [Package::Repo("quickshell".into()), Package::Flagged { name: "qs-aur".into(), aur: true }];
        s.fake.on("pacman -Qq", FakeRunner::stdout(0, "git\nzsh\n"));
        let p = plan(&s.sys, &[], &inline, false).unwrap();
        let cmds: Vec<String> = p.ops.iter().map(|o| o.cmd().display()).collect();
        assert_eq!(cmds, ["sudo pacman -S --needed quickshell", "paru -S --needed qs-aur"]);
        assert_eq!(p.info[0], "the shell's own packages");
        assert!(plan(&s.sys, &[], &[], false).is_err());
    }

    #[test]
    fn without_a_helper_aur_packages_stay_missing() {
        let s = Sandbox::new();
        sets(&s);
        s.missing(&["paru", "yay"]);
        s.fake.on("pacman -Qq", FakeRunner::stdout(0, "git\nzsh\nrustup\n"));
        let p = plan(&s.sys, &names(&["base"]), &[], true).unwrap();
        assert!(p.ops.is_empty());
        assert_eq!(p.warnings, ["no AUR helper found; paru-bin stay missing (install.sh installs paru)"]);
    }

    #[test]
    fn everything_installed_says_so() {
        let s = Sandbox::new();
        sets(&s);
        s.fake.on("pacman -Qq", FakeRunner::stdout(0, "git\nzsh\nrustup\nparu-bin\n"));
        let p = plan(&s.sys, &names(&["base", "dev"]), &[], false).unwrap();
        assert!(p.ops.is_empty());
        assert_eq!(p.info.last().unwrap(), "every declared package is installed");
    }

    #[test]
    fn unknown_sets_and_bad_names_are_refused() {
        let s = Sandbox::new();
        sets(&s);
        let e = plan(&s.sys, &names(&["nope"]), &[], false).unwrap_err();
        assert_eq!(e.to_string(), "unknown package set: nope (packages/nope.json does not exist)");
        s.put(&s.repo().join("packages/bad.json"), r#"{"packages":["--overwrite=*"]}"#);
        assert!(plan(&s.sys, &names(&["bad"]), &[], false).is_err());
    }

    #[test]
    fn no_pacman_is_arch_only() {
        let s = Sandbox::new();
        sets(&s);
        s.missing(&["pacman"]);
        let e = plan(&s.sys, &names(&["base"]), &[], false).unwrap_err();
        assert!(e.to_string().contains("Arch-only"));
    }

    #[test]
    fn plugins_restore_nvim_and_clone_tpm() {
        let s = Sandbox::new();
        s.put(&s.home().join(".config/nvim/init.lua"), "");
        let (ops, warnings) = plugins(&s.sys).unwrap();
        assert!(warnings.is_empty());
        let shown: Vec<String> = ops.iter().map(|o| o.action().describe(&s.sys)).collect();
        assert_eq!(shown[0], "restore Neovim plugins from lazy-lock.json: nvim --headless '+Lazy! restore' +qa");
        assert!(shown[1].contains("git clone --quiet --depth 1 https://github.com/tmux-plugins/tpm"));
        assert!(tmux_plugins(&s.sys).is_err());
        s.put(&s.home().join(".config/tmux/plugins/tpm/bin/install_plugins"), "");
        let e = tmux_plugins(&s.sys).unwrap().unwrap();
        assert!(e.argv.env[0].1.ends_with(".config/tmux/plugins/"));
    }
}
