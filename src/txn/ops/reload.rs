//! Telling running applications to pick up what was just written.
//!
//! A reload is a side effect with nothing to undo and no way to check that
//! it took, so it never fails a transaction: its failure is a warning, and
//! the new configuration applies at the application's next start anyway. A
//! hook with nothing to talk to (no Hyprland session, no tmux server) is
//! already done, which keeps it out of dry runs and logs.

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::time::Duration;

use anyhow::{Result, bail};
use serde::{Deserialize, Serialize};

use crate::sys::fs::{ambient_sockets, ambient_subdirs};
use crate::sys::path::{Loc, Root};
use crate::sys::{Cmd, Sys};
use crate::txn::op::{Action, Precheck, Reversibility, Stash, Undo};

/// No application gets longer than this to answer.
const TIMEOUT: Duration = Duration::from_secs(10);

/// The built-in reload hooks, carrying what they need so a journal can say
/// what ran.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(tag = "hook", rename_all = "kebab-case")]
pub enum Hook {
    /// `hyprctl reload`, in a Hyprland session.
    HyprctlReload,
    /// Point hyprpaper at the wallpaper, in a Hyprland session: `screens`
    /// by monitor name, `wallpaper` on the rest.
    Hyprpaper {
        wallpaper: String,
        #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
        screens: BTreeMap<String, String>,
    },
    /// `source-file` the configuration in every tmux server of this user.
    Tmux { conf: PathBuf },
    /// Run `:OthalaTheme` in every Neovim listening on a socket.
    Nvim,
    /// The GNOME interface settings GTK 4 and portals read.
    Gsettings { color_scheme: String, icon_theme: String, font: String },
    /// Rebuild bat's theme cache.
    BatCache,
    /// `makoctl reload`, when mako runs.
    Makoctl,
    /// Signal a process by exact name, when it runs.
    Signal { process: String, signal: String },
    /// `qdbus6 org.kde.KWin /KWin reconfigure`, in a Plasma session.
    KwinReconfigure,
    /// Apply whichever of the `Othala` and `OthalaAlt` colour schemes is not
    /// active, in a Plasma session.
    PlasmaColorscheme,
    /// Set the wallpaper on every desktop, in a Plasma session: an image or
    /// a wallpaper package directory.
    PlasmaWallpaper { path: String },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Reload {
    #[serde(flatten)]
    pub hook: Hook,
}

impl Reload {
    pub fn new(hook: Hook) -> Self {
        Self { hook }
    }
}

fn cmd(program: &str) -> Cmd {
    Cmd::new(program).timeout(TIMEOUT)
}

/// Whether a process with exactly this name runs.
fn running(sys: &Sys, name: &str) -> bool {
    sys.run.has("pgrep") && sys.run.run(&cmd("pgrep").arg("-x").arg(name)).is_ok_and(|o| o.ok())
}

/// Neovim names its socket `$XDG_RUNTIME_DIR/nvim.<pid>.<n>`; older
/// versions and `$TMPDIR` fallbacks use `$TMPDIR/nvim.<user>/<dir>/0`.
fn nvim_sockets(sys: &Sys) -> Vec<PathBuf> {
    let s = &sys.paths.session;
    let mut out = ambient_sockets(&s.runtime_dir, "nvim.");
    for dir in ambient_subdirs(&s.tmpdir.join(format!("nvim.{}", s.user))) {
        out.extend(ambient_sockets(&dir, "0").into_iter().filter(|p| p.file_name().is_some_and(|n| n == "0")));
    }
    out
}

fn tmux_sockets(sys: &Sys) -> Vec<PathBuf> {
    let s = &sys.paths.session;
    ambient_sockets(&s.tmux_tmpdir.join(format!("tmux-{}", s.uid)), "")
}

/// Run each command, and say how many answered. All failing is the hook
/// failing; some failing is a server that went away in between.
fn each(sys: &Sys, what: &str, cmds: Vec<Cmd>) -> Result<Option<String>> {
    let total = cmds.len();
    let mut ok = 0;
    for c in cmds {
        match sys.run.run(&c) {
            Ok(o) if o.ok() => ok += 1,
            Ok(o) => tracing::debug!("{} failed: {}", c.display(), o.stderr_line()),
            Err(e) => tracing::debug!("{} failed: {e:#}", c.display()),
        }
    }
    if ok == 0 {
        bail!("no {what} answered");
    }
    Ok(Some(format!("{ok} of {total}")))
}

/// The scheme to apply given the `kdeglobals` text. Applying the active name
/// does nothing, so the Othala schemes alternate.
fn next_colorscheme(kdeglobals: Option<&str>) -> &'static str {
    let mut in_general = false;
    let mut active = None;
    for line in kdeglobals.unwrap_or_default().lines() {
        let line = line.trim();
        if line.starts_with('[') {
            in_general = line == "[General]";
        } else if in_general && let Some(v) = line.strip_prefix("ColorScheme=") {
            active = Some(v.trim());
        }
    }
    if active == Some("Othala") { "OthalaAlt" } else { "Othala" }
}

fn check(sys: &Sys, c: &Cmd, warning: &str) -> Result<()> {
    match sys.run.run(c) {
        Ok(o) if o.ok() => Ok(()),
        Ok(o) => {
            tracing::debug!("{} failed: {}", c.display(), o.stderr_line());
            bail!("{warning}")
        }
        Err(e) => {
            tracing::debug!("{} failed: {e:#}", c.display());
            bail!("{warning}")
        }
    }
}

impl Action for Reload {
    fn describe(&self, _: &Sys) -> String {
        match &self.hook {
            Hook::HyprctlReload => "reload Hyprland".into(),
            Hook::Hyprpaper { .. } => "set the wallpaper in hyprpaper".into(),
            Hook::Tmux { .. } => "reload tmux servers".into(),
            Hook::Nvim => "reload Neovim instances".into(),
            Hook::Gsettings { .. } => "set the GNOME interface settings".into(),
            Hook::BatCache => "rebuild bat's theme cache".into(),
            Hook::Makoctl => "reload mako".into(),
            Hook::Signal { process, signal } => format!("send SIG{signal} to {process}"),
            Hook::KwinReconfigure => "reconfigure KWin".into(),
            Hook::PlasmaColorscheme => "apply the Plasma colour scheme".into(),
            Hook::PlasmaWallpaper { .. } => "set the Plasma wallpaper".into(),
        }
    }

    fn reversibility(&self) -> Reversibility {
        Reversibility::None
    }

    fn precheck(&self, sys: &Sys) -> Result<Precheck> {
        let hyprland = sys.paths.session.hyprland;
        let needed = match &self.hook {
            Hook::HyprctlReload => hyprland,
            Hook::Hyprpaper { wallpaper, .. } => hyprland && !wallpaper.is_empty(),
            Hook::Tmux { .. } => sys.run.has("tmux") && !tmux_sockets(sys).is_empty(),
            Hook::Nvim => sys.run.has("nvim") && !nvim_sockets(sys).is_empty(),
            Hook::Gsettings { .. } => sys.run.has("gsettings"),
            Hook::BatCache => sys.run.has("bat"),
            Hook::Makoctl => sys.run.has("makoctl") && running(sys, "mako"),
            Hook::Signal { process, .. } => running(sys, process),
            Hook::KwinReconfigure => sys.run.has("qdbus6") && running(sys, "kwin_wayland"),
            Hook::PlasmaColorscheme => sys.run.has("plasma-apply-colorscheme") && running(sys, "plasmashell"),
            Hook::PlasmaWallpaper { path } => {
                sys.run.has("plasma-apply-wallpaperimage") && running(sys, "plasmashell") && !path.is_empty()
            }
        };
        Ok(if needed { Precheck::Ready } else { Precheck::AlreadyDone })
    }

    fn prepare(&self, _: &Sys, _: &Stash) -> Result<Undo> {
        Ok(Undo::Nothing)
    }

    fn apply(&self, sys: &Sys, _: &Undo) -> Result<Option<String>> {
        match &self.hook {
            Hook::HyprctlReload => check(sys, &cmd("hyprctl").arg("reload"), "hyprctl reload failed")?,
            Hook::Hyprpaper { wallpaper, screens } => {
                // hyprpaper prefers a monitor's own wallpaper to the one for
                // all, for good, so every monitor gets its own: one left from
                // split would otherwise outlast a return to duplicate.
                let names: Vec<String> = match crate::theme::screens::all(sys) {
                    Ok(ms) => ms.into_iter().filter(|m| !m.disabled).map(|m| m.name).collect(),
                    Err(e) => {
                        tracing::debug!("{e:#}");
                        screens.keys().cloned().collect()
                    }
                };
                let set = |monitor: &str, path: &str| {
                    check(
                        sys,
                        &cmd("hyprctl").args(["hyprpaper", "wallpaper", &format!("{monitor},{path},cover")]),
                        "hyprpaper is not running; the wallpaper applies at next start",
                    )
                };
                set("", wallpaper)?;
                for n in &names {
                    set(n, screens.get(n).unwrap_or(wallpaper))?;
                }
            }
            Hook::Tmux { conf } => {
                let cmds = tmux_sockets(sys)
                    .into_iter()
                    .map(|s| cmd("tmux").arg("-S").arg(s).arg("source-file").arg(conf))
                    .collect();
                return each(sys, "tmux server", cmds);
            }
            Hook::Nvim => {
                let cmds = nvim_sockets(sys)
                    .into_iter()
                    .map(|s| cmd("nvim").arg("--server").arg(s).args(["--remote-expr", "execute('OthalaTheme')"]))
                    .collect();
                return each(sys, "Neovim instance", cmds);
            }
            Hook::Gsettings { color_scheme, icon_theme, font } => {
                let iface = "org.gnome.desktop.interface";
                let cmds = [
                    ("color-scheme", color_scheme.as_str()),
                    ("gtk-theme", "Adwaita"),
                    ("icon-theme", icon_theme.as_str()),
                    ("font-name", font.as_str()),
                ]
                .into_iter()
                .map(|(k, v)| cmd("gsettings").args(["set", iface, k, v]))
                .collect();
                each(sys, "gsettings key", cmds)?;
            }
            Hook::BatCache => check(
                sys,
                &cmd("bat").args(["cache", "--build"]),
                "bat cache --build failed; bat keeps its previous colours",
            )?,
            Hook::Makoctl => {
                check(
                    sys,
                    &cmd("makoctl").arg("reload"),
                    "makoctl reload failed; the new colours apply at next start",
                )?;
            }
            Hook::Signal { process, signal } => check(
                sys,
                &cmd("pkill").arg("-x").arg(format!("-{signal}")).arg(process),
                &format!("could not signal {process}"),
            )?,
            Hook::KwinReconfigure => check(
                sys,
                &cmd("qdbus6").args(["org.kde.KWin", "/KWin", "reconfigure"]),
                "KWin reconfigure failed; the new settings apply at next login",
            )?,
            Hook::PlasmaColorscheme => {
                let loc = Loc::under(Root::Home, &sys.paths.home, &sys.paths.config_home.join("kdeglobals"))?;
                let text = sys.fs.read_string(&loc).unwrap_or_else(|e| {
                    tracing::debug!("{e:#}");
                    None
                });
                check(
                    sys,
                    &cmd("plasma-apply-colorscheme").arg(next_colorscheme(text.as_deref())),
                    "plasma-apply-colorscheme failed; the colours apply at next login",
                )?;
            }
            Hook::PlasmaWallpaper { path } => check(
                sys,
                &cmd("plasma-apply-wallpaperimage").arg(path),
                "plasma-apply-wallpaperimage failed; the wallpaper applies at next login",
            )?,
        }
        Ok(None)
    }

    fn verify(&self, _: &Sys) -> Result<()> {
        Ok(())
    }

    fn revert(&self, _: &Sys, _: &Undo) -> Result<()> {
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Arc;

    use super::*;
    use crate::paths::Paths;
    use crate::sys::proc::FakeRunner;

    fn sys(hyprland: bool) -> (Sys, Arc<FakeRunner>, tempfile::TempDir) {
        let dir = tempfile::tempdir().unwrap_or_else(|e| panic!("{e}"));
        let mut paths = Paths::under(&dir.path().join("home"), &dir.path().join("repo"));
        paths.session.hyprland = hyprland;
        paths.session.runtime_dir = dir.path().join("run");
        paths.session.tmux_tmpdir = dir.path().join("tmp");
        paths.session.tmpdir = dir.path().join("tmp");
        let fake = Arc::new(FakeRunner::new());
        (Sys::new(paths, fake.clone()), fake, dir)
    }

    #[test]
    fn nothing_to_talk_to_is_already_done() {
        let (sys, _, _d) = sys(false);
        for hook in [
            Hook::HyprctlReload,
            Hook::Hyprpaper { wallpaper: "/w.jpg".into(), screens: BTreeMap::new() },
            Hook::Tmux { conf: "/t.conf".into() },
            Hook::Nvim,
        ] {
            assert_eq!(Reload::new(hook).precheck(&sys).unwrap_or_else(|e| panic!("{e}")), Precheck::AlreadyDone);
        }
    }

    #[test]
    fn hyprpaper_sets_every_monitor() {
        let (sys, fake, _d) = sys(true);
        fake.on(
            "hyprctl monitors all -j",
            FakeRunner::stdout(
                0,
                r#"[{"name": "A", "width": 1, "height": 1, "refreshRate": 60, "x": 0, "y": 0, "scale": 1, "transform": 0},
                    {"name": "B", "width": 1, "height": 1, "refreshRate": 60, "x": 1, "y": 0, "scale": 1, "transform": 0},
                    {"name": "C", "width": 1, "height": 1, "refreshRate": 60, "x": 0, "y": 0, "scale": 1, "transform": 0,
                     "disabled": true}]"#,
            ),
        );
        let screens = BTreeMap::from([("B".to_owned(), "/b.png".to_owned()), ("gone".to_owned(), "/g.png".to_owned())]);
        let r = Reload::new(Hook::Hyprpaper { wallpaper: "/w.jpg".into(), screens });
        assert_eq!(r.precheck(&sys).unwrap_or_else(|e| panic!("{e}")), Precheck::Ready);
        r.apply(&sys, &Undo::Nothing).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(
            fake.commands(),
            [
                "pgrep -x plasmashell",
                "hyprctl monitors all -j",
                "hyprctl hyprpaper wallpaper ,/w.jpg,cover",
                "hyprctl hyprpaper wallpaper A,/w.jpg,cover",
                "hyprctl hyprpaper wallpaper B,/b.png,cover",
            ]
        );
    }

    #[test]
    fn a_failed_reload_says_what_it_means() {
        let (sys, fake, _d) = sys(true);
        fake.on("makoctl", FakeRunner::fail(1, "no"));
        let e = Reload::new(Hook::Makoctl).apply(&sys, &Undo::Nothing).unwrap_err();
        assert_eq!(e.to_string(), "makoctl reload failed; the new colours apply at next start");
    }

    #[test]
    fn plasma_hooks_without_plasma_are_already_done() {
        let (sys, fake, _d) = sys(false);
        fake.on("pgrep", FakeRunner::fail(1, ""));
        for hook in [Hook::KwinReconfigure, Hook::PlasmaColorscheme, Hook::PlasmaWallpaper { path: "/w".into() }] {
            assert_eq!(Reload::new(hook).precheck(&sys).unwrap_or_else(|e| panic!("{e}")), Precheck::AlreadyDone);
        }
    }

    #[test]
    fn the_colorscheme_alternates() {
        let general = |v: &str| format!("[Icons]\nColorScheme=x\n[General]\nfoo=1\nColorScheme={v}\n");
        assert_eq!(next_colorscheme(Some(&general("Othala"))), "OthalaAlt");
        assert_eq!(next_colorscheme(Some(&general("OthalaAlt"))), "Othala");
        assert_eq!(next_colorscheme(Some(&general("BreezeDark"))), "Othala");
        assert_eq!(next_colorscheme(Some("[Icons]\nColorScheme=Othala\n")), "Othala");
        assert_eq!(next_colorscheme(Some("[General]\nfoo=1\n")), "Othala");
        assert_eq!(next_colorscheme(None), "Othala");
    }

    #[test]
    fn signal_checks_the_process_first() {
        let (sys, fake, _d) = sys(false);
        fake.on("pgrep -x waybar", FakeRunner::fail(1, ""));
        let r = Reload::new(Hook::Signal { process: "waybar".into(), signal: "USR2".into() });
        assert_eq!(r.precheck(&sys).unwrap_or_else(|e| panic!("{e}")), Precheck::AlreadyDone);
    }
}
