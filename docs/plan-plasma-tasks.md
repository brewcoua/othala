# Tasks: KDE Plasma replaces Hyprland and the shell

The work of [plan-plasma.md](plan-plasma.md), cut into tasks, in the form of
[plan-agents-tasks.md](plan-agents-tasks.md). Every phase is cut; a later phase's tasks are
re-read and adjusted against the phase 0 results before they start.

The CLI gate: `cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test
--locked`. The config gate: `.ci/check.sh` with `OTHALA_BIN` built from the CLI at the same step.

## Running the tasks

Tasks are run by Sonnet subagents, one task per subagent, briefed and merged by the main session.

**Who runs what.**

| Kind | Run by | Why |
|---|---|---|
| `(agent)` | A Sonnet subagent | Code, data and docs with a gate that proves them |
| `(main)` | The main session with the user | Needs a live Plasma session, the user's eyes, sudo, or an outward action (push, release, archive) |

**Concurrency.**

1. Tasks in the same wave run at the same time; a wave starts when every task it names as `after`
   is done and merged.
2. Parallel tasks never edit the same file. Each task lists its files; the wave's split is built
   on that. A task that finds it needs a file outside its list stops and hands back instead of
   editing it.
3. Shared files are owned by one task per wave, named in the wave's header. Other tasks in that
   wave put the text they would add there in their hand-back, and the owner (or the main session
   at merge) writes it. The usual ones: `docs/cli.md`, `src/emit/spec.rs`,
   `src/txn/ops/reload.rs`, config's `SPECS.md` and `docs/10-themes.md`.
4. Parallel CLI tasks run in separate worktrees (`isolation: "worktree"`), each on a branch cut from
   master. The main session rebases and merges them one at a time, running the gate after each.
   Config tasks of one wave touch disjoint modules and can share the checkout.
5. At most four subagents at once: past that, merge and rebase work grows faster than the time
   saved.
6. A failing gate after a merge stops the wave: the main session fixes or reverts before the next
   merge.

**The brief.** Each subagent gets: the task text below verbatim; the paths of plan-plasma.md and
this page; the gate to run; "edit only the listed files; hand back with the gate output, the
files changed, and anything the task did not do". Results of phase 0 that the task depends on are
pasted into the brief, not left for the subagent to find. Commits are made by the main session at
merge, on `master`, with no co-author line.

## Phase 0: verify on a live session

Plasma is installed next to Hyprland and started from a second TTY; nothing in othala changes.

**0.1 Install and start Plasma** (main)
- `sudo pacman -S --needed plasma-meta spectacle gwenview dolphin ark` (extra only). Log in on tty2
  and run `startplasma-wayland`. Hyprland on tty1 is untouched; greetd still starts it.
- Accept: a Plasma session runs on both screens; `echo $XDG_CURRENT_DESKTOP` prints `KDE`.
- Rollback: `sudo pacman -Rns` the same list; Plasma's dotfiles are under `~/.config/k*rc`,
  `~/.config/plasma*`, `~/.local/share/plasma*` and can be removed.

**0.2 Answer V1 to V11** (main)
- For each question of plan-plasma.md section 12, do the check, record the answer and the date in
  that table, and adjust the affected task below.
- Capture with `kreadconfig6 --file <rc> --group <g> --key <k>` and `diff` of `~/.config` before
  and after a System Settings change (`cp -a ~/.config /tmp/<scratch>` first).
- Accept: no V row left without an answer or an explicit "not settled, because ...".

**0.3 Decide Q3** (main, with the user, after V4). Record in plan-plasma.md section 13.

## Phase 1: CLI mechanisms

Additive: Hyprland keeps working, and every new path is taken only under Plasma. Release at the end.

### Wave 1a (parallel subagents: 1.1, 1.2, 1.3, 1.9; 1.8 by the main session). Owner of `docs/cli.md`: 1.1. Owner of `src/txn/ops/reload.rs` and `src/emit/spec.rs`: 1.2.

**1.1 KConfig fragments in `merge/`** (agent, cli)
- Files: `src/kconfig.rs` (new: parse, merge, write), `src/merge.rs`, `src/lib.rs`, `docs/cli.md`
  (The linker, Merged files).
- What: plan-plasma.md section 5. A `merge/` file not ending in `.json` is a KConfig fragment;
  the subset and the rejections as listed there. Order: existing groups keep their place, new keys
  append at the end of their group, new groups at the end of the file. Same transaction, backup,
  "only when it changes something", `diff` and `doctor` behaviour as JSON merges.
- Verify: the CLI gate. Unit tests in `src/kconfig.rs`: round trip of a file with comments,
  nested groups and escapes byte-identical; a fragment changing one key changes one line; a new
  group appends; each rejected form errors with the file and line; an immutable target key errors.
- Accept: a second `link` writes nothing; a target edited by hand outside our keys is kept.
- Status: done.

**1.2 Plasma reload hooks** (agent, cli)
- Files: `src/txn/ops/reload.rs`, `src/emit/spec.rs`.
- What: three hooks. `kwin-reconfigure`: `qdbus6 org.kde.KWin /KWin reconfigure`, only when
  `kwin_wayland` runs. `plasma-colorscheme`: reads `[General] ColorScheme` from
  `~/.config/kdeglobals`, applies `OthalaAlt` if it is `Othala`, else `Othala`, through
  `plasma-apply-colorscheme`; only when `plasmashell` runs. `plasma-wallpaper { path }`:
  `plasma-apply-wallpaperimage <path>`; per-screen comes in 1.4. Each prechecks the program like
  `Gsettings` does; outside a Plasma session they are `AlreadyDone`, not errors.
- Verify: the CLI gate; spec parsing tests for the three, as for `signal`.
- Status: done; hook names in config SPECS.md section 3.5.
- Accept: the hooks run through `Cmd` (argv only, no shell); missing programs skip with a debug log.

**1.3 Hardware fragment for Plasma** (agent, cli)
- Files: `src/hardware.rs`, `src/cmd/hardware.rs`.
- What: plan-plasma.md section 8, `hardware` row. Write
  `~/.config/environment.d/90-othala-hardware.conf` (`KEY=value` lines, comments allowed) next to
  `hypr-hardware.lua`; both are written until phase 4 removes the Lua one. Multi-GPU comment names
  `KWIN_DRM_DEVICES` and the V11 result.
- Verify: the CLI gate; snapshot tests per hardware case, as the Lua fragment has.
- Status: done.

**1.8 firewalld enabled by `othala system`** (main, cli; one line, no subagent)
- Files: `src/system.rs`.
- What: plan-plasma.md section 14. `("firewalld.service", "<what a missing one costs>")` in
  `UNITS`, with a comment in the style of the others.
- Verify: the CLI gate.
- Status: done.

**1.9 Firewall zones** (agent, config)
- Files: `modules/system/base/module.json` (`firewalld`), `system/etc/firewalld/zones/public.xml`,
  `home.xml`, `netbird.xml`, `system/etc/firewalld/services/t3code.xml`, `docs/01-bootstrap.md`,
  `SPECS.md` (the system units table: a `firewalld.service` row)
  (a firewall paragraph: the zones, and the `nmcli ... connection.zone home` line per machine).
- What: plan-plasma.md section 14, the zone table exactly; firewalld's XML formats
  (`firewalld.zone(5)`, `firewalld.service(5)`), each file with a header comment like
  `system/etc/greetd/config.toml`'s.
- Verify: the config gate. `firewall-cmd --check-config` needs root and runs on this machine at
  1.7.
- Status: done in config `4868a11`.

### Wave 1b, after wave 1a.

**1.4 Emitter outputs that merge** (agent, cli, after 1.1 and 1.2)
- Files: `src/emit/spec.rs`, `src/emit/render.rs`, `src/theme/apply.rs` (only where outputs are
  written), `src/theme/screens.rs`.
- What: `[[output]] merge = "kconfig"` renders the template and merges it through `src/kconfig.rs`
  instead of replacing the file. `screens.rs` reads `kscreen-doctor -j` when Plasma runs (V7),
  `hyprctl` otherwise.
- Verify: the CLI gate; a test emitter with a merged output into a fixture `kdeglobals`.
- Status: done. Plasma detection in `screens.rs` is its own `plasma_runs` (no Hyprland session and
  `pgrep -x plasmashell` prints a pid).

### Wave 1c, after 1.4 (parallel: 1.6, 1.10)

**1.10 Wallpapers as KDE packages** (agent, cli)
- Files: `src/assets.rs`, `src/cmd/wallpaper.rs`, `src/sys/path.rs` (the wallpaper directory),
  `src/theme/apply.rs` (the wallpaper hook's argument only), `docs/cli.md` (assets, wallpapers).
- What: plan-plasma.md section 15. Download into the package layout; generate `metadata.json`;
  move existing files from `~/.local/share/othala/wallpapers/` once; `plasma-wallpaper` gets the
  package directory. Hyprland's hyprpaper hook gets the image inside the package until phase 4.
- Verify: the CLI gate; tests: package layout and `metadata.json` from a manifest entry, the
  one-time move, a sha256 mismatch still fails.
- Status: done (cli `5f45fc7`, config `f24afce`). `plasma-wallpaper` lost its `path`: it takes the
  theme's wallpaper (its package, else the image), and the `kde` emitter runs it. `assets prune`
  no longer touches `~/.local/share/wallpapers/`, which is shared with System Settings.

**1.6 `display` on kscreen-doctor** (agent, cli)
- Files: `src/cmd/display.rs`, `src/theme/screens.rs` (only if 1.4 left a gap).
- What: `display primary` and `display save` through `kscreen-doctor` under Plasma (V7). `--icc`
  maps to KScreen's ICC profile setting if V7 found one, else errors "not supported under Plasma".
- Verify: the CLI gate with `kscreen-doctor` faked through `Sys`, as `hyprctl` is.
- Status: done by the main session. `save` is refused under Plasma instead (KScreen keeps the
  layout itself, so there is nothing to write), which also settles `--icc`. `primary` runs
  `kscreen-doctor output.<name>.priority.1`, and `screens::primary` reads KScreen under Plasma,
  ignoring `display.json`.
  Found live: uwsm leaves `HYPRLAND_INSTANCE_SIGNATURE` in the systemd user environment, so a
  Plasma session started after Hyprland still has it and `session.hyprland` is true there. Plasma
  is detected by `plasmashell` alone; phase 4 removes the variable's other readers.

### Wave 1d

**1.7 Schema and release** (main)
- `CONFIG_SCHEMA` to 7 in `src/compat.rs`, `docs/cli.md` schema paragraph; release 0.19.0.
- Firewall on this machine: `othala sync pkg base`, `othala system`, `sudo systemctl start
  firewalld`, `sudo firewall-cmd --check-config`, `nmcli connection modify 'Wired connection 1'
  connection.zone home`. Check: `firewall-cmd --get-active-zones` shows `home` on `enp14s0`; the
  phone reaches `:3773` on the LAN; ssh from the LAN is refused; with NetBird up, V12 answered and
  ssh works over it.
- Accept: the release installs with `othala self update`; Hyprland session unchanged on this
  machine after `othala update`.
- Moved 2026-11-25, at the user's call: released once phases 1 and 2 are merged, right before 3.1,
  with the firewall rollout in the same sitting. Until then the gates run against a debug build.
- Status: released 2026-11-25 (`v0.19.0`, cli `3942cfd`; config `aa39ecf` requires it). The firewall
  rollout happens in the 3.1 sitting.

## Phase 2: the plasma module

Config only, against the 0.19.0 binary. The hyprland module stays enabled on this machine; the
work is checked in a throwaway HOME and in the tty2 Plasma session.

### Wave 2a (parallel). Owner of `SPECS.md` and `docs/10-themes.md`: 2.2.

**2.1 Module and packages** (agent, config)
- Files: `modules/desktop/plasma/module.json`, `othala.toml` (`cli = ">=0.19.0"`, schema 7).
- What: plan-plasma.md sections 9 and 10, package list from V1. `requires: ["theme"]`,
  `emit: ["kde"]`.
- Verify: the config gate; `othala module show plasma` lists the packages, all from extra
  (`pacman -Si` each; a package missing from the official repositories fails the task).
- Status: done in config `ffc3d0e` (57 packages, all core or extra), with `emit: []` until 2.2 and a
  README for the readme check. The `othala.toml` bump moves to 1.7, since the gate runs against a
  0.18 build until then. Found: `kwallet-pam` needs a `pam_kwallet5` line in `/etc/pam.d/greetd`,
  which `system/etc/` does not ship yet; 2.7 adds it.

**2.2 The `kde` emitter** (agent, config)
- Files: `modules/desktop/plasma/emit/kde/` (new), `SPECS.md` (emitters), `docs/10-themes.md`
  (output table), `.ci/render-themes.sh` (add the kde render).
- What: plan-plasma.md section 6. `Othala.colors.j2` rendered twice (`Othala`, `OthalaAlt`), every
  `[Colors:*]` group and `[ColorEffects:*]` from the scheme's roles; `kdeglobals.j2` (fonts, icon
  theme, `ColorScheme` not set here) and `kcminputrc.j2` (cursor) as `merge = "kconfig"`; reload
  `plasma-colorscheme` then `kwin-reconfigure`.
- Verify: the config gate renders every shipped preset; in the tty2 session, `othala preset use`
  of a light and a dark preset repaints Dolphin and a GTK app (V2, V8).
- Status: done in config `0a93b8b`; the repaint check (V2, V8) waits for the user. Colours go
  through a new `rgb` template filter (cli `rgb` commit), so the config needs 0.19.0. Choices to
  revisit: the cursor is fixed at `breeze_cursors` 24 (no theme field for it), the smallest
  readable font is the UI size less 2, Selection is `primary` on `on_primary`.

**2.3 KWin, binds, rules, session** (agent, config)
- Files: `modules/desktop/plasma/merge/.config/` `kwinrc`, `kglobalshortcutsrc`, `kwinrulesrc`,
  `ksmserverrc`, `klipperrc`, `plasmanotifyrc`, `breezerc`.
- What: plan-plasma.md section 3. Binds translated from the hyprland module's `40-binds.lua`, rules
  from `50-rules.lua`, a table in the hand-back of what was dropped and why. `ksmserverrc`: start
  with an empty session. `kwinrc`: virtual desktops, night light, effects kept to the stock set,
  animation speed. Q3 decides how `kwinrulesrc` is owned.
- Verify: the config gate; in a throwaway HOME, `othala link` twice writes once.
- Status: done in config `21de7a4` (two links: 7 writes, then nothing). `kwinrulesrc` follows the
  Q3 recommendation, pending the user. `placement=5` (Centered) was corrected at merge from the
  name; KWin stores that rule as an integer. Not carried, with no stock way to bind an
  application without a service group: `Meta+Return` for KRunner (stays `Alt+Space`) and
  `Meta+Shift+Return` for foot. Live checks at the first login on it: `Meta+Shift+1..0` match on
  a US layout (KDE may want `Meta+!`), `Meta+Q` closes, `Meta+H/J/K/L` focus, the rules centre
  pavucontrol and the polkit prompt.

**2.4 Look-and-feel and panels** (agent, config)
- Files: `modules/desktop/plasma/home/.local/share/plasma/look-and-feel/dev.othala.desktop/`.
- What: plan-plasma.md section 7; `metadata.json`, `contents/defaults`, the layout script. One
  panel, at the top of the primary screen only (the user's choice 2026-11-25: the side screen has
  none), stock widgets only, none importing `org.kde.plasma.private.*`.
- Verify: `kpackagetool6 -t Plasma/LookAndFeel --show dev.othala.desktop` finds it after `link`;
  in the tty2 session `plasma-apply-lookandfeel -a dev.othala.desktop --resetLayout` builds the
  panels (main checks this at merge).
- Status: done in config `1be26f1`. Checked live: one panel, `top`, on screen 0 = 1920,0 1920x1080
  (DP-2, the primary); a new `Panel` with no `.screen` lands on the primary. `contents/defaults`
  names BreezeDark; setup applies the theme after it. SPECS.md 2.2 classifies `plasma` as stowed.

### Wave 2b, after 2.1 to 2.4

**2.5 setup and the CLI's plasma gates** (agent, cli)
- Files: `src/cmd/setup.rs`, `src/cmd/doctor.rs`, `src/doctor/checks.rs`, `src/doctor/tests.rs`,
  `docs/cli.md` (Setup).
- What: `Services` and `Defaults` gated on `plasma` when it is enabled (`hyprland` otherwise,
  until phase 4); new `Layout` step, gated on `plasma`, runs `plasma-apply-lookandfeel -a
  dev.othala.desktop --resetLayout` once, recorded in state so a re-run skips it; re-applying on demand is
  the plain `plasma-apply-lookandfeel` command in config `docs/20-plasma.md` (no `desktop` command). Image default `org.kde.gwenview.desktop` under `plasma`. Doctor:
  the Plasma session check of plan-plasma.md section 8.
- Verify: the CLI gate.
- Status: done (setup by a subagent, the doctor section by the main session). A Layout step that
  cannot apply (no session, no tool, no package yet) stays not done, so the next setup retries it.
  The doctor check is `plasmashell` running, not `XDG_CURRENT_DESKTOP`, as in `screens.rs`.

**2.6 othala actions as desktop entries** (agent, config)
- Files: `modules/desktop/plasma/emit/actions/` (new emitter: one `othala-preset-<name>.desktop`
  per shipped preset from the theme index, plus `othala-update.desktop`), `module.json` emit list.
- What: plan-plasma.md section 7. `Exec=` argv only, `Terminal=true` for `update`.
- Verify: the config gate; KRunner in the tty2 session finds "othala nord" (main checks at merge).
- Status: done in config `8f5ec90` by the main session, on a new `each = "preset"` in the CLI
  (the spec could not iterate presets). Written on theme apply like every output, so the entries
  appear at the first `preset use` or `theme reapply` with 0.19.0. The KRunner check waits for that.

**2.7 Greeter and docs** (agent, config)
- Files: `system/etc/greetd/config.toml`, `system/etc/pam.d/greetd` (new: the stock file plus
  `auth optional pam_kwallet5.so` and `session optional pam_kwallet5.so auto_start`),
  `modules/system/greeter/` (only if it names Hyprland),
  `docs/20-plasma.md` (new), `docs/01-bootstrap.md`, `docs/README.md`, `README.md`.
- What: greetd's `command` to `tuigreet --time --asterisks --remember --cmd 'startplasma-wayland'`,
  the comment block rewritten to match. `docs/20-plasma.md`: what the module sets, the binds table,
  floating and tiling, how to re-apply the layout, what to do when a merged key reverts.
- Verify: the config gate (link and readme checks).
- Note: the greeter file only reaches `/etc` through `othala system`, run in phase 3.
- Status: done in config `70e5978`, with SPECS.md section 2.4's file list brought up to date and
  the troubleshooting greeter entry rewritten.

### Wave 2c

**2.8 Config push** (main). Push config; no CLI release needed unless 2.5 landed after 0.19.0, in
which case release 0.19.1 and raise `cli`.

## Phase 3: switch this machine

**3.1 Switch** (main)
- `othala module add plasma`, `othala module rm hyprland shell` (or edit `local.toml`),
  `othala setup`, `othala system` (copies the greeter config, sudo). Reboot.
- Accept: greetd starts Plasma; panels from the layout; `othala preset use` of three presets
  repaints; binds of 2.3 work; `othala doctor` clean; `othala diff` shows no drift.
- Rollback: `othala system` with the previous `config.toml` from git, `module add hyprland shell`,
  reboot. Hyprland packages are still installed until 4.6.

**3.2 A week of use** (main). Note every missing bind, setting or revert in plan-plasma.md; small
fixes go to config directly, anything else becomes a task here before phase 4.

## Phase 4: removal

After 3.2. Wave 4a is parallel: config and CLI do not share files.

### Wave 4a (parallel). Owner of `docs/cli.md`: 4.2.

**4.1 Config without Hyprland and the shell** (agent, config)
- Files: `modules/desktop/hyprland/` and `modules/desktop/shell/` (removed),
  `docs/12-shell-backends.md` and `docs/20-hyprland.md` (removed), `docs/02-stow.md`,
  `docs/11-settings.md`, `docs/90-maintenance.md`, `docs/91-troubleshooting.md`,
  `docs/99-migration.md` (a dated entry), `SPECS.md`, `README.md`, `.ci/check-lua.sh`,
  `.ci/render-themes.sh`, `othala.toml`, `presets/` and `modules/tools/theme/` (`match_wallpaper`
  and matugen, Q5).
- What: plan-plasma.md section 9, Removed. `grep -rn 'hypr\|qt6ct\|uwsm\|astral\|quickshell'` is
  empty afterwards outside `docs/99-migration.md`.
- Verify: the config gate.

**4.2 CLI without Hyprland and the shell** (agent, cli)
- Files: `src/shell.rs`, `src/cmd/shell.rs` (removed), `src/cli.rs`, `src/cmd/mod.rs`,
  `src/repo.rs`, `src/compat.rs`, `src/paths.rs`, `src/context.rs`, `src/cmd/setup.rs`,
  `src/cmd/bootstrap.rs` (checkout of the shell), `src/cmd/display.rs`, `src/theme/screens.rs`,
  `src/hardware.rs`, `src/cmd/hardware.rs`, `src/desktop.rs` and `src/cmd/desktop.rs` (removed),
  `src/theme/stretch.rs` (removed, with `wallpaper_mode` `stretch` and its cache),
  `src/theme/matugen.rs` (removed, with `match_wallpaper`: Q5), `src/theme/` and `src/cmd/` where
  they read either,
  `src/theme/local_toml.rs`, `src/txn/ops/reload.rs`,
  `src/emit/spec.rs`, `src/doctor/checks.rs`, `src/module.rs` (`RENAMED`), `tests/` and
  `tests/fixtures/shell/` (removed), snapshots, `docs/cli.md`, `docs/contract.md` (removed),
  `README.md`.
- What: plan-plasma.md section 8, Removed, and every Hyprland branch phases 1 and 2 kept as a
  fallback. `RENAMED`: `hyprland` to `plasma`, `shell` to nothing. What stays true of
  contract.md moves into cli.md. `cli.rs:22`'s description says Plasma.
- Verify: the CLI gate; `grep -rn 'hypr\|shell_root\|SHELL_SCHEMA\|quickshell' src tests` empty.
- Accept: a `local.toml` naming `hyprland` and `shell` reads as `plasma` after `othala update`;
  one with `[input]` or `[idle]` warns once and applies the rest.

**4.3 Inter replaces Rubik** (agent, config)
- Files: `presets/aurora/preset.json`, `presets/daybreak/preset.json`,
  `presets/nocturne/preset.json`, `modules/tools/theme/module.json`.
- What: plan-plasma.md section 11. `fonts.ui` to `Inter`; `ttf-rubik-vf` leaves the theme module.
- Verify: the config gate; `othala theme check`.

### Wave 4b, after 4.2 and 4.3

**4.4 Snapshots** (agent, cli)
- Files: `src/theme/snapshots/` only.
- What: regenerate the emitter snapshots that name Rubik; the diff changes the font and nothing
  else.
- Verify: the CLI gate.

### Wave 4c

**4.5 Release and config push** (main). Release 0.20.0; config requires it.

**4.6 Clean the machine** (main, sudo, with the user)
- Remove the hyprland module's packages no longer needed (list from git history of
  `modules/desktop/hyprland/module.json` minus section 10's kept list) and `quickshell`, after the
  user reviews the `pacman -Rns` line. Remove `~/.config/hypr`, `~/.config/quickshell`,
  `~/.config/othala/astral.json`, `<state>/astral.json`, `<state>/clipboard.json`,
  `<state>/capture.json`, `~/.local/share/othala/shell`.
- Accept: `othala doctor` clean; Plasma session unchanged after a reboot.

## Phase 5: after use

Cut when phase 4 is done, from what 3.2 and later use show is missing.

**5.1 `othala kde capture`** (agent, cli). List keys in the KConfig files othala merges that
differ from the module's fragments, and keys set in System Settings in those files that no fragment
names, as a fragment to paste. Read-only.
