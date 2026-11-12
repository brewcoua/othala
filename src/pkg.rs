//! Package reconciliation and plugins: `othala sync` (config repo SPECS.md §9).
//!
//! What is declared lives in each module's `pkg` recipe, where an entry may
//! flag the AUR, plus `[packages] extra` in local.toml for what one machine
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
use crate::module::{self, Module};
use crate::names::ModuleName;
use crate::paths;
use crate::platform;
use crate::sys::{Cmd, Kind, Loc, Root, Sys};
use crate::theme::local_toml::LocalToml;
use crate::txn::op::Op;
use crate::txn::ops::exec::{Argv, Exec};
use crate::txn::ops::pkg::{PackageInstall, Tool};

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

/// Arch's rule for package names, widened to uppercase for Fedora's
/// (`NetworkManager`). It also keeps a name from reaching pacman's or dnf's
/// command line as an option.
pub fn check_package(name: &str) -> Result<()> {
    let ok = name
        .bytes()
        .enumerate()
        .all(|(i, b)| b.is_ascii_alphanumeric() || b"@_+".contains(&b) || (i > 0 && b"-.".contains(&b)));
    if name.is_empty() || !ok {
        bail!("{name:?} is not a valid package name");
    }
    Ok(())
}

/// One vendor's group in `hardware.json`. Official repositories
/// only — a group needing the AUR would mean othala could not provision a
/// machine before it has a helper, so an `aur` key here is an error.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HardwareGroup {
    #[serde(default)]
    pub description: Option<String>,
    pub pacman: Vec<String>,
}

/// `modules/system/hardware/hardware.json`, keyed by vendor because what it
/// declares depends on the machine: `othala hardware` installs the groups that
/// match what it detected, and nothing installs the whole file.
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
    let loc = Loc::new(Root::Repo, "modules/system/hardware/hardware.json")?;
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

/// Which of `names` rpm has installed. `rpm -q` prints "package X is not
/// installed" for the others, a line that is never a name in the list.
fn installed_rpm(sys: &Sys, names: &BTreeSet<&str>) -> Result<BTreeSet<String>> {
    if names.is_empty() {
        return Ok(BTreeSet::new());
    }
    let out = sys.run.run(&Cmd::new("rpm").args(["-q", "--qf", "%{NAME}\\n"]).args(names.iter()))?;
    Ok(out.stdout_str().lines().filter(|l| names.contains(l)).map(str::to_owned).collect())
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

/// What `modules` (and what they require) and `inline` (a shell profile's own
/// packages) declare, less what is installed. Arch uses pacman and the AUR
/// helper; Fedora uses dnf, and neither the AUR nor a shell's inline
/// packages exist there.
pub fn plan(sys: &Sys, all: &[Module], modules: &[ModuleName], inline: &[Package], noconfirm: bool) -> Result<Plan> {
    let modules = module::closure(all, modules)?;
    let distro = platform::distro(sys)
        .ok_or_else(|| user(format!("othala supports Arch and Fedora; this is {}", platform::os_id(sys))))?;
    let mut declared = Vec::new();
    for n in &modules {
        declared.extend(module::find(all, n)?.packages(distro));
    }
    let mut p = Plan::default();
    if !modules.is_empty() {
        let names: Vec<&str> = modules.iter().map(ModuleName::as_str).collect();
        p.info.push(format!("modules: {}", names.join(" ")));
    }
    match distro {
        platform::Distro::Arch => {
            declared.extend_from_slice(inline);
            if !inline.is_empty() {
                p.info.push("the shell's own packages".to_owned());
            }
            plan_pacman(sys, &declared, noconfirm, &mut p)?;
        }
        platform::Distro::Fedora => plan_dnf(sys, &declared, noconfirm, &mut p)?,
    }
    Ok(p)
}

fn plan_pacman(sys: &Sys, declared: &[Package], noconfirm: bool, p: &mut Plan) -> Result<()> {
    if !sys.run.has("pacman") {
        return Err(user("pacman is missing; it is needed to install packages on Arch"));
    }
    let have = installed(sys)?;
    let missing = |names: &mut dyn Iterator<Item = &str>| -> Vec<String> {
        names.filter(|n| !have.contains(*n)).map(str::to_owned).collect::<BTreeSet<_>>().into_iter().collect()
    };
    let repo = missing(&mut declared.iter().filter(|p| !p.aur()).map(Package::name));
    let aur = missing(&mut declared.iter().filter(|p| p.aur()).map(Package::name));
    let extra = missing(&mut extras(sys)?.iter().map(String::as_str));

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
    Ok(())
}

fn plan_dnf(sys: &Sys, declared: &[Package], noconfirm: bool, p: &mut Plan) -> Result<()> {
    if !sys.run.has("dnf") {
        return Err(user("dnf is missing; it is needed to install packages on Fedora"));
    }
    let extra = extras(sys)?;
    // An AUR entry has no Fedora meaning: never sent to dnf.
    let names: BTreeSet<&str> =
        declared.iter().filter(|p| !p.aur()).map(Package::name).chain(extra.iter().map(String::as_str)).collect();
    let have = installed_rpm(sys, &names)?;
    let missing: Vec<String> = names.into_iter().filter(|n| !have.contains(*n)).map(str::to_owned).collect();
    if missing.is_empty() {
        p.info.push("every declared package is installed".into());
    } else {
        p.info.push(format!("installing {} package(s) with dnf", missing.len()));
        p.ops.push(PackageInstall { tool: Tool::Dnf, packages: missing, noconfirm });
    }
    Ok(())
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
    #[test]
    fn package_names_follow_both_distributions() {
        assert!(super::check_package("NetworkManager").is_ok());
        assert!(super::check_package("gcc-c++").is_ok());
        assert!(super::check_package("-Syu").is_err());
        assert!(super::check_package("a b").is_err());
    }

    use super::*;
    use crate::sys::proc::FakeRunner;
    use crate::testing::Sandbox;

    fn module(s: &Sandbox, layer: &str, name: &str, requires: &[&str], packages: &str) {
        let req = requires.iter().map(|r| format!("\"{r}\"")).collect::<Vec<_>>().join(",");
        s.put(
            &s.repo().join("modules").join(layer).join(name).join("module.json"),
            &format!(
                r#"{{"label":"{name}","description":"d","requires":[{req}],"install":[{{"kind":"pkg","arch":[{packages}]}}]}}"#
            ),
        );
    }

    fn sets(s: &Sandbox) {
        s.put(&s.etc().join("os-release"), "ID=arch\n");
        module(s, "system", "base", &[], r#""git","zsh",{"name":"paru-bin","aur":true}"#);
        module(s, "tools", "dev", &["base"], r#""git","rustup""#);
    }

    fn names(v: &[&str]) -> Vec<ModuleName> {
        v.iter().map(|s| s.parse().unwrap()).collect()
    }

    fn plan_of(s: &Sandbox, modules: &[&str], inline: &[Package], noconfirm: bool) -> Result<Plan> {
        plan(&s.sys, &module::all(&s.sys)?, &names(modules), inline, noconfirm)
    }

    #[test]
    fn the_hardware_file_declares_a_group_per_vendor() {
        let s = Sandbox::new();
        s.from_fixture("modules/system/hardware/hardware.json");
        let sets = read_hardware(&s.sys).unwrap();
        let hw = Hardware { cpu: Some(crate::hardware::Vendor::Amd), gpus: vec![crate::hardware::Vendor::Amd] };
        assert_eq!(hardware_packages(&sets, &hw), ["amd-ucode", "mesa", "rocm-smi-lib", "vulkan-radeon"]);
        assert!(hardware_packages(&sets, &Hardware::default()).is_empty());
    }

    #[test]
    fn installs_what_is_missing_split_by_source() {
        let s = Sandbox::new();
        sets(&s);
        s.put(&s.home().join(".config/othala/local.toml"), "[packages]\nextra = [\"btop\"]\n");
        s.fake.on("pacman -Qq", FakeRunner::stdout(0, "git\n"));
        let p = plan_of(&s, &["dev"], &[], false).unwrap();
        let cmds: Vec<String> = p.ops.iter().map(|o| o.cmd().display()).collect();
        assert_eq!(cmds, ["sudo pacman -S --needed rustup zsh", "paru -S --needed paru-bin btop"]);
        assert_eq!(p.info[0], "modules: base dev");
    }

    #[test]
    fn a_shells_inline_packages_install_with_the_sets() {
        let s = Sandbox::new();
        sets(&s);
        let inline = [Package::Repo("quickshell".into()), Package::Flagged { name: "qs-aur".into(), aur: true }];
        s.fake.on("pacman -Qq", FakeRunner::stdout(0, "git\nzsh\n"));
        let p = plan_of(&s, &[], &inline, false).unwrap();
        let cmds: Vec<String> = p.ops.iter().map(|o| o.cmd().display()).collect();
        assert_eq!(cmds, ["sudo pacman -S --needed quickshell", "paru -S --needed qs-aur"]);
        assert_eq!(p.info[0], "the shell's own packages");
    }

    #[test]
    fn without_a_helper_aur_packages_stay_missing() {
        let s = Sandbox::new();
        sets(&s);
        s.missing(&["paru", "yay"]);
        s.fake.on("pacman -Qq", FakeRunner::stdout(0, "git\nzsh\nrustup\n"));
        let p = plan_of(&s, &["base"], &[], true).unwrap();
        assert!(p.ops.is_empty());
        assert_eq!(p.warnings, ["no AUR helper found; paru-bin stay missing (install.sh installs paru)"]);
    }

    #[test]
    fn everything_installed_says_so() {
        let s = Sandbox::new();
        sets(&s);
        s.fake.on("pacman -Qq", FakeRunner::stdout(0, "git\nzsh\nrustup\nparu-bin\n"));
        let p = plan_of(&s, &["dev"], &[], false).unwrap();
        assert!(p.ops.is_empty());
        assert_eq!(p.info.last().unwrap(), "every declared package is installed");
    }

    #[test]
    fn unknown_modules_and_bad_names_are_refused() {
        let s = Sandbox::new();
        sets(&s);
        let e = plan_of(&s, &["nope"], &[], false).unwrap_err();
        assert_eq!(e.to_string(), "no module named nope");
        module(&s, "tools", "bad", &[], r#""--overwrite=*""#);
        assert!(module::all(&s.sys).is_err());
    }

    #[test]
    fn no_pacman_is_an_error_on_arch() {
        let s = Sandbox::new();
        sets(&s);
        s.missing(&["pacman"]);
        let e = plan_of(&s, &["base"], &[], false).unwrap_err();
        assert!(e.to_string().contains("pacman is missing"));
    }

    #[test]
    fn an_unknown_distribution_is_refused() {
        let s = Sandbox::new();
        sets(&s);
        s.put(&s.etc().join("os-release"), "ID=debian\n");
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        let e = plan_of(&s, &["base"], &[], false).unwrap_err();
        assert!(e.to_string().contains("supports Arch and Fedora"), "{e}");
        assert!(s.commands().is_empty());
    }

    fn fedora(s: &Sandbox) {
        module(s, "system", "base", &[], r#""git","zsh",{"name":"paru-bin","aur":true}"#);
        s.put(
            &s.repo().join("modules/tools/dev/module.json"),
            r#"{"label":"dev","description":"d","requires":["base"],"install":[{"kind":"pkg","arch":["rustup"],"fedora":["git","rust","cargo"]}]}"#,
        );
        s.put(&s.etc().join("os-release"), "ID=fedora\n");
    }

    #[test]
    fn fedora_installs_the_fedora_lists_with_dnf() {
        let s = Sandbox::new();
        fedora(&s);
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        s.put(&s.home().join(".config/othala/local.toml"), "[packages]\nextra = [\"btop\"]\n");
        s.fake.on(
            "rpm -q",
            FakeRunner::stdout(1, "git\npackage cargo is not installed\npackage rust is not installed\n"),
        );
        let inline = [Package::Repo("quickshell".into())];
        let p = plan_of(&s, &["dev"], &inline, true).unwrap();
        let cmds: Vec<String> = p.ops.iter().map(|o| o.cmd().display()).collect();
        assert_eq!(cmds, ["sudo dnf install --assumeyes btop cargo rust"]);
        let all = s.commands().join("\n");
        assert!(!all.contains("pacman") && !all.contains("paru") && !all.contains("yay"), "{all}");
        assert!(all.contains(r"rpm -q --qf '%{NAME}\n' btop cargo git rust"), "{all}");
    }

    #[test]
    fn fedora_with_everything_installed_does_nothing() {
        let s = Sandbox::new();
        fedora(&s);
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        s.fake.on("rpm -q", FakeRunner::stdout(0, "git\n"));
        let p = plan_of(&s, &["base"], &[], false).unwrap();
        assert!(p.ops.is_empty());
        assert_eq!(p.info.last().unwrap(), "every declared package is installed");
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
