//! What the non-`pkg` recipes do: npm or pnpm packages, a shallow clone, a
//! dnf repository.

use anyhow::{Result, bail};
use serde::{Deserialize, Serialize};

use crate::sys::proc::{Output, Stdin};
use crate::sys::{Cmd, Kind, Loc, Root, Sys};
use crate::txn::op::{Action, Precheck, Prev, Reversibility, Stash, Undo};
use crate::txn::ops::fs::{missing_dirs, remove_made};

/// The npm prefix as a path under `~/`; `None` is `~/.local`.
fn prefix_loc(prefix: Option<&Loc>) -> Result<Loc> {
    match prefix {
        Some(p) => Ok(p.clone()),
        None => Ok(Loc::new(Root::Home, ".local")?),
    }
}

/// The prefix as the recipe writes it, for messages.
fn prefix_text(prefix: Option<&Loc>) -> String {
    format!("~/{}", prefix.map_or(".local", Loc::rel_str))
}

/// What installs an `npm` recipe's packages; npm when absent, as in journals
/// older than the field.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Manager {
    #[default]
    Npm,
    /// Into `<prefix>/node_modules`, a project of its own: pnpm's global
    /// directory moves between versions and needs `PNPM_HOME` on `PATH`.
    Pnpm,
}

impl Manager {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Npm => "npm",
            Self::Pnpm => "pnpm",
        }
    }

    /// Where the packages go below the prefix.
    fn modules(self) -> &'static str {
        match self {
            Self::Npm => "lib/node_modules",
            Self::Pnpm => "node_modules",
        }
    }

    /// `npm <verb> --global --prefix <prefix>`, or `pnpm <verb> --dir <prefix>`.
    /// pnpm leaves dependency build scripts unrun, and by default fails the
    /// install for having skipped them; the packages installed are the ones
    /// that ship prebuilt binaries.
    fn command(self, verb: &str, prefix: std::path::PathBuf) -> Cmd {
        match self {
            Self::Npm => Cmd::new("npm").args([verb, "--global", "--prefix"]).arg(prefix),
            Self::Pnpm => Cmd::new("pnpm").args([verb, "--config.strict-dep-builds=false", "--dir"]).arg(prefix),
        }
    }
}

/// Where a package goes: `<prefix>/lib/node_modules/<name>` with npm,
/// `<prefix>/node_modules/<name>` with pnpm.
fn module_dir(manager: Manager, prefix: Option<&Loc>, name: &str) -> Result<Loc> {
    Ok(prefix_loc(prefix)?.join(&format!("{}/{name}", manager.modules()))?)
}

/// `npm install --global --prefix <prefix>` or `pnpm add --dir <prefix>`,
/// skipped when every package is already there. Not undone: the packages
/// may share dependencies with others. `prefix` is `~/.local` when absent,
/// as in journals older than the field.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct NpmInstall {
    pub packages: Vec<String>,
    #[serde(default)]
    pub prefix: Option<Loc>,
    #[serde(default)]
    pub manager: Manager,
}

impl NpmInstall {
    fn missing(&self, sys: &Sys) -> Result<Vec<&String>> {
        let mut out = Vec::new();
        for p in &self.packages {
            if sys.fs.lstat(&module_dir(self.manager, self.prefix.as_ref(), p)?)?.is_none() {
                out.push(p);
            }
        }
        Ok(out)
    }
}

impl Action for NpmInstall {
    fn describe(&self, _: &Sys) -> String {
        let m = self.manager.as_str();
        format!("install with {m} into {}: {}", prefix_text(self.prefix.as_ref()), self.packages.join(" "))
    }

    fn reversibility(&self) -> Reversibility {
        Reversibility::Snapshot
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        if self.missing(sys)?.is_empty() {
            return Ok(Precheck::AlreadyDone);
        }
        let m = self.manager.as_str();
        if !sys.run.has(m) {
            let packages = match self.manager {
                Manager::Npm => "nodejs-npm on Fedora, npm on Arch",
                Manager::Pnpm => "pnpm on Arch",
            };
            return Ok(Precheck::Blocked {
                reason: format!("{m} is missing"),
                hint: Some(format!("install it ({packages}) and run again")),
            });
        }
        Ok(Precheck::Ready)
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        let prefix = prefix_loc(self.prefix.as_ref())?;
        let verb = match self.manager {
            Manager::Npm => "install",
            Manager::Pnpm => {
                // pnpm refuses a --dir that does not exist.
                sys.fs.create_dir_all(&prefix, 0o755)?;
                "add"
            }
        };
        sys.run.check(
            &self
                .manager
                .command(verb, sys.fs.abs(&prefix))
                .args(&self.packages)
                .stdin(Stdin::Null)
                .output(Output::Inherit),
        )?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if let Some(p) = self.missing(sys)?.first() {
            let (m, dir) = (self.manager.as_str(), self.manager.modules());
            bail!("{p} is not under {}/{dir} after {m} install", prefix_text(self.prefix.as_ref()));
        }
        Ok(())
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        Ok(())
    }
}

/// A repository URL as git reports it, to compare with the recipe's.
fn same_url(a: &str, b: &str) -> bool {
    let norm = |u: &str| u.trim().trim_end_matches('/').trim_end_matches(".git").to_owned();
    norm(a) == norm(b)
}

fn git(sys: &Sys, dir: &Loc) -> Cmd {
    Cmd::new("git").args(["-c", "core.hooksPath=/dev/null", "-C"]).arg(sys.fs.abs(dir))
}

/// A shallow `git clone` of `url` into `dest`, which is absent or empty.
/// Undone by removing what it made.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct CloneInto {
    pub url: String,
    pub dest: Loc,
}

impl Action for CloneInto {
    fn describe(&self, sys: &Sys) -> String {
        format!("clone {} into {}", self.url, sys.show(&self.dest))
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        let Some(meta) = sys.fs.lstat(&self.dest)? else { return Ok(Precheck::Ready) };
        let dest = sys.show(&self.dest);
        if meta.kind != Kind::Dir {
            return Ok(Precheck::blocked(format!("{dest} exists and is not a directory")));
        }
        if sys.fs.exists(&self.dest.join(".git")?)? {
            let out = sys.run.run(&git(sys, &self.dest).args(["remote", "get-url", "origin"]))?;
            return Ok(if out.ok() && same_url(&out.stdout_str(), &self.url) {
                Precheck::AlreadyDone
            } else {
                Precheck::Blocked {
                    reason: format!("{dest} is a clone of something other than {}", self.url),
                    hint: Some("move it aside, or change dest in the module".to_owned()),
                }
            });
        }
        Ok(if sys.fs.list(&self.dest)?.is_empty() {
            Precheck::Ready
        } else {
            Precheck::Blocked {
                reason: format!("{dest} exists and is not a clone of {}", self.url),
                hint: Some("move it aside, or change dest in the module".to_owned()),
            }
        })
    }

    fn prepare(&self, sys: &Sys, _: &Stash) -> Result<Undo> {
        let prev = if sys.fs.lstat(&self.dest)?.is_some() { Prev::Dir } else { Prev::Absent };
        let made = if prev == Prev::Absent { missing_dirs(sys, &self.dest)? } else { Vec::new() };
        Ok(Undo::Path { prev, made })
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.run.check(
            &Cmd::new("git")
                .args(["-c", "core.hooksPath=/dev/null", "clone", "--quiet", "--depth", "1", "--", &self.url])
                .arg(sys.fs.abs(&self.dest))
                .stdin(Stdin::Null)
                .output(Output::Inherit),
        )?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if !sys.fs.exists(&self.dest.join(".git")?)? {
            bail!("{} is not a clone after git clone", sys.show(&self.dest));
        }
        Ok(())
    }

    fn revert(&self, sys: &Sys, undo: &Undo) -> Result<()> {
        let Undo::Path { prev, made } = undo else { return Ok(()) };
        if sys.fs.lstat(&self.dest)?.is_some() {
            if *prev == Prev::Absent {
                sys.fs.remove_tree(&self.dest)?;
            } else if sys.fs.exists(&self.dest.join(".git")?)? {
                // It was an empty directory: put it back that way.
                for name in sys.fs.list(&self.dest)? {
                    sys.fs.remove_tree(&self.dest.join(&name)?)?;
                }
            }
        }
        remove_made(sys, made)
    }
}

/// `npm update --global --prefix <prefix>`, or `pnpm update --latest --dir
/// <prefix>`, for the packages that are installed; skipped when none is.
/// Not undone, like the install.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct NpmUpdate {
    pub packages: Vec<String>,
    #[serde(default)]
    pub prefix: Option<Loc>,
    #[serde(default)]
    pub manager: Manager,
}

impl NpmUpdate {
    fn installed(&self, sys: &Sys) -> Result<Vec<&String>> {
        let mut out = Vec::new();
        for p in &self.packages {
            if sys.fs.lstat(&module_dir(self.manager, self.prefix.as_ref(), p)?)?.is_some() {
                out.push(p);
            }
        }
        Ok(out)
    }
}

impl Action for NpmUpdate {
    fn describe(&self, _: &Sys) -> String {
        let m = self.manager.as_str();
        format!("update with {m} in {}: {}", prefix_text(self.prefix.as_ref()), self.packages.join(" "))
    }

    fn reversibility(&self) -> Reversibility {
        Reversibility::Snapshot
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        if self.installed(sys)?.is_empty() {
            return Ok(Precheck::AlreadyDone);
        }
        let m = self.manager.as_str();
        if !sys.run.has(m) {
            return Ok(Precheck::blocked(format!("{m} is missing")));
        }
        Ok(Precheck::Ready)
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        let prefix = sys.fs.abs(&prefix_loc(self.prefix.as_ref())?);
        let present = self.installed(sys)?;
        let mut cmd = self.manager.command("update", prefix);
        // pnpm keeps a dependency within the range package.json saved; the
        // latest release is what npm's global update gives.
        if self.manager == Manager::Pnpm {
            cmd = cmd.arg("--latest");
        }
        sys.run.check(&cmd.args(present).stdin(Stdin::Null).output(Output::Inherit))?;
        Ok(None)
    }

    fn verify(&self, _: &Sys) -> Result<()> {
        Ok(())
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        Ok(())
    }
}

/// `git pull --ff-only` in a clone [`CloneInto`] made; skipped when `dest` is
/// not a clone. Not undone: a fast-forward loses nothing.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct PullIn {
    pub dest: Loc,
}

impl Action for PullIn {
    fn describe(&self, sys: &Sys) -> String {
        format!("fast-forward the clone at {}", sys.show(&self.dest))
    }

    fn reversibility(&self) -> Reversibility {
        Reversibility::Snapshot
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        if !sys.fs.exists(&self.dest.join(".git")?)? {
            return Ok(Precheck::AlreadyDone);
        }
        if !sys.run.has("git") {
            return Ok(Precheck::blocked("git is missing"));
        }
        Ok(Precheck::Ready)
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.run.check(
            &git(sys, &self.dest).args(["pull", "--ff-only", "--quiet"]).stdin(Stdin::Null).output(Output::Inherit),
        )?;
        Ok(None)
    }

    fn verify(&self, _: &Sys) -> Result<()> {
        Ok(())
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        Ok(())
    }
}

/// One `[section]` of a `.repo` file.
#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Section {
    pub id: String,
    pub baseurls: Vec<String>,
    pub gpgkeys: Vec<String>,
}

/// The sections of a `.repo` file with their `baseurl` and `gpgkey` values
/// (several per key are allowed, separated by whitespace or continuation
/// lines). Trailing slashes are dropped from base URLs so two spellings of
/// one repository compare equal.
pub fn parse_repo(text: &str) -> Vec<Section> {
    let mut out: Vec<Section> = Vec::new();
    let mut key = String::new();
    for line in text.lines() {
        let t = line.trim();
        if t.is_empty() || t.starts_with('#') || t.starts_with(';') {
            continue;
        }
        if let Some(id) = t.strip_prefix('[').and_then(|r| r.strip_suffix(']')) {
            out.push(Section { id: id.trim().to_owned(), ..Section::default() });
            key.clear();
            continue;
        }
        let Some(cur) = out.last_mut() else { continue };
        let values = if line.starts_with([' ', '\t']) && !key.is_empty() {
            t
        } else if let Some((k, v)) = t.split_once('=') {
            key = k.trim().to_ascii_lowercase();
            v
        } else {
            continue;
        };
        match key.as_str() {
            "baseurl" => cur.baseurls.extend(values.split_whitespace().map(|u| u.trim_end_matches('/').to_owned())),
            "gpgkey" => cur.gpgkeys.extend(values.split_whitespace().map(str::to_owned)),
            _ => {}
        }
    }
    out
}

/// The installed repository, if any, that has the id or a base URL of one
/// of `wanted`: adding the file again would duplicate it.
pub fn installed_repo(sys: &Sys, wanted: &[Section]) -> Result<Option<String>> {
    let dir = Loc::new(Root::Etc, "yum.repos.d")?;
    for name in sys.fs.list(&dir)?.iter().filter(|n| n.strip_suffix(".repo").is_some()) {
        let Some(text) = sys.fs.read_string(&dir.join(name)?)? else { continue };
        for have in parse_repo(&text) {
            for want in wanted {
                if have.id == want.id {
                    return Ok(Some(format!("{name} has [{}]", have.id)));
                }
                if let Some(b) = want.baseurls.iter().find(|b| have.baseurls.contains(b)) {
                    return Ok(Some(format!("{name} has [{}] at {b}", have.id)));
                }
            }
        }
    }
    Ok(None)
}

/// `sudo dnf config-manager addrepo --from-repofile=<url>`, skipped when the
/// repository (by section id or `baseurl`) is already configured. Not undone:
/// a snapshot is the way back.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct AddRepo {
    pub url: String,
    pub sections: Vec<Section>,
}

impl Action for AddRepo {
    fn describe(&self, _: &Sys) -> String {
        format!("add the dnf repository {}", self.url)
    }

    fn reversibility(&self) -> Reversibility {
        Reversibility::Snapshot
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        if installed_repo(sys, &self.sections)?.is_some() {
            return Ok(Precheck::AlreadyDone);
        }
        if !sys.run.has("dnf") {
            return Ok(Precheck::blocked("dnf is missing; repository recipes are Fedora-only"));
        }
        Ok(Precheck::Ready)
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        sys.run.check(
            &Cmd::new("dnf")
                .args(["config-manager", "addrepo"])
                .arg(format!("--from-repofile={}", self.url))
                .privileged()
                .stdin(Stdin::Inherit)
                .output(Output::Inherit),
        )?;
        Ok(None)
    }

    fn verify(&self, sys: &Sys) -> Result<()> {
        if installed_repo(sys, &self.sections)?.is_none() {
            bail!("no repository from {} is configured after dnf config-manager addrepo", self.url);
        }
        Ok(())
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Sandbox;

    const LIBREWOLF: &str = "[librewolf]\nname=LibreWolf\nbaseurl=https://repo.librewolf.net\ngpgcheck=1\n\
        gpgkey=https://repo.librewolf.net/pubkey.gpg\nenabled=1\n";

    #[test]
    fn parses_ids_baseurls_and_keys() {
        let text =
            "# c\n[a]\nbaseurl = https://x/y/ https://z\n  https://w/\ngpgkey=https://k\nenabled=1\n[b]\nname=B\n";
        let s = parse_repo(text);
        assert_eq!(s.len(), 2);
        assert_eq!(s[0].baseurls, ["https://x/y", "https://z", "https://w"]);
        assert_eq!(s[0].gpgkeys, ["https://k"]);
        assert_eq!(s[1].id, "b");
        assert!(s[1].baseurls.is_empty());
    }

    #[test]
    fn a_repo_is_known_by_id_or_baseurl() {
        let s = Sandbox::new();
        let want = parse_repo(LIBREWOLF);
        assert_eq!(installed_repo(&s.sys, &want).unwrap(), None);
        s.put(&s.etc().join("yum.repos.d/other.repo"), "[mine]\nbaseurl=https://repo.librewolf.net/\n");
        assert!(installed_repo(&s.sys, &want).unwrap().is_some());
        s.remove(&s.etc().join("yum.repos.d/other.repo"));
        s.put(&s.etc().join("yum.repos.d/lw.repo"), "[librewolf]\nbaseurl=https://elsewhere\n");
        assert!(installed_repo(&s.sys, &want).unwrap().is_some());
        let op = AddRepo { url: "https://repo.librewolf.net/librewolf.repo".into(), sections: want };
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
    }

    #[test]
    fn adding_a_repo_runs_dnf() {
        let s = Sandbox::new();
        let op = AddRepo { url: "https://r/x.repo".into(), sections: parse_repo(LIBREWOLF) };
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::Ready);
        op.apply(&s.sys, &Undo::Nothing).unwrap();
        assert_eq!(s.commands(), ["sudo dnf config-manager addrepo --from-repofile=https://r/x.repo"]);
    }

    #[test]
    fn npm_is_skipped_when_every_package_is_there() {
        let s = Sandbox::new();
        let op =
            NpmInstall { packages: vec!["pyright".into(), "@scope/tool".into()], prefix: None, manager: Manager::Npm };
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::Ready);
        s.put(&s.home().join(".local/lib/node_modules/pyright/package.json"), "{}");
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::Ready);
        s.put(&s.home().join(".local/lib/node_modules/@scope/tool/package.json"), "{}");
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        s.missing(&["npm"]);
        s.remove(&s.home().join(".local/lib/node_modules/pyright"));
        assert!(matches!(op.precheck(&s.sys).unwrap(), Precheck::Blocked { .. }));
    }

    #[test]
    fn npm_installs_under_local() {
        let s = Sandbox::new();
        let op = NpmInstall { packages: vec!["pyright".into()], prefix: None, manager: Manager::Npm };
        op.apply(&s.sys, &Undo::Nothing).unwrap();
        let want = format!("npm install --global --prefix {}/.local pyright", s.home().display());
        assert_eq!(s.commands(), [want]);
    }

    #[test]
    fn npm_uses_a_custom_prefix() {
        let s = Sandbox::new();
        let prefix = Some(Loc::new(Root::Home, ".local/share/pi").unwrap());
        let op = NpmInstall { packages: vec!["pyright".into()], prefix: prefix.clone(), manager: Manager::Npm };
        assert_eq!(op.describe(&s.sys), "install with npm into ~/.local/share/pi: pyright");
        s.put(&s.home().join(".local/lib/node_modules/pyright/package.json"), "{}");
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::Ready);
        s.put(&s.home().join(".local/share/pi/lib/node_modules/pyright/package.json"), "{}");
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        s.remove(&s.home().join(".local/share/pi/lib/node_modules/pyright"));
        op.apply(&s.sys, &Undo::Nothing).unwrap();
        let home = s.home().display();
        assert_eq!(s.commands(), [format!("npm install --global --prefix {home}/.local/share/pi pyright")]);
    }

    #[test]
    fn an_older_journal_entry_means_local() {
        let op: NpmInstall = serde_json::from_str(r#"{"packages":["pyright"]}"#).unwrap();
        assert_eq!(op.prefix, None);
        assert_eq!(op.manager, Manager::Npm);
    }

    #[test]
    fn pnpm_installs_into_its_own_project() {
        let s = Sandbox::new();
        let prefix = Some(Loc::new(Root::Home, ".local/share/oc").unwrap());
        let op = NpmInstall { packages: vec!["@scope/web".into()], prefix, manager: Manager::Pnpm };
        assert_eq!(op.describe(&s.sys), "install with pnpm into ~/.local/share/oc: @scope/web");
        s.put(&s.home().join(".local/share/oc/lib/node_modules/@scope/web/package.json"), "{}");
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::Ready);
        op.apply(&s.sys, &Undo::Nothing).unwrap();
        let home = s.home().display();
        assert_eq!(
            s.commands(),
            [format!("pnpm add --config.strict-dep-builds=false --dir {home}/.local/share/oc @scope/web")]
        );
        assert!(op.verify(&s.sys).is_err());
        s.put(&s.home().join(".local/share/oc/node_modules/@scope/web/package.json"), "{}");
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        op.verify(&s.sys).unwrap();
    }

    #[test]
    fn pnpm_creates_the_project_directory() {
        let s = Sandbox::new();
        let prefix = Some(Loc::new(Root::Home, ".local/share/oc").unwrap());
        let op = NpmInstall { packages: vec!["tool".into()], prefix, manager: Manager::Pnpm };
        op.apply(&s.sys, &Undo::Nothing).unwrap();
        assert!(s.home().join(".local/share/oc").is_dir());
    }

    #[test]
    fn pnpm_missing_blocks() {
        let s = Sandbox::new();
        let op = NpmInstall { packages: vec!["tool".into()], prefix: None, manager: Manager::Pnpm };
        s.missing(&["pnpm"]);
        let Precheck::Blocked { reason, .. } = op.precheck(&s.sys).unwrap() else { panic!() };
        assert_eq!(reason, "pnpm is missing");
    }

    #[test]
    fn pnpm_update_takes_the_latest() {
        let s = Sandbox::new();
        let op = NpmUpdate { packages: vec!["tool".into(), "other".into()], prefix: None, manager: Manager::Pnpm };
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        s.put(&s.home().join(".local/node_modules/tool/package.json"), "{}");
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::Ready);
        op.apply(&s.sys, &Undo::Nothing).unwrap();
        let home = s.home().display();
        assert_eq!(
            s.commands(),
            [format!("pnpm update --config.strict-dep-builds=false --dir {home}/.local --latest tool")]
        );
    }

    #[test]
    fn git_clone_prechecks() {
        let s = Sandbox::new();
        let dest = Loc::new(Root::Home, ".local/share/zc").unwrap();
        let op = CloneInto { url: "https://h/zc.git".into(), dest: dest.clone() };
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::Ready);
        s.put(&s.home().join(".local/share/zc/other"), "x");
        assert!(matches!(op.precheck(&s.sys).unwrap(), Precheck::Blocked { .. }));
        s.put(&s.home().join(".local/share/zc/.git/HEAD"), "ref: x\n");
        s.fake.once("git", crate::sys::proc::FakeRunner::stdout(0, "https://h/zc\n"));
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        s.fake.once("git", crate::sys::proc::FakeRunner::stdout(0, "https://h/other.git\n"));
        assert!(matches!(op.precheck(&s.sys).unwrap(), Precheck::Blocked { .. }));
        s.fake.once("git", crate::sys::proc::FakeRunner::fail(128, "no remote"));
        assert!(matches!(op.precheck(&s.sys).unwrap(), Precheck::Blocked { .. }));
    }

    #[test]
    fn npm_update_touches_only_what_is_installed() {
        let s = Sandbox::new();
        let op = NpmUpdate { packages: vec!["pyright".into(), "other".into()], prefix: None, manager: Manager::Npm };
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        s.put(&s.home().join(".local/lib/node_modules/pyright/package.json"), "{}");
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::Ready);
        op.apply(&s.sys, &Undo::Nothing).unwrap();
        let want = format!("npm update --global --prefix {}/.local pyright", s.home().display());
        assert_eq!(s.commands(), [want]);
    }

    #[test]
    fn pull_is_a_fast_forward_in_a_clone() {
        let s = Sandbox::new();
        let dest = Loc::new(Root::Home, "zc").unwrap();
        let op = PullIn { dest };
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::AlreadyDone);
        s.put(&s.home().join("zc/.git/HEAD"), "ref: x\n");
        assert_eq!(op.precheck(&s.sys).unwrap(), Precheck::Ready);
        op.apply(&s.sys, &Undo::Nothing).unwrap();
        assert_eq!(
            s.commands(),
            [format!("git -c core.hooksPath=/dev/null -C {}/zc pull --ff-only --quiet", s.home().display())]
        );
    }

    #[test]
    fn git_clone_is_shallow() {
        let s = Sandbox::new();
        let dest = Loc::new(Root::Home, "zc").unwrap();
        let op = CloneInto { url: "https://h/zc.git".into(), dest };
        op.apply(&s.sys, &Undo::Nothing).unwrap();
        assert_eq!(
            s.commands(),
            [format!(
                "git -c core.hooksPath=/dev/null clone --quiet --depth 1 -- https://h/zc.git {}/zc",
                s.home().display()
            )]
        );
    }
}
