//! Modules: the unit `othala` links, installs and themes (`modules/<layer>/<name>/`).
//!
//! A module is a directory with a `module.json` manifest, an optional `home/`
//! linked into `$HOME` and an optional `emit/` of emitters. Its layer is the
//! directory it sits in and decides where it can run; its name is its id
//! across layers.

use std::collections::BTreeMap;

use anyhow::{Context, Result, bail};
use serde::Deserialize;
use serde_json::Value;

use crate::error::hinted;
use crate::names::{EmitterName, ModuleName};
use crate::pkg::{Package, check_package};
use crate::platform::{self, Distro};
use crate::recipe;
use crate::release;
use crate::sys::{Kind, Loc, Root, Sys};
use crate::theme::local_toml::LocalToml;
use crate::txn::ops::recipe::Manager;

/// Where a module sits, and so which machines it can run on.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Layer {
    System,
    Desktop,
    Tools,
}

impl Layer {
    pub const ALL: [Self; 3] = [Self::System, Self::Desktop, Self::Tools];

    pub fn as_str(self) -> &'static str {
        match self {
            Self::System => "system",
            Self::Desktop => "desktop",
            Self::Tools => "tools",
        }
    }

    fn parse(dir: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|l| l.as_str() == dir)
    }

    /// Whether this machine can run the layer's modules: `system` and
    /// `desktop` are Arch only, `tools` runs on Arch and Fedora.
    pub fn runs_here(self, sys: &Sys) -> bool {
        match (self, platform::distro(sys)) {
            (_, None) => false,
            (Self::System | Self::Desktop, Some(d)) => d == Distro::Arch,
            (Self::Tools, Some(_)) => true,
        }
    }
}

/// `module.json`.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Manifest {
    pub label: String,
    pub description: String,
    #[serde(default)]
    pub requires: Vec<ModuleName>,
    #[serde(default)]
    pub install: Vec<Recipe>,
    #[serde(default)]
    pub emit: Vec<EmitterName>,
    #[serde(default)]
    pub service: Option<String>,
}

/// One way a module puts software on the machine.
#[derive(Clone, Debug, Deserialize)]
// Recipes are read once into a short list; boxing `Release` would only add a deref.
#[allow(clippy::large_enum_variant)]
#[serde(tag = "kind", rename_all = "lowercase", deny_unknown_fields)]
pub enum Recipe {
    /// Distribution packages, per distribution. Applies where it lists any.
    ///
    /// Every other kind takes an optional `distros`: absent, it applies
    /// everywhere.
    Pkg {
        #[serde(default)]
        arch: Vec<Package>,
        #[serde(default)]
        fedora: Vec<Package>,
    },
    /// Node packages, installed under `prefix` (under `~/`, default
    /// `~/.local`) by `manager`: npm's global packages, or a pnpm project.
    Npm {
        packages: Vec<String>,
        #[serde(default)]
        prefix: Option<String>,
        #[serde(default)]
        manager: Manager,
        #[serde(default)]
        distros: Vec<Distro>,
    },
    /// A shallow git clone of `url` at `dest` (under `~/`).
    ///
    /// `links` maps a path under `~/` to a file in the clone, relative to
    /// `dest`; `link` places them as it places the module's `home/`.
    Git {
        url: String,
        dest: String,
        #[serde(default)]
        links: BTreeMap<String, String>,
        #[serde(default)]
        distros: Vec<Distro>,
    },
    /// A dnf repository, from the https URL of its `.repo` file. Fedora only.
    Repo { fedora: String },
    /// A binary, a bare `.gz` of one binary, or an archive downloaded from its
    /// publisher and checked before it is placed.
    ///
    /// The asset is named by `url` or, for a GitHub `version`, by `asset`,
    /// a name looked up in the release. Both are templates over `{version}`
    /// (the tag without a leading `v`), `{tag}` and `{platform}`; `platforms`
    /// maps `uname -m` to the publisher's name for it. `dest` sits under `~/`
    /// and its last component contains `{version}`: it is the directory an
    /// archive unpacks into, or the file a plain download or a `.gz` (not
    /// `.tar.gz`) is placed at; a `.gz` is decompressed to that file, and its
    /// checksum is the `.gz`'s.
    ///
    /// `links` maps a path under `~/` to what it points at, a path starting
    /// with `{dir}`: `{dir}` is `dest` (the placed file, for a plain
    /// download or `.gz`) and `{dir}/bin/tool` a path inside the unpacked
    /// archive.
    /// When a newer version has been linked, the version `links` pointed at
    /// before is removed.
    Release {
        version: Version,
        #[serde(default)]
        url: Option<String>,
        #[serde(default)]
        asset: Option<String>,
        platforms: BTreeMap<String, String>,
        dest: String,
        links: BTreeMap<String, String>,
        #[serde(default)]
        verify: Option<Verify>,
        #[serde(default)]
        distros: Vec<Distro>,
    },
}

impl Recipe {
    /// Whether this recipe is for `distro`.
    pub fn applies(&self, distro: Distro) -> bool {
        let listed = |d: &[Distro]| d.is_empty() || d.contains(&distro);
        match self {
            Self::Pkg { arch, fedora } => !match distro {
                Distro::Arch => arch,
                Distro::Fedora => fedora,
            }
            .is_empty(),
            Self::Npm { distros, .. } | Self::Git { distros, .. } | Self::Release { distros, .. } => listed(distros),
            Self::Repo { .. } => distro == Distro::Fedora,
        }
    }
}

/// Where a `release` finds its latest version.
///
/// In JSON: an https URL whose body is the version, or `{"github": "owner/repo"}`.
#[derive(Clone, Debug, Deserialize)]
#[serde(untagged, deny_unknown_fields)]
pub enum Version {
    Url(String),
    Github { github: String },
}

/// Where a `release` gets the sha256 its download must have.
///
/// In JSON: `{"manifest": {...}}` or `{"checksums": "<url>"}`. Without
/// `verify`, a GitHub asset's own `digest` is used when the release has one,
/// else the download is unverified, which is printed.
#[derive(Clone, Debug, Deserialize)]
#[serde(rename_all = "lowercase", deny_unknown_fields)]
pub enum Verify {
    /// A detached gpg signature over a manifest that lists the binary's sha256.
    Manifest(ManifestCheck),
    /// A checksum file published with the release: `SHA256SUMS`-style lines
    /// (`<hex>  [*]<name>`), or a file holding one bare digest. A template
    /// over `{version}`, `{tag}` and `{platform}`.
    Checksums(String),
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManifestCheck {
    /// The manifest, a JSON file.
    pub url: String,
    /// Its detached signature.
    pub signature: String,
    /// The public key, armored.
    pub key: String,
    /// The key's full fingerprint, 40 hex digits: what the key and the
    /// signature must both be.
    pub fingerprint: String,
    /// Dotted path in the manifest to this platform's sha256.
    pub checksum: String,
}

impl Verify {
    pub fn method(&self) -> &'static str {
        match self {
            Self::Manifest(_) => "signed manifest",
            Self::Checksums(_) => "checksum file",
        }
    }

    pub fn fingerprint(&self) -> Option<&str> {
        match self {
            Self::Manifest(m) => Some(&m.fingerprint),
            Self::Checksums(_) => None,
        }
    }
}

#[derive(Debug)]
pub struct Module {
    pub name: ModuleName,
    pub layer: Layer,
    pub dir: Loc,
    pub manifest: Manifest,
}

impl Module {
    /// The directory linked into `$HOME`.
    pub fn home(&self) -> Result<Loc> {
        Ok(self.dir.join("home")?)
    }

    /// The files merged into `$HOME`: JSON, or `KConfig` for any other name.
    pub fn merge_dir(&self) -> Result<Loc> {
        Ok(self.dir.join("merge")?)
    }

    /// The directory of this module's emitters.
    pub fn emit_dir(&self) -> Result<Loc> {
        Ok(self.dir.join("emit")?)
    }

    /// The packages of the first `pkg` recipe that lists any for `distro`.
    pub fn packages(&self, distro: Distro) -> Vec<Package> {
        self.manifest
            .install
            .iter()
            .filter_map(|r| match r {
                Recipe::Pkg { arch, fedora } => Some(match distro {
                    Distro::Arch => arch,
                    Distro::Fedora => fedora,
                }),
                _ => None,
            })
            .find(|p| !p.is_empty())
            .cloned()
            .unwrap_or_default()
    }

    /// Whether the module runs on this machine: its layer does, and it has
    /// either no recipes or one that applies to this distribution.
    pub fn runs_here(&self, sys: &Sys) -> bool {
        let Some(distro) = platform::distro(sys) else { return false };
        self.layer.runs_here(sys)
            && (self.manifest.install.is_empty() || self.manifest.install.iter().any(|r| r.applies(distro)))
    }
}

fn load(sys: &Sys, name: ModuleName, layer: Layer, dir: Loc) -> Result<Module> {
    let file = dir.join("module.json")?;
    let text = sys.fs.read_string(&file)?.with_context(|| format!("{} is missing", sys.show(&file)))?;
    let manifest: Manifest =
        serde_json::from_str(&text).with_context(|| format!("{} is not a module manifest", sys.show(&file)))?;
    for recipe in &manifest.install {
        match recipe {
            Recipe::Pkg { arch, fedora } => {
                for p in arch.iter().chain(fedora) {
                    check_package(p.name()).with_context(|| format!("in {}", sys.show(&file)))?;
                }
                if fedora.iter().any(Package::aur) {
                    bail!("{}: fedora packages cannot be aur", sys.show(&file));
                }
            }
            Recipe::Release { .. } => release::validate(recipe).with_context(|| format!("in {}", sys.show(&file)))?,
            Recipe::Npm { .. } | Recipe::Git { .. } | Recipe::Repo { .. } => {
                recipe::validate(recipe).with_context(|| format!("in {}", sys.show(&file)))?;
            }
        }
    }
    Ok(Module { name, layer, dir, manifest })
}

/// Every module, sorted by name.
pub fn all(sys: &Sys) -> Result<Vec<Module>> {
    let root = Loc::new(Root::Repo, "modules")?;
    let mut out: Vec<Module> = Vec::new();
    for l in sys.fs.list(&root)? {
        let dir = root.join(&l)?;
        if !sys.fs.lstat(&dir)?.is_some_and(|m| m.kind == Kind::Dir) {
            continue;
        }
        let Some(layer) = Layer::parse(&l) else {
            let known: Vec<_> = Layer::ALL.iter().map(|l| l.as_str()).collect();
            return Err(hinted(
                format!("{} is not a module layer", sys.show(&dir)),
                format!("layers: {}", known.join(" ")),
            ));
        };
        for n in sys.fs.list(&dir)? {
            let mdir = dir.join(&n)?;
            if !sys.fs.exists(&mdir.join("module.json")?)? {
                continue;
            }
            let name = ModuleName::try_from(n.as_str()).with_context(|| sys.show(&mdir))?;
            if let Some(prev) = out.iter().find(|m| m.name == name) {
                bail!("module {name} is in both {} and {}", sys.show(&prev.dir), sys.show(&mdir));
            }
            out.push(load(sys, name, layer, mdir)?);
        }
    }
    out.sort_by(|a, b| a.name.cmp(&b.name));
    Ok(out)
}

/// One module by name.
pub fn find<'a>(all: &'a [Module], name: &ModuleName) -> Result<&'a Module> {
    all.iter().find(|m| &m.name == name).ok_or_else(|| {
        let known: Vec<_> = all.iter().map(|m| m.name.as_str()).collect();
        hinted(format!("no module named {name}"), format!("modules: {}", known.join(" ")))
    })
}

/// `names` and everything they require, transitively, each module after the
/// ones it requires.
pub fn closure(all: &[Module], names: &[ModuleName]) -> Result<Vec<ModuleName>> {
    fn visit(all: &[Module], name: &ModuleName, stack: &mut Vec<ModuleName>, done: &mut Vec<ModuleName>) -> Result<()> {
        if done.contains(name) {
            return Ok(());
        }
        if let Some(at) = stack.iter().position(|n| n == name) {
            let cycle: Vec<_> = stack[at..].iter().chain([name]).map(ModuleName::as_str).collect();
            bail!("modules require each other in a cycle: {}", cycle.join(" -> "));
        }
        let module = find(all, name)?;
        stack.push(name.clone());
        for r in &module.manifest.requires {
            visit(all, r, stack, done)?;
        }
        stack.pop();
        done.push(name.clone());
        Ok(())
    }

    let mut done = Vec::new();
    for n in names {
        visit(all, n, &mut Vec::new(), &mut done)?;
    }
    Ok(done)
}

/// Modules split or renamed in the config repo, with what replaces each. A
/// `local.toml` that still lists the old name keeps working: see [`renamed`].
/// A module with no successor was removed.
pub const RENAMED: &[(&str, &[&str])] = &[
    ("agents", &["claude"]),
    ("agents-common", &["claude"]),
    ("opencode", &[]),
    ("hyprland", &["plasma"]),
    ("shell", &[]),
    ("pi", &["agents"]),
];

/// `names` with each one the checkout no longer has but [`RENAMED`] knows
/// replaced by the successors the checkout has. Any other name stays, for
/// [`enabled`] to skip.
pub fn renamed(all: &[Module], names: &[ModuleName]) -> Vec<ModuleName> {
    let mut out: Vec<ModuleName> = Vec::new();
    for n in names {
        let successors = RENAMED.iter().find(|(old, _)| *old == n.as_str() && all.iter().all(|m| &m.name != n));
        let mapped: Vec<ModuleName> = match successors {
            Some((_, new)) => {
                new.iter().filter_map(|s| all.iter().find(|m| m.name.as_str() == *s)).map(|m| m.name.clone()).collect()
            }
            None => vec![n.clone()],
        };
        for m in mapped {
            if !out.contains(&m) {
                out.push(m);
            }
        }
    }
    out
}

/// `[modules] enabled` of `local.toml` as written, if the file has the list.
pub fn listed(local: &LocalToml) -> Result<Option<Vec<ModuleName>>> {
    let Some(item) = local.doc.get("modules").and_then(|m| m.get("enabled")) else { return Ok(None) };
    let arr = item.as_array().context("[modules] enabled in local.toml is not a list")?;
    arr.iter()
        .map(|v| {
            let s = v.as_str().context("[modules] enabled in local.toml holds a non-string")?;
            Ok(ModuleName::try_from(s)?)
        })
        .collect::<Result<_>>()
        .map(Some)
}

/// The modules this machine uses: `[modules] enabled` of `local.toml`
/// (renamed modules mapped, a name the checkout lacks skipped with a
/// warning), or every module whose layer runs here when the file has none,
/// plus what they require.
pub fn enabled(sys: &Sys, all: &[Module]) -> Result<Vec<ModuleName>> {
    let names = match listed(&LocalToml::read(sys)?)? {
        Some(names) => {
            let mut names = renamed(all, &names);
            names.retain(|n| {
                let known = all.iter().any(|m| &m.name == n);
                if !known {
                    tracing::warn!("skipping module {n}: the checkout has no such module");
                }
                known
            });
            names
        }
        None => all.iter().filter(|m| m.runs_here(sys)).map(|m| m.name.clone()).collect(),
    };
    closure(all, &names)
}

/// `local.toml` with `[modules] enabled` set to `names`; the rest of the
/// file, comments included, stays as it is.
pub fn set_enabled(local: &LocalToml, names: &[ModuleName]) -> Result<String> {
    let mut local = LocalToml { doc: local.doc.clone(), exists: local.exists };
    let list = Value::Array(names.iter().map(|n| Value::from(n.as_str())).collect());
    local.set_path(&["modules", "enabled"], &list)?;
    Ok(local.render())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Sandbox;

    fn put(s: &Sandbox, layer: &str, name: &str, body: &str) {
        s.put(&s.repo().join("modules").join(layer).join(name).join("module.json"), body);
    }

    fn simple(s: &Sandbox, layer: &str, name: &str, requires: &[&str]) {
        let req = requires.iter().map(|r| format!("\"{r}\"")).collect::<Vec<_>>().join(",");
        put(s, layer, name, &format!(r#"{{"label":"{name}","description":"d","requires":[{req}]}}"#));
    }

    fn names(v: &[ModuleName]) -> Vec<&str> {
        v.iter().map(ModuleName::as_str).collect()
    }

    fn mn(s: &str) -> ModuleName {
        s.parse().unwrap()
    }

    #[test]
    fn discovers_modules_sorted_with_their_layer() {
        let s = Sandbox::new();
        put(
            &s,
            "tools",
            "nvim",
            r#"{"label":"Editor","description":"d","requires":["theme"],"emit":["nvim"],"service":"x.service",
                "install":[{"kind":"pkg","arch":["neovim",{"name":"qs","aur":true}]}]}"#,
        );
        simple(&s, "desktop", "plasma", &[]);
        simple(&s, "tools", "theme", &[]);
        s.put(&s.repo().join("modules/tools/stray/notes.txt"), "no manifest");
        let all = all(&s.sys).unwrap();
        let found: Vec<_> = all.iter().map(|m| m.name.as_str()).collect();
        assert_eq!(found, ["nvim", "plasma", "theme"]);
        let nvim = find(&all, &mn("nvim")).unwrap();
        assert_eq!(nvim.layer, Layer::Tools);
        assert_eq!(nvim.manifest.emit[0].as_str(), "nvim");
        assert_eq!(nvim.manifest.service.as_deref(), Some("x.service"));
        assert_eq!(nvim.packages(Distro::Arch).iter().map(Package::name).collect::<Vec<_>>(), ["neovim", "qs"]);
        assert!(nvim.home().unwrap().to_string().ends_with("nvim/home"));
        assert!(nvim.emit_dir().unwrap().to_string().ends_with("nvim/emit"));
        assert!(find(&all, &mn("nope")).unwrap_err().to_string().contains("no module named nope"));
    }

    #[test]
    fn a_bad_manifest_is_an_error() {
        for body in [
            r#"{"label":"x"}"#,
            r#"{"label":"x","description":"d","extra":1}"#,
            r#"{"label":"x","description":"d","install":[{"kind":"pkg","arch":["-bad"]}]}"#,
            r#"{"label":"x","description":"d","install":[{"kind":"nope"}]}"#,
            r#"{"label":"x","description":"d","install":[{"kind":"pkg","fedora":[{"name":"a","aur":true}]}]}"#,
        ] {
            let s = Sandbox::new();
            put(&s, "tools", "a", body);
            assert!(all(&s.sys).is_err(), "{body}");
        }
    }

    #[test]
    fn unknown_layer_is_an_error() {
        let s = Sandbox::new();
        simple(&s, "misc", "a", &[]);
        let err = all(&s.sys).err().unwrap();
        assert!(err.to_string().contains("not a module layer"), "{err}");
    }

    #[test]
    fn same_name_in_two_layers_is_an_error() {
        let s = Sandbox::new();
        simple(&s, "tools", "dup", &[]);
        simple(&s, "system", "dup", &[]);
        let err = all(&s.sys).err().unwrap().to_string();
        assert!(err.contains("dup") && err.contains("system") && err.contains("tools"), "{err}");
    }

    #[test]
    fn closure_adds_requirements_first() {
        let s = Sandbox::new();
        simple(&s, "tools", "a", &["b"]);
        simple(&s, "tools", "b", &["c"]);
        simple(&s, "tools", "c", &[]);
        let all = all(&s.sys).unwrap();
        assert_eq!(names(&closure(&all, &[mn("a"), mn("c")]).unwrap()), ["c", "b", "a"]);
    }

    #[test]
    fn unknown_requirement_names_the_known_modules() {
        let s = Sandbox::new();
        simple(&s, "tools", "a", &["ghost"]);
        let all = all(&s.sys).unwrap();
        let err = closure(&all, &[mn("a")]).unwrap_err();
        assert!(err.to_string().contains("no module named ghost"));
        assert_eq!(crate::error::find_hint(&err).as_deref(), Some("modules: a"));
    }

    #[test]
    fn cycle_is_an_error() {
        let s = Sandbox::new();
        simple(&s, "tools", "a", &["b"]);
        simple(&s, "tools", "b", &["a"]);
        let all = all(&s.sys).unwrap();
        let err = closure(&all, &[mn("a")]).unwrap_err().to_string();
        assert!(err.contains("a -> b -> a"), "{err}");
    }

    #[test]
    fn absent_table_enables_every_runnable_module() {
        let s = Sandbox::new();
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        simple(&s, "tools", "a", &[]);
        simple(&s, "system", "b", &[]);
        let all = all(&s.sys).unwrap();
        assert!(enabled(&s.sys, &all).unwrap().is_empty());
        s.put(&s.etc().join("os-release"), "ID=arch\n");
        assert_eq!(names(&enabled(&s.sys, &all).unwrap()), ["a", "b"]);
        s.put(&s.sys.paths.config.join("local.toml"), "preset = \"x\"\n");
        assert_eq!(names(&enabled(&s.sys, &all).unwrap()), ["a", "b"]);
    }

    #[test]
    fn a_module_runs_where_it_has_packages() {
        let s = Sandbox::new();
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        put(&s, "tools", "arch-only", r#"{"label":"a","description":"d","install":[{"kind":"pkg","arch":["x"]}]}"#);
        put(
            &s,
            "tools",
            "both",
            r#"{"label":"a","description":"d","install":[{"kind":"pkg","arch":["x"],"fedora":["y"]}]}"#,
        );
        simple(&s, "tools", "bare", &[]);
        simple(&s, "system", "sys", &[]);
        let all = all(&s.sys).unwrap();
        let here = |s: &Sandbox| {
            all.iter().filter(|m| m.runs_here(&s.sys)).map(|m| m.name.as_str().to_owned()).collect::<Vec<_>>()
        };
        s.put(&s.etc().join("os-release"), "ID=fedora\n");
        assert_eq!(here(&s), ["bare", "both"]);
        assert_eq!(find(&all, &mn("both")).unwrap().packages(Distro::Fedora)[0].name(), "y");
        s.put(&s.etc().join("os-release"), "ID=arch\n");
        assert_eq!(here(&s), ["arch-only", "bare", "both", "sys"]);
    }

    #[test]
    fn explicit_table_is_closed_under_requires() {
        let s = Sandbox::new();
        simple(&s, "tools", "a", &["b"]);
        simple(&s, "tools", "b", &[]);
        simple(&s, "tools", "c", &[]);
        let all = all(&s.sys).unwrap();
        let local = s.sys.paths.config.join("local.toml");
        s.put(&local, "[modules]\nenabled = [\"a\"]\n");
        assert_eq!(names(&enabled(&s.sys, &all).unwrap()), ["b", "a"]);
        s.put(&local, "[modules]\nenabled = []\n");
        assert!(enabled(&s.sys, &all).unwrap().is_empty());
        s.put(&local, "[modules]\nenabled = [\"ghost\", \"c\"]\n");
        assert_eq!(names(&enabled(&s.sys, &all).unwrap()), ["c"]);
        s.put(&local, "[modules]\nenabled = [\"../x\"]\n");
        assert!(enabled(&s.sys, &all).is_err());
    }

    #[test]
    fn a_renamed_module_reads_as_its_successors() {
        let s = Sandbox::new();
        simple(&s, "tools", "claude", &[]);
        simple(&s, "tools", "zsh", &[]);
        let all = all(&s.sys).unwrap();
        let local = s.sys.paths.config.join("local.toml");
        s.put(&local, "[modules]\nenabled = [\"agents-common\", \"opencode\", \"ghost\", \"zsh\"]\n");
        assert_eq!(names(&enabled(&s.sys, &all).unwrap()), ["claude", "zsh"]);
        // A removed module maps to nothing; an unknown name stays, for enabled to skip.
        let listed = [mn("agents"), mn("agents-common"), mn("opencode"), mn("ghost")];
        assert_eq!(names(&renamed(&all, &listed)), ["claude", "ghost"]);

        // Successors the checkout lacks are dropped.
        let only: Vec<Module> = all.into_iter().filter(|m| m.name.as_str() != "claude").collect();
        assert!(renamed(&only, &[mn("agents")]).is_empty());
    }

    #[test]
    fn pi_reads_as_agents() {
        let s = Sandbox::new();
        simple(&s, "tools", "agents", &[]);
        let all = all(&s.sys).unwrap();
        assert_eq!(names(&renamed(&all, &[mn("pi")])), ["agents"]);
        // With an agents module, an old local.toml's agents stays itself.
        assert_eq!(names(&renamed(&all, &[mn("agents")])), ["agents"]);
    }

    #[test]
    fn a_module_that_exists_is_not_renamed() {
        let s = Sandbox::new();
        simple(&s, "tools", "agents", &[]);
        simple(&s, "tools", "opencode", &[]);
        let all = all(&s.sys).unwrap();
        assert_eq!(names(&renamed(&all, &[mn("agents")])), ["agents"]);
    }

    #[test]
    fn set_enabled_keeps_the_rest_of_the_file() {
        let list = [mn("a"), mn("b")];
        let fresh = set_enabled(&LocalToml::parse("").unwrap(), &list).unwrap();
        assert_eq!(fresh, "\n[modules]\nenabled = [\"a\", \"b\"]\n");
        let text = "# mine\npreset = \"ember\"\n\n[modules]\nenabled = [\"z\"] # old\n\n[input]\nkb_layout = \"fr\"\n";
        let out = set_enabled(&LocalToml::parse(text).unwrap(), &list).unwrap();
        assert_eq!(out, text.replace("[\"z\"]", "[\"a\", \"b\"]"));
    }
}
