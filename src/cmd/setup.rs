//! `othala setup`: from a bootstrapped machine to the desktop its modules make.
//!
//! Composition only, like bootstrap: every step is a command that exists on
//! its own, and progress is kept in `$XDG_STATE_HOME/othala/setup.json` so
//! that running setup again resumes where the last run stopped.
//!
//! The checkout comes first because the modules are listed in it; the
//! picker and `module add` come next, because everything after them is gated
//! on which modules ended up enabled. The layout comes before the theme,
//! because the look-and-feel's defaults override colours. Assets come before
//! the theme too, because a preset that matches its colours to its wallpaper cannot resolve without
//! the image, and the theme after `module add`, because the fragments it
//! writes are only read through configs that are already linked. The default
//! applications name the shell backend's viewers first, so they follow it,
//! and chsh is last, so a failure never leaves an account with an unusable
//! shell.

use std::path::{Path, PathBuf};
use std::process::ExitCode;

use anyhow::{Result, bail};

use super::bootstrap::{self, Progress, ok, read_progress, selected, stale, write_progress};
use super::module::recipe_line;
use super::steps::{Steps, open_log};
use crate::cli::{AssetsCmd, SetupStep as Step, ShellCmd, SyncTarget, ThemeCmd};
use crate::context::Ctx;
use crate::error::hinted;
use crate::link::StowDir;
use crate::module::{self, Module};
use crate::names::{BackendName, ModuleName, PresetName};
use crate::platform;
use crate::sys::fs::ambient_stat;
use crate::sys::{Cmd, Loc, Root};
use crate::theme::apply::Wallpaper;
use crate::theme::local_toml::LocalToml;
use crate::txn::ops::fs::WriteFile;
use crate::txn::ops::system::{Chsh, EnableUnit, user_unit_exists};
use crate::ui::style::dim;
use crate::{compat, shell, theme};

const FILE: &str = "setup.json";

/// Every step, in order.
pub const ORDER: [Step; 11] = [
    Step::Checkout,
    Step::Modules,
    Step::Assets,
    Step::Index,
    Step::Layout,
    Step::Theme,
    Step::Plugins,
    Step::Shell,
    Step::Services,
    Step::Defaults,
    Step::LoginShell,
];

/// Enabled, not started: a socket unit only has to be listening, and
/// starting a user service from a TTY mid-bootstrap asks it to find a
/// Wayland session that does not exist yet.
const USER_UNITS: [&str; 5] =
    ["foot-server.socket", "pipewire.socket", "pipewire-pulse.socket", "wireplumber.service", "gpg-agent.socket"];

/// The default applications for these types, in `mimeapps.list`. Each is a
/// list, and xdg-open and GIO take the first whose desktop file exists: the
/// shell backend's viewers come first, and are only linked while it is the
/// backend.
const IMAGE_TYPES: [&str; 10] = ["png", "jpeg", "gif", "webp", "bmp", "tiff", "svg+xml", "avif", "heif", "jxl"];
const IMAGE_FALLBACK: &str = "swayimg.desktop";
const IMAGE_PLASMA: &str = "org.kde.gwenview.desktop";
const VIDEO_TYPES: [&str; 8] = ["mp4", "webm", "x-matroska", "quicktime", "x-msvideo", "mpeg", "ogg", "3gpp"];
const VIDEO_APPS: &str = "mpv.desktop;";
const DEFAULTS_SECTION: &str = "[Default Applications]";

/// What the options ask for.
pub struct Options {
    pub modules: Vec<ModuleName>,
    pub preset: Option<PresetName>,
    pub shell: Option<BackendName>,
    pub from: Option<Step>,
    pub only: Option<Step>,
}

/// The module a step serves: the step runs only while it is enabled.
/// `Services` and `Defaults` serve `plasma` once it is enabled, `hyprland` until then.
fn gate(ctx: &Ctx, step: Step) -> Result<Option<&'static str>> {
    Ok(match step {
        Step::Checkout | Step::Modules => None,
        Step::Assets | Step::Index | Step::Theme => Some("theme"),
        Step::Layout => Some("plasma"),
        Step::Plugins => Some("nvim"),
        Step::Shell => Some("shell"),
        Step::Services | Step::Defaults => Some(if enabled(ctx, "plasma")? { "plasma" } else { "hyprland" }),
        Step::LoginShell => Some("zsh"),
    })
}

fn enabled(ctx: &Ctx, name: &str) -> Result<bool> {
    let all = module::all(&ctx.sys)?;
    Ok(module::enabled(&ctx.sys, &all)?.iter().any(|n| n.as_str() == name))
}

fn gated_off(ctx: &Ctx, step: Step) -> Result<bool> {
    let Some(name) = gate(ctx, step)? else { return Ok(false) };
    Ok(!enabled(ctx, name)?)
}

/// How many of `steps` will run: those whose module is enabled. Falls back
/// to all of them while the modules cannot be read yet.
fn runs(ctx: &Ctx, steps: &[Step]) -> usize {
    steps.iter().filter(|s| !gated_off(ctx, **s).unwrap_or(false)).count()
}

pub fn setup(ctx: &Ctx, opts: &Options) -> Result<ExitCode> {
    let _span = tracing::info_span!("setup").entered();
    let _lock = ctx.mutating()?;
    let mut progress: Progress<Step> = read_progress(ctx, FILE)?;
    if stale(&progress, opts.from.is_some() || opts.only.is_some()) {
        let was = if progress.version.is_empty() { "an older othala" } else { progress.version.as_str() };
        tracing::info!("{was} recorded the last setup, this is {}; running every step again", compat::VERSION);
        progress.done.clear();
    }
    compat::VERSION.clone_into(&mut progress.version);
    let todo = selected(&ORDER, &progress.done, opts.from, opts.only);
    if opts.only.is_none() && opts.from.is_none() && todo.len() < ORDER.len() {
        tracing::info!("resuming the last setup at {}", todo[0].name());
    }
    let log = open_log(ctx, "setup")?;
    // Before the picker nothing says which steps will be skipped.
    let total = if todo.contains(&Step::Modules) { todo.len() } else { runs(ctx, &todo) };
    let mut steps = Steps::new(total, log);
    for (i, step) in todo.iter().copied().enumerate() {
        let mut applied = true;
        // `--only` is an explicit ask, whatever is enabled.
        if opts.only.is_none() && gated_off(ctx, step)? {
            tracing::debug!("skipping {}: {} is not enabled", step.name(), gate(ctx, step)?.unwrap_or_default());
        } else {
            steps.next(step.name());
            if step == Step::Layout {
                // Applying replaces the panels, so only a success counts as done; a miss is retried.
                applied = layout(ctx);
            } else {
                let resume = format!("fix it, then run othala setup (or othala setup --from {})", step.name());
                steps.must(&resume, run_step(ctx, opts, step))?;
            }
        }
        if applied && !progress.done.contains(&step) {
            progress.done.push(step);
        }
        write_progress(ctx, FILE, &progress)?;
        if step == Step::Modules {
            steps.set_remaining(runs(ctx, &todo[i + 1..]));
        }
    }
    tracing::info!("setup complete; othala doctor checks the result");
    Ok(ExitCode::SUCCESS)
}

fn run_step(ctx: &Ctx, opts: &Options, step: Step) -> Result<()> {
    match step {
        Step::Checkout => bootstrap::checkout(ctx),
        Step::Modules => modules(ctx, opts),
        Step::Assets => ok(super::assets::run(ctx, Some(AssetsCmd::Fetch { ids: Vec::new() }))),
        Step::Index => ok(super::theme::run(ctx, Some(ThemeCmd::Index))),
        Step::Layout => {
            layout(ctx);
            Ok(())
        }
        Step::Theme => {
            let name = choose_preset(ctx, opts.preset.clone())?;
            // Not `preset use`, which would clear the overrides a re-run should keep.
            ok(super::theme::apply(ctx, name, Wallpaper::Own, None, false))
        }
        Step::Plugins => ok(super::sync::run(ctx, SyncTarget::Plugins, Vec::new())),
        Step::Shell => {
            let name = choose_backend(ctx, opts.shell.clone())?;
            ok(super::shell::run(ctx, Some(ShellCmd::Use { name })))
        }
        Step::Services => services(ctx),
        Step::Defaults => defaults(ctx),
        Step::LoginShell => {
            login_shell(ctx);
            Ok(())
        }
    }
}

/// The modules this machine uses: `--modules`, a choice, or the enabled
/// ones, and what they require. `module add` brings in what is new; what
/// was enabled and is no longer wanted goes through `module rm`.
fn modules(ctx: &Ctx, opts: &Options) -> Result<()> {
    let sys = &ctx.sys;
    let all = module::all(sys)?;
    let on = module::enabled(sys, &all)?;
    let chosen = if opts.modules.is_empty() { pick(ctx, &all, &on)? } else { opts.modules.clone() };
    let want = module::closure(&all, &chosen)?;
    // Without a list in local.toml every module counts as enabled, though
    // none was linked: write an empty list so `module add` does them all.
    let listed = LocalToml::read(sys)?.doc.get("modules").and_then(|m| m.get("enabled")).is_some();
    let had: &[ModuleName] = if listed { &on } else { &[] };
    let adding: Vec<ModuleName> = want.iter().filter(|n| !had.contains(n)).cloned().collect();
    let leaving: Vec<ModuleName> = had.iter().filter(|n| !want.contains(n)).cloned().collect();
    if adding.is_empty() && leaving.is_empty() {
        tracing::info!("the modules stay as they are");
        return Ok(());
    }
    summary(ctx, &all, &chosen, &adding, &leaving)?;
    if !ctx.prompt.confirm("go ahead?", true)? {
        bail!("setup cancelled");
    }
    if !listed {
        let mut txn = ctx.txn("modules");
        txn.push(super::update::write_enabled(sys, &[])?);
        txn.run()?;
    }
    if !adding.is_empty() {
        super::module::add(ctx, &adding)?;
    }
    if !leaving.is_empty() {
        super::module::rm(ctx, &leaving)?;
    }
    Ok(())
}

/// Rows `name  label`, the enabled ones ticked, only modules that run here.
fn pick(ctx: &Ctx, all: &[Module], on: &[ModuleName]) -> Result<Vec<ModuleName>> {
    let here: Vec<&Module> = all.iter().filter(|m| m.runs_here(&ctx.sys)).collect();
    let width = here.iter().map(|m| m.name.as_str().len()).max().unwrap_or(0);
    let rows =
        here.iter().map(|m| format!("{:width$}  {}", m.name.as_str(), dim(ctx.caps, &m.manifest.label))).collect();
    let ticked: Vec<usize> = here.iter().enumerate().filter(|(_, m)| on.contains(&m.name)).map(|(i, _)| i).collect();
    let picked = ctx.prompt.multi_select("which modules does this machine use?", rows, &ticked)?;
    Ok(picked.into_iter().map(|i| here[i].name.clone()).collect())
}

/// What is about to change, per module: how it installs, how much it links,
/// what it needs that was not chosen.
fn summary(
    ctx: &Ctx,
    all: &[Module],
    chosen: &[ModuleName],
    adding: &[ModuleName],
    leaving: &[ModuleName],
) -> Result<()> {
    let sys = &ctx.sys;
    let distro = platform::distro(sys);
    let width = adding.iter().map(|n| n.as_str().len()).max().unwrap_or(0);
    for n in adding {
        let m = module::find(all, n)?;
        let mut rows: Vec<(&str, String)> = Vec::new();
        if let Some(d) = distro {
            rows.extend(m.manifest.install.iter().filter_map(|r| recipe_line(r, d)).map(|l| ("install", l)));
        }
        let dir = StowDir::modules(sys, std::slice::from_ref(n))?;
        let mut links = 0;
        for p in dir.packages(sys)? {
            links += dir.tree(sys, &p)?.files.len();
        }
        if links > 0 {
            rows.push(("link", format!("{links} files")));
        }
        let closure = module::closure(all, std::slice::from_ref(n))?;
        let needs: Vec<&str> =
            closure.iter().filter(|r| *r != n && !chosen.contains(r)).map(ModuleName::as_str).collect();
        if !needs.is_empty() {
            rows.push(("requires", needs.join(", ")));
        }
        if rows.is_empty() {
            tracing::info!("{:width$}  nothing to install or link", n.as_str());
        }
        for (i, (what, text)) in rows.iter().enumerate() {
            let name = if i == 0 { n.as_str() } else { "" };
            tracing::info!("{name:width$}  {what:<8}  {text}");
        }
    }
    if !leaving.is_empty() {
        let names: Vec<&str> = leaving.iter().map(ModuleName::as_str).collect();
        tracing::info!("disabled, not uninstalled: {}", names.join(", "));
    }
    Ok(())
}

/// The preset to apply, in order: what was asked for (or `OTHALA_PRESET`), what this machine
/// already had, a choice when someone is there to make it, then nocturne,
/// then any preset at all. A machine with no local.toml is the normal
/// first-boot case and must not stop here.
fn choose_preset(ctx: &Ctx, asked: Option<PresetName>) -> Result<PresetName> {
    let sys = &ctx.sys;
    if let Some(n) = asked {
        return Ok(n);
    }
    if let Some(n) = LocalToml::read(sys)?.preset() {
        return Ok(PresetName::try_from(n)?);
    }
    let names = theme::shipped_names(sys)?;
    let Some(first) = names.first() else {
        bail!("no presets in {}", sys.paths.tilde(&sys.paths.root.join("presets")));
    };
    let fallback = names.iter().position(|n| n.as_str() == "nocturne").unwrap_or(0);
    if ctx.prompt.is_interactive() && !ctx.prompt.assume_yes() {
        let options = names.iter().map(|n| n.as_str().to_owned()).collect();
        return Ok(PresetName::try_from(ctx.prompt.select("which preset?", options, fallback)?)?);
    }
    let name = names.get(fallback).unwrap_or(first).clone();
    tracing::warn!("local.toml names no preset; applying {} (othala preset use <name> changes it)", name.as_str());
    Ok(name)
}

/// The shell backend: asked for (or `OTHALA_SHELL_BACKEND`), the active
/// one, the only one there is, or a choice.
fn choose_backend(ctx: &Ctx, asked: Option<BackendName>) -> Result<BackendName> {
    let sys = &ctx.sys;
    let name = if let Some(n) = asked {
        n
    } else if let Some(n) = shell::active(sys)? {
        n
    } else {
        let mut names = shell::names(sys)?;
        if names.len() == 1 {
            names.remove(0)
        } else if names.is_empty() {
            bail!("no shell backends in {}", sys.paths.tilde(&sys.paths.shell_root));
        } else if ctx.prompt.is_interactive() && !ctx.prompt.assume_yes() {
            let options = names.iter().map(|n| n.as_str().to_owned()).collect();
            BackendName::try_from(ctx.prompt.select("which shell backend?", options, 0)?)?
        } else {
            return Err(hinted("several shell backends and none chosen", "pass --shell <name>"));
        }
    };
    if shell::try_read(sys, &name)?.is_none() {
        return Err(hinted(format!("unknown shell backend: {}", name.as_str()), "see othala shell list"));
    }
    Ok(name)
}

/// Installs the plasma module's look-and-feel and applies it, which replaces the panels. The
/// package is copied, not linked: Plasma refuses package files that resolve outside the package.
/// Warns and returns false when it cannot: outside a Plasma session, without the tools, or when a
/// command fails.
fn layout(ctx: &Ctx) -> bool {
    let _span = tracing::info_span!("layout").entered();
    let sys = &ctx.sys;
    if !theme::screens::plasma_runs(sys) {
        tracing::warn!("no Plasma session; run othala setup again from a Plasma session");
        return false;
    }
    for tool in ["kpackagetool6", "plasma-apply-lookandfeel"] {
        if !sys.run.has(tool) {
            tracing::warn!("{tool} is missing; run othala setup again once Plasma is installed");
            return false;
        }
    }
    let apply = || -> Result<()> {
        let all = module::all(sys)?;
        let plasma = module::find(&all, &ModuleName::try_from("plasma".to_owned())?)?;
        let src = sys.fs.abs(&plasma.dir.join("look-and-feel/dev.othala.desktop")?).display().to_string();
        let installed = Loc::new(Root::Home, ".local/share/plasma/look-and-feel/dev.othala.desktop/metadata.json")?;
        // Never `-r`: kpackagetool6 -r on a package that is not installed removes another one.
        let verb = if sys.fs.exists(&installed)? { "-u" } else { "-i" };
        for cmd in [
            Cmd::new("kpackagetool6").args(["-t", "Plasma/LookAndFeel", verb, src.as_str()]),
            Cmd::new("plasma-apply-lookandfeel").args(["-a", "dev.othala.desktop", "--resetLayout"]),
        ] {
            let o = sys.run.run(&cmd)?;
            if !o.ok() {
                bail!("{}", o.stderr_line());
            }
        }
        Ok(())
    };
    match apply() {
        Ok(()) => true,
        Err(e) => {
            tracing::warn!("applying dev.othala.desktop failed ({e:#}); run othala setup again");
            false
        }
    }
}

/// The user units the desktop needs, those this machine has.
fn services(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("services").entered();
    let sys = &ctx.sys;
    if !sys.run.has("systemctl") {
        tracing::warn!("no systemctl; skipping user services");
        return Ok(());
    }
    let mut txn = ctx.txn("services");
    for unit in USER_UNITS {
        if user_unit_exists(sys, unit)? {
            txn.push(EnableUnit::user(unit));
        } else {
            tracing::warn!("no user unit {unit} on this machine; skipping it");
        }
    }
    txn.run()?;
    Ok(())
}

/// Pictures and video open in the desktop's viewers. Only the keys for
/// those types are written; the rest of `mimeapps.list` is the user's.
fn defaults(ctx: &Ctx) -> Result<()> {
    let _span = tracing::info_span!("defaults").entered();
    let sys = &ctx.sys;
    let loc = Loc::under(Root::Home, &sys.paths.home, &sys.paths.config_home.join("mimeapps.list"))?;
    let old = sys.fs.read_string(&loc)?.unwrap_or_default();
    let viewers = match shell::active(sys)? {
        Some(name) => shell::try_read(sys, &name)?.map(|p| p.image_apps).unwrap_or_default(),
        None => Vec::new(),
    };
    let fallback = if enabled(ctx, "plasma")? { IMAGE_PLASMA } else { IMAGE_FALLBACK };
    let mut txn = ctx.txn("defaults");
    txn.push(WriteFile::new(loc, with_defaults(&old, &viewers, fallback), 0o644));
    txn.run()?;
    Ok(())
}

/// `mimeapps` with ours first in its `[Default Applications]`, replacing any
/// earlier choice for the same types. `viewers` are tried before the
/// `fallback` for pictures.
fn with_defaults(mimeapps: &str, viewers: &[String], fallback: &str) -> String {
    let image_apps: String = viewers.iter().map(String::as_str).chain([fallback]).flat_map(|a| [a, ";"]).collect();
    let ours: Vec<String> = IMAGE_TYPES
        .iter()
        .map(|t| format!("image/{t}={image_apps}"))
        .chain(VIDEO_TYPES.iter().map(|t| format!("video/{t}={VIDEO_APPS}")))
        .collect();
    let key = |line: &str| line.split_once('=').map(|(k, _)| k.trim().to_owned());
    let keys: Vec<String> = ours.iter().filter_map(|l| key(l)).collect();
    let mut out = Vec::new();
    let mut found = false;
    let mut inside = false;
    for line in mimeapps.lines() {
        let t = line.trim();
        if t.starts_with('[') {
            inside = t == DEFAULTS_SECTION;
        } else if inside && key(t).is_some_and(|k| keys.contains(&k)) {
            continue;
        }
        out.push(line.to_owned());
        if inside && t == DEFAULTS_SECTION {
            found = true;
            out.extend(ours.iter().cloned());
        }
    }
    if !found {
        if out.last().is_some_and(|l| !l.trim().is_empty()) {
            out.push(String::new());
        }
        out.push(DEFAULTS_SECTION.to_owned());
        out.extend(ours);
    }
    out.join("\n") + "\n"
}

/// zsh as the login shell, and chsh only when it changes something: it asks
/// for a password, and a bootstrap that asks for one it does not need
/// trains the wrong reflex.
fn login_shell(ctx: &Ctx) {
    let _span = tracing::info_span!("shell").entered();
    let sys = &ctx.sys;
    let Some(zsh) = find_zsh() else {
        tracing::warn!("zsh is not installed; leaving the login shell alone");
        return;
    };
    if platform::login_shell(sys).as_deref() == Some(zsh.as_path()) {
        tracing::info!("the login shell is already {}", zsh.display());
        return;
    }
    if !platform::is_listed_shell(sys, &zsh) {
        tracing::warn!("{} is not listed in /etc/shells; chsh would refuse it", zsh.display());
        return;
    }
    if !sys.run.has("chsh") {
        tracing::warn!("chsh is missing; set the login shell by hand");
        return;
    }
    let mut txn = ctx.txn("shell");
    txn.push(Chsh { shell: zsh });
    if let Err(e) = txn.run() {
        tracing::warn!("chsh failed ({e:#}); set the login shell by hand");
    }
}

fn find_zsh() -> Option<PathBuf> {
    ["/usr/bin/zsh", "/bin/zsh"].into_iter().map(PathBuf::from).find(|p| ambient_stat(Path::new(p)).found().is_some())
}

#[cfg(test)]
mod tests;
