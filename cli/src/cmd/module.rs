//! `othala module …`: what this machine uses.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;
use serde_json::json;

use super::link::{stamp, warn_conflicts};
use crate::cli::ModuleCmd;
use crate::context::Ctx;
use crate::emit;
use crate::error::{hinted, user};
use crate::link::{self, StowDir};
use crate::merge;
use crate::module::{self, Layer, Module, Recipe, Version};
use crate::names::{EmitterName, ModuleName};
use crate::pkg::Package;
use crate::platform::{self, Distro};
use crate::sys::Cmd;
use crate::theme::local_toml::{self, LocalToml};
use crate::theme::read_state;
use crate::txn::op::Op;
use crate::txn::ops::fs::WriteFile;
use crate::txn::ops::reload::Reload;

pub fn run(ctx: &Ctx, cmd: Option<ModuleCmd>) -> Result<ExitCode> {
    let _span = tracing::info_span!("module").entered();
    match cmd.unwrap_or(ModuleCmd::List { json: false }) {
        ModuleCmd::List { json } => list(ctx, json),
        ModuleCmd::Show { name } => show(ctx, &name),
        ModuleCmd::Add { names } => add(ctx, &names),
        ModuleCmd::Rm { names } => rm(ctx, &names),
        ModuleCmd::Start { name } => service(ctx, &name, "start"),
        ModuleCmd::Stop { name } => service(ctx, &name, "stop"),
        ModuleCmd::Status { name } => service(ctx, &name, "status"),
        ModuleCmd::Enable { name } => service(ctx, &name, "enable"),
        ModuleCmd::Disable { name } => service(ctx, &name, "disable"),
    }
}

fn list(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let all = module::all(sys)?;
    let on = module::enabled(sys, &all)?;
    let mut out = std::io::stdout().lock();
    if json {
        let rows: Vec<_> = all
            .iter()
            .map(|m| {
                json!({
                    "name": m.name,
                    "layer": m.layer.as_str(),
                    "label": m.manifest.label,
                    "description": m.manifest.description,
                    "enabled": on.contains(&m.name),
                    "runs_here": m.runs_here(sys),
                    "requires": m.manifest.requires,
                })
            })
            .collect();
        writeln!(out, "{}", serde_json::to_string_pretty(&rows)?)?;
        return Ok(ExitCode::SUCCESS);
    }
    let width = all.iter().map(|m| m.name.as_str().len()).max().unwrap_or(0);
    for layer in Layer::ALL {
        let of: Vec<&Module> = all.iter().filter(|m| m.layer == layer).collect();
        if of.is_empty() {
            continue;
        }
        let note = if layer.runs_here(sys) { "" } else { " (does not run on this machine)" };
        writeln!(out, "{}{note}", layer.as_str())?;
        for m in of {
            let mark = if on.contains(&m.name) { '*' } else { ' ' };
            writeln!(out, "  {mark} {:width$}  {}", m.name.as_str(), m.manifest.label)?;
        }
    }
    Ok(ExitCode::SUCCESS)
}

fn show(ctx: &Ctx, name: &ModuleName) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let all = module::all(sys)?;
    let m = module::find(&all, name)?;
    let on = module::enabled(sys, &all)?;
    let mut out = std::io::stdout().lock();
    writeln!(out, "{} ({}): {}", m.name, m.layer.as_str(), m.manifest.label)?;
    writeln!(out, "{}", m.manifest.description)?;
    let state = match (on.contains(&m.name), m.runs_here(sys)) {
        (true, _) => "enabled",
        (false, true) => "not enabled",
        (false, false) => "not enabled; its layer does not run on this machine",
    };
    writeln!(out, "status:    {state}")?;
    let needs: Vec<_> = module::closure(&all, std::slice::from_ref(name))?.into_iter().filter(|n| n != name).collect();
    writeln!(out, "requires:  {}", join(needs.iter().map(ModuleName::as_str)))?;
    writeln!(out, "service:   {}", m.manifest.service.as_deref().unwrap_or("none"))?;
    writeln!(out, "emitters:  {}", join(m.manifest.emit.iter().map(EmitterName::as_str)))?;
    let lines: Vec<String> = platform::distro(sys)
        .map_or_else(Vec::new, |d| m.manifest.install.iter().filter_map(|r| recipe_line(r, d)).collect());
    writeln!(out, "install:   {}", if lines.is_empty() { "none" } else { "" })?;
    for l in lines {
        writeln!(out, "  {l}")?;
    }
    let dir = StowDir::modules(sys, std::slice::from_ref(name))?;
    let mut files = Vec::new();
    for p in dir.packages(sys)? {
        files.extend(dir.tree(sys, &p)?.files);
    }
    writeln!(out, "links:     {}", if files.is_empty() { "none" } else { "" })?;
    files.sort();
    for f in files {
        writeln!(out, "  ~/{f}")?;
    }
    let merged = merge::targets(sys, m)?;
    writeln!(out, "merges:    {}", if merged.is_empty() { "none" } else { "" })?;
    for f in merged {
        writeln!(out, "  ~/{f}")?;
    }
    Ok(ExitCode::SUCCESS)
}

fn join<'a>(it: impl Iterator<Item = &'a str>) -> String {
    let v: Vec<&str> = it.collect();
    if v.is_empty() { "none".into() } else { v.join(" ") }
}

/// How one recipe installs, or `None` when it does not apply on `distro`.
/// The only place that matches on every kind of recipe; `module show` and
/// the `setup` summary print it.
pub(crate) fn recipe_line(r: &Recipe, distro: Distro) -> Option<String> {
    if !r.applies(distro) {
        return None;
    }
    Some(match r {
        Recipe::Pkg { arch, fedora } => match distro {
            Distro::Arch => format!("pkg (pacman): {}", package_list(arch)),
            Distro::Fedora => format!("pkg (dnf): {}", package_list(fedora)),
        },
        Recipe::Npm { packages, prefix, manager, .. } => match prefix {
            Some(p) => format!("{}: {} into {p}", manager.as_str(), packages.join(" ")),
            None => format!("{}: {}", manager.as_str(), packages.join(" ")),
        },
        Recipe::Git { url, dest, .. } => format!("git: {url} into {dest}"),
        Recipe::Repo { fedora } => format!("repo: {fedora}"),
        Recipe::Release { version, url, verify, .. } => {
            let origin = match (url, version) {
                (None, Version::Github { github }) => format!("github.com/{github}"),
                (Some(u), _) | (None, Version::Url(u)) => u.clone(),
            };
            let latest = match version {
                Version::Url(u) => u.clone(),
                Version::Github { github } => format!("latest release of {github}"),
            };
            let check = match verify {
                Some(v) => {
                    let key = v.fingerprint().map_or(String::new(), |f| format!(", key {}", f.to_ascii_uppercase()));
                    format!("{}{key}", v.method())
                }
                None => "GitHub digest when published, else unverified".to_owned(),
            };
            format!("release: from {origin}, version from {latest}, verified by {check}")
        }
    })
}

fn package_list(pkgs: &[Package]) -> String {
    pkgs.iter()
        .map(|p| if p.aur() { format!("{} (aur)", p.name()) } else { p.name().to_owned() })
        .collect::<Vec<_>>()
        .join(" ")
}

pub(crate) fn add(ctx: &Ctx, names: &[ModuleName]) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let _lock = ctx.mutating()?;
    let all = module::all(sys)?;
    let order = module::closure(&all, names)?;
    let mut enabled = module::enabled(sys, &all)?;
    let (done, todo): (Vec<_>, Vec<_>) = order.into_iter().partition(|n| enabled.contains(n));
    for n in &done {
        tracing::info!("{n} is already enabled");
    }
    for n in &todo {
        let m = module::find(&all, n)?;
        if !m.runs_here(sys) {
            return Err(hinted(
                format!("module {n} is in the {} layer, which does not run on this machine", m.layer.as_str()),
                "othala module list shows which layers do",
            ));
        }
    }
    for n in &todo {
        let m = module::find(&all, n)?;
        enable(ctx, &all, m, &mut enabled)?;
        // Linked and installed either way: a service that will not start is a warning, not a rollback.
        if let Some(unit) = &m.manifest.service
            && let Err(e) = systemctl(ctx, &[&["daemon-reload"], &["enable", "--now", unit]])
        {
            tracing::warn!("{unit} did not start: {e:#}; othala module start {n} retries");
        }
    }
    Ok(ExitCode::SUCCESS)
}

/// One module, in one transaction: the list in local.toml, its packages, its
/// links and its emitters.
fn enable(ctx: &Ctx, all: &[Module], m: &Module, enabled: &mut Vec<ModuleName>) -> Result<()> {
    let sys = &ctx.sys;
    enabled.push(m.name.clone());
    let mut txn = ctx.txn("module");
    let mut merged = merge::plan(sys, std::slice::from_ref(&m.name), &mut merge::asker(sys, &ctx.prompt))?;
    let local = match merged.local.take() {
        Some(text) => LocalToml::parse(&text)?,
        None => LocalToml::read(sys)?,
    };
    let text = module::set_enabled(&local, enabled)?;
    txn.push(WriteFile::new(local_toml::loc()?, text, 0o644));

    txn.extend(super::sync::install_ops(ctx, all, std::slice::from_ref(&m.name))?);

    let dir = StowDir::modules(sys, std::slice::from_ref(&m.name))?;
    let links = link::plan::link(sys, &dir, &dir.packages(sys)?, &stamp())?;
    warn_conflicts(ctx, &links);
    txn.extend(links.ops());
    txn.extend(merged.ops()?);

    if !m.manifest.emit.is_empty() {
        if let Some(state) = read_state(sys) {
            let mut hooks = Vec::new();
            for e in &m.manifest.emit {
                let out = emit::render(sys, &emit::find(sys, e)?, &state)?;
                txn.extend(out.files.into_iter().map(Op::from));
                for h in out.hooks {
                    if !hooks.contains(&h) {
                        hooks.push(h);
                    }
                }
            }
            txn.extend(hooks.into_iter().map(|h| Op::from(Reload::new(h))));
        } else {
            txn.extend(emit::fallback_ops(sys, std::slice::from_ref(&m.name))?);
            tracing::info!("no preset is active, so {} gets its fallback files; run othala preset use <name>", m.name);
        }
    }
    txn.run()?;
    if !ctx.dry_run {
        tracing::info!("enabled {}", m.name);
    }
    Ok(())
}

pub(crate) fn rm(ctx: &Ctx, names: &[ModuleName]) -> Result<ExitCode> {
    let sys = &ctx.sys;
    let _lock = ctx.mutating()?;
    let all = module::all(sys)?;
    for n in names {
        module::find(&all, n)?;
    }
    let mut enabled = module::enabled(sys, &all)?;
    for n in names.iter().filter(|n| !enabled.contains(n)) {
        tracing::info!("{n} is not enabled");
    }
    // Dependents first: `enabled` lists a module after what it requires.
    let going: Vec<ModuleName> = enabled.iter().rev().filter(|n| names.contains(n)).cloned().collect();
    for m in all.iter().filter(|m| enabled.contains(&m.name) && !going.contains(&m.name)) {
        if let Some(r) = m.manifest.requires.iter().find(|r| going.contains(r)) {
            return Err(hinted(
                format!("module {r} is required by {}, which stays enabled", m.name),
                format!("run othala module rm {} {r} to remove both", m.name),
            ));
        }
    }
    for n in going {
        // Before its unit files go: a running unit would outlive them.
        if let Some(unit) = &module::find(&all, &n)?.manifest.service
            && let Err(e) = systemctl(ctx, &[&["disable", "--now", unit]])
        {
            tracing::warn!("{unit} was not stopped: {e:#}");
        }
        enabled.retain(|e| e != &n);
        let mut txn = ctx.txn("module");
        let text = module::set_enabled(&LocalToml::read(sys)?, &enabled)?;
        txn.push(WriteFile::new(local_toml::loc()?, text, 0o644));
        let dir = StowDir::modules(sys, std::slice::from_ref(&n))?;
        txn.extend(link::plan::unlink(sys, &dir, &dir.packages(sys)?)?.ops());
        txn.run()?;
        if !ctx.dry_run {
            tracing::info!("disabled {n}; its packages stay installed");
        }
    }
    Ok(ExitCode::SUCCESS)
}

/// `systemctl --user <verb> <the module's service>`.
fn service(ctx: &Ctx, name: &ModuleName, verb: &str) -> Result<ExitCode> {
    let all = module::all(&ctx.sys)?;
    let Some(unit) = &module::find(&all, name)?.manifest.service else {
        return Err(user(format!("module {name} has no service")));
    };
    if verb == "status" {
        let out = ctx.sys.run.run(&Cmd::new("systemctl").args(["--user", verb, unit]))?;
        std::io::stdout().write_all(&out.stdout)?;
        return Ok(ExitCode::from(u8::try_from(out.status()).unwrap_or(1)));
    }
    // A unit linked since the last reload, or a quadlet's generated one, is unknown until then.
    if matches!(verb, "start" | "enable") {
        systemctl(ctx, &[&["daemon-reload"], &[verb, unit]])?;
    } else {
        systemctl(ctx, &[&[verb, unit]])?;
    }
    Ok(ExitCode::SUCCESS)
}

/// `systemctl --user` with each argument list in turn, or what would run under `--dry-run`.
fn systemctl(ctx: &Ctx, calls: &[&[&str]]) -> Result<()> {
    for args in calls {
        let cmd = Cmd::new("systemctl").arg("--user").args(args.iter().copied());
        if ctx.dry_run {
            tracing::info!("would run {}", cmd.display());
        } else {
            ctx.sys.run.check(&cmd)?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::theme::apply::{self, Request, Wallpaper};
    use crate::txn::Txn;

    /// tools/theme, and tools/nvim (requires it) with a home/, a package and
    /// the fixture's emitter.
    fn machine(s: &crate::testing::Sandbox) {
        s.put(&s.etc().join("os-release"), "ID=arch\n");
        s.put(&s.repo().join("modules/tools/theme/module.json"), r#"{"label":"Theme","description":"d"}"#);
        s.put(
            &s.repo().join("modules/tools/nvim/module.json"),
            r#"{"label":"Editor","description":"d","requires":["theme"],"emit":["nvim"],
                "install":[{"kind":"pkg","arch":["neovim"]}]}"#,
        );
        s.put(&s.repo().join("modules/tools/nvim/home/.config/nvim/init.lua"), "-- init\n");
        for f in [
            "modules/tools/nvim/emit/nvim/emit.toml",
            "modules/tools/nvim/emit/nvim/theme.lua.j2",
            "presets/ember/preset.json",
            "schemes/ember-dark.json",
            "assets/wallpapers.json",
            "assets/fonts.json",
        ] {
            s.from_fixture(f);
        }
    }

    #[test]
    fn recipes_read_as_one_line_each() {
        let r = |j: &str| serde_json::from_str::<Recipe>(j).unwrap();
        let pkg = r(r#"{"kind":"pkg","arch":["neovim","git"]}"#);
        assert_eq!(recipe_line(&pkg, Distro::Arch).as_deref(), Some("pkg (pacman): neovim git"));
        assert_eq!(recipe_line(&pkg, Distro::Fedora), None);
        let npm = r(r#"{"kind":"npm","packages":["pyright"],"distros":["fedora"]}"#);
        assert_eq!(recipe_line(&npm, Distro::Fedora).as_deref(), Some("npm: pyright"));
        assert_eq!(recipe_line(&npm, Distro::Arch), None);
        let pi = r(r#"{"kind":"npm","packages":["pi"],"prefix":"~/.local/share/pi"}"#);
        assert_eq!(recipe_line(&pi, Distro::Arch).as_deref(), Some("npm: pi into ~/.local/share/pi"));
        let pnpm = r(r#"{"kind":"npm","manager":"pnpm","packages":["@a/web"],"prefix":"~/.local/share/a"}"#);
        assert_eq!(recipe_line(&pnpm, Distro::Arch).as_deref(), Some("pnpm: @a/web into ~/.local/share/a"));
        let git = r(r#"{"kind":"git","url":"https://h/z.git","dest":"~/.local/share/z"}"#);
        assert_eq!(recipe_line(&git, Distro::Arch).as_deref(), Some("git: https://h/z.git into ~/.local/share/z"));
        let repo = r(r#"{"kind":"repo","fedora":"https://h/x.repo"}"#);
        assert_eq!(recipe_line(&repo, Distro::Fedora).as_deref(), Some("repo: https://h/x.repo"));
        let rel = |verify: &str| {
            r(&format!(
                r#"{{"kind":"release","version":{{"github":"o/t"}},"asset":"t-{{version}}","platforms":{{"x86_64":"x"}},
                    "dest":"~/.local/share/t/{{version}}","links":{{"~/.local/bin/t":"{{dir}}"}}{verify}}}"#
            ))
        };
        assert_eq!(
            recipe_line(&rel(""), Distro::Arch).as_deref(),
            Some(
                "release: from github.com/o/t, version from latest release of o/t, \
                 verified by GitHub digest when published, else unverified"
            )
        );
        let line = recipe_line(&rel(r#","verify":{"checksums":"https://h/SUMS"}"#), Distro::Arch).unwrap();
        assert!(line.ends_with("verified by checksum file"), "{line}");
    }

    fn local(s: &crate::testing::Sandbox) -> Option<String> {
        s.read(&s.home().join(".config/othala/local.toml"))
    }

    fn init(s: &crate::testing::Sandbox) -> std::path::PathBuf {
        s.home().join(".config/nvim/init.lua")
    }

    fn mn(n: &str) -> ModuleName {
        n.parse().unwrap()
    }

    fn call(s: &crate::testing::Sandbox, cmd: ModuleCmd) -> Result<ExitCode> {
        run(&s.ctx("othala module"), Some(cmd))
    }

    fn add_cmd(names: &[&str]) -> ModuleCmd {
        ModuleCmd::Add { names: names.iter().map(|n| mn(n)).collect() }
    }

    fn rm_cmd(names: &[&str]) -> ModuleCmd {
        ModuleCmd::Rm { names: names.iter().map(|n| mn(n)).collect() }
    }

    #[test]
    fn add_enables_the_closure_links_and_renders() {
        let s = crate::testing::Sandbox::new();
        machine(&s);
        s.put(&s.sys.paths.config.join("local.toml"), "# mine\n[modules]\nenabled = []\n");
        let req = Request { preset: "ember".parse().unwrap(), wallpaper: Wallpaper::Own, overrides: None, pin: false };
        let mut t = Txn::new(&s.sys, "theme", "test", false);
        t.extend(apply::plan(&s.sys, &req).unwrap().ops);
        t.run().unwrap();

        call(&s, add_cmd(&["nvim"])).unwrap();
        let text = local(&s).unwrap();
        assert!(text.starts_with("# mine\n") && text.contains("enabled = [\"theme\", \"nvim\"]"), "{text}");
        assert!(init(&s).is_symlink());
        let generated = s.home().join(".local/state/othala/generated/theme.lua");
        assert!(s.read(&generated).is_some_and(|t| !t.is_empty()));
        assert!(s.commands().iter().any(|c| c.contains("pacman")), "{:?}", s.commands());
    }

    #[test]
    fn add_without_a_preset_skips_rendering() {
        let s = crate::testing::Sandbox::new();
        machine(&s);
        s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = []\n");
        call(&s, add_cmd(&["nvim"])).unwrap();
        assert!(init(&s).is_symlink());
        assert!(s.read(&s.home().join(".local/state/othala/generated/theme.lua")).is_none());
        let before = s.commands().len();
        call(&s, add_cmd(&["nvim"])).unwrap();
        assert_eq!(s.commands().len(), before, "already enabled");
    }

    #[test]
    fn without_a_table_rm_writes_the_default_list_less_the_module() {
        let s = crate::testing::Sandbox::new();
        machine(&s);
        s.put(&s.repo().join("modules/tools/other/module.json"), r#"{"label":"O","description":"d"}"#);
        call(&s, rm_cmd(&["other"])).unwrap();
        let text = local(&s).unwrap();
        assert!(text.contains("\"nvim\"") && text.contains("\"theme\"") && !text.contains("other"), "{text}");
    }

    #[test]
    fn add_refuses_a_layer_that_does_not_run_here() {
        let s = crate::testing::Sandbox::new();
        machine(&s);
        s.put(&s.etc().join("os-release"), "ID=fedora\n");
        if crate::paths::var("OTHALA_OS_ID").is_some() {
            return;
        }
        s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = []\n");
        let err = call(&s, add_cmd(&["nvim"])).unwrap_err().to_string();
        assert!(err.contains("does not run on this machine"), "{err}");
        assert_eq!(local(&s).unwrap(), "[modules]\nenabled = []\n");
    }

    #[test]
    fn rm_refuses_a_required_module_and_unlinks_the_rest() {
        let s = crate::testing::Sandbox::new();
        machine(&s);
        s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = []\n");
        call(&s, add_cmd(&["nvim"])).unwrap();
        assert!(init(&s).is_symlink());

        let err = call(&s, rm_cmd(&["theme"])).unwrap_err().to_string();
        assert!(err.contains("module theme is required by nvim"), "{err}");
        assert!(local(&s).unwrap().contains("\"theme\""));

        call(&s, rm_cmd(&["nvim"])).unwrap();
        assert!(!init(&s).exists() && !init(&s).is_symlink());
        let text = local(&s).unwrap();
        assert!(text.contains("enabled = [\"theme\"]"), "{text}");
        call(&s, rm_cmd(&["nvim", "theme"])).unwrap();
        assert!(local(&s).unwrap().contains("enabled = []"));
    }

    #[test]
    fn add_starts_the_service_and_rm_stops_it() {
        let s = crate::testing::Sandbox::new();
        machine(&s);
        s.put(&s.sys.paths.config.join("local.toml"), "[modules]\nenabled = []\n");
        s.put(
            &s.repo().join("modules/tools/svc/module.json"),
            r#"{"label":"S","description":"d","service":"svc.socket"}"#,
        );
        call(&s, add_cmd(&["svc"])).unwrap();
        let systemctl = |s: &crate::testing::Sandbox| -> Vec<String> {
            s.commands()
                .into_iter()
                .filter(|c| c.starts_with("systemctl --user") && !c.contains("is-enabled"))
                .collect()
        };
        assert_eq!(systemctl(&s), ["systemctl --user daemon-reload", "systemctl --user enable --now svc.socket"]);
        call(&s, rm_cmd(&["svc"])).unwrap();
        assert_eq!(systemctl(&s).last().unwrap(), "systemctl --user disable --now svc.socket");
    }

    #[test]
    fn service_verbs_need_a_service() {
        let s = crate::testing::Sandbox::new();
        machine(&s);
        s.put(
            &s.repo().join("modules/tools/svc/module.json"),
            r#"{"label":"S","description":"d","service":"svc.service"}"#,
        );
        let err = call(&s, ModuleCmd::Start { name: mn("theme") }).unwrap_err().to_string();
        assert_eq!(err, "module theme has no service");
        call(&s, ModuleCmd::Enable { name: mn("svc") }).unwrap();
        assert_eq!(s.commands(), ["systemctl --user daemon-reload", "systemctl --user enable svc.service"]);
    }
}
