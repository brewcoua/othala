# Plan: KDE Plasma replaces Hyprland and the shell

Status: planned, nothing implemented. This page records the decisions taken (2026-11-25), the
research behind them, and what is still open or unverified. It spans the cli and the config, and
retires the shell repository. When a part lands, its contract moves to [cli.md](cli.md) or the
config repository's SPECS.md and the part is removed from here.
[plan-plasma-tasks.md](plan-plasma-tasks.md) cuts it into tasks.

Goals:

1. A desktop that does not break on upgrades: stock Plasma 6.8, configured, not extended.
2. Floating windows by default, tiled on demand.
3. othala keeps owning the look (schemes, presets, wallpaper, fonts) and the settings it writes
   today, applied to Plasma.
4. No third-party code in the session: official Arch repositories and our own code only.
5. Hyprland, the astral shell and the shell repository are deleted, not kept as a fallback.

## 1. Rules

**Official repositories only.** A package outside Arch's official repositories (the AUR, the KDE
Store, Get Hot New Stuff, a curl install) is not used. Reasons, from the 2026-11-25 research:

- The AUR had a malware wave in 2026: about 1,500 orphaned packages adopted and given malicious
  follow-up commits (Sonatype via [Privacy Guides](https://www.privacyguides.org/news/2026/06/12/around-1-500-aur-packages-compromised-with-rootkit-like-malware/));
  Arch froze adoption ([LWN](https://lwn.net/Articles/1086489/)). The July 2025 CHAOS RAT
  packages were an earlier case.
- Plasma has no sandbox for widgets, global themes, KWin scripts or effects. KDE's own statement
  after the March 2024 theme that ran `rm -rf`: third-party themes and widgets "can and will run
  arbitrary code" ([BleepingComputer](https://www.bleepingcomputer.com/news/linux/kde-advises-extreme-caution-after-theme-wipes-linux-users-files/)).
- Compiled KWin effects only load into the KWin they were built against, and break on every Plasma
  upgrade until rebuilt ([KDE Discuss](https://discuss.kde.org/t/installed-desktop-effects-missing-from-system-settings-plasma-6-6-4/46220)).
  Widgets importing `org.kde.plasma.private.*` broke on 6.6 ([KDE Discuss](https://discuss.kde.org/t/some-widgets-applets-broken-after-update-to-6-6/44466)).

The same rule applies to new Rust crates: a crate added to the CLI is vetted (maintainers, cadence,
`cargo deny`) and avoided when a few lines or an official tool do the job.

**Stock first.** A Plasma feature is configured before anything is written for it. What othala
writes is configuration in KDE's own formats, through public interfaces: KConfig files,
`plasma-apply-*`, `qdbus6`, `kscreen-doctor`, a look-and-feel package.

## 2. Add-ons considered

Checked 2026-11-25 (`pacman -Si`, AUR RPC, the upstream repositories, the AUR PKGBUILDs).

| Candidate | Source | Verdict | Instead |
|---|---|---|---|
| Krohnkite, Polonium, Karousel, HyprKwin | AUR or KDE Store; Polonium is dead, Karousel has no multi-screen | No | Stock floating, Quick Tile, Custom Tiling (section 3) |
| KDE-Rounded-Corners | AUR `-git`, `sha256sums=SKIP`, builds upstream HEAD; one main author (656 of ~700 commits); compiled into KWin | No | Breeze's rounded corners; the 6.8 window rule for client-side-decorated windows |
| Better Blur DX | AUR, compiled into KWin; fork of an archived project | No | KWin's own blur |
| Klassy | AUR at 6.7.3 against Plasma 6.8.2; no licence detected by GitHub; compiled | No | Breeze, configured |
| Plasma Panel Colorizer | AUR; C++ plugin plus a Python D-Bus helper; runs commands through the executable engine; one main author | No | Stock panel options, the scheme's colours |
| Kurve (audio visualizer) | AUR; runs `bash -c` with cava | No | Dropped |
| Plasmusic Toolbar | AUR; imports `org.kde.plasma.private.mpris` | No | Stock Media Player widget |
| Application Title Bar | AUR | No | Stock window title and buttons |
| Kvantum | extra | No; rejected before (config SPECS.md) | Breeze |
| kde-material-you-colors | AUR | No | matugen (extra), already used for `aurora` |

None of the AUR candidates ship signed releases.

## 3. Windows

Floating is KWin's default; nothing is configured to get it. Tiling is per window, on demand:

- Quick Tile: Meta+arrows snap the active window to a half or a quarter.
- Custom Tiling: a per-screen zone layout edited with Meta+T; Shift while dragging drops a window
  into a zone.
- Window rules (`kwinrulesrc`) carry what Hyprland's `50-rules.lua` does today.

Hyprland's binds (`40-binds.lua`) are translated to `kglobalshortcutsrc`: launcher (KRunner), lock,
session, clipboard (Klipper), screenshot (Spectacle), virtual desktops, move to desktop, close,
fullscreen, Quick Tile. Groups, the scratchpad and the resize submap have no stock equivalent and
are dropped.

## 4. What replaces astral

| astral | Plasma, stock |
|---|---|
| Bar, tray, workspaces, title, clock | A Plasma panel: Kickoff or launcher button, pager, task manager, tray, clock |
| Launcher, `>` commands, qalc | KRunner (calculator built in); othala's actions as `.desktop` files (section 7) |
| Notifications, DND, OSD | Plasma notifications and OSD |
| Lock screen | kscreenlocker (KWin has no ext-session-lock, so astral's lock could not stay anyway) |
| Control centre, settings app | System tray, System Settings |
| Clipboard with pins | Klipper |
| Capture overlay | Spectacle (6.8 records system audio) |
| Image viewer | Gwenview |
| Night light, power profiles, idle | Built in (`kwinrc` night light, powerdevil) |
| Wallpaper preview | System Settings; `othala theme wallpaper` still applies |
| Game mode, airplane mode | `gamemode` (extra); the tray's airplane toggle |

Dropped: lyrics, bongocat, cava, the frame drawers, the workspaces dashboard tab.

## 5. Configuration: KConfig merge

Plasma rewrites its rc files as it runs, so they cannot be links into the checkout; the same
problem the `merge/` directory solves for JSON ([cli.md](cli.md#the-linker), Merged JSON files). Decided: `merge/` also takes
KConfig files. A file under `merge/` whose name does not end in `.json` is a KConfig fragment:
every key it sets is written into `~/<path>`, in its group, and every other group and key is left
alone. This is plasma-manager's default mode, without Nix and without shelling out to
`kwriteconfig6`.

The KConfig subset the merge reads and writes:

- groups `[Group]` and nested groups `[Group][Sub]`;
- `key=value` lines, values kept as written (KConfig's escapes are not interpreted, only carried);
- comments and blank lines in the target are kept.

Rejected in a fragment: `$`-flags (`[$i]`, `[$e]`, `key[$i]`), localised keys (`key[fr]`), keys
outside a group. An immutable marker in the target makes the merge fail with the file and key
named, since KConfig would ignore the write.

Theme-derived keys (fonts, icon theme, cursor, accent, the colour scheme name) need the same merge
from an emitter, so an emitter output takes `merge = "kconfig"`: the rendered text is a fragment
merged into the target instead of replacing it.

Which running program sees a change: KWin rereads on `qdbus6 org.kde.KWin /KWin reconfigure`;
`kglobalshortcutsrc` is read by kglobalacceld at start (a running session picks binds up at next
login, unverified whether a reload exists, V4). Applications read `kdeglobals` at start, except
what the colour-scheme apply broadcasts.

## 6. Theming

| Output | How |
|---|---|
| Colour scheme | New `kde` emitter renders `~/.local/share/color-schemes/Othala.colors` and `OthalaAlt.colors` from one template. Hook `plasma-colorscheme` applies whichever is not active: `plasma-apply-colorscheme` with the active name is a no-op ([plasmalust](https://github.com/sonatadev/plasmalust) does the same). |
| Fonts (`fonts.ui`, `fonts.mono`, size), icons, cursor, accent | `kdeglobals` and `kcminputrc` fragments from the `kde` emitter (`merge = "kconfig"`) |
| Qt apps | Follow `kdeglobals`. The `qt` emitter and qt5ct/qt6ct go; `QT_QPA_PLATFORMTHEME` is not set (Plasma sets `kde`). |
| GTK apps | kde-gtk-config (extra) syncs Breeze GTK with the colour scheme. The `gtk` emitter goes, if V2 holds. |
| Window decoration, Plasma style | Breeze, options in `kwinrc` and `breezerc` fragments |
| Wallpaper | Hook `plasma-wallpaper`: `plasma-apply-wallpaperimage` for one image; a stretched wallpaper is cut per screen (`stretch.rs`) and set per screen (V5) |
| Terminal and tools | Unchanged: foot, tmux, nvim and the rest keep their emitters |

The greeter (greetd, tuigreet) keeps its stock look, as today.

## 7. Panels and othala's actions

The panel layout is a look-and-feel package of our own in the plasma module,
`dev.othala.desktop`, linked to `~/.local/share/plasma/look-and-feel/`. Its
`contents/layouts/org.kde.plasma.desktop-layout.js` builds the panels with Plasma's scripting API,
and `plasma-apply-lookandfeel -a dev.othala.desktop --resetLayout` applies it. That is the stock
path global themes use; the package holds no executable code beyond that layout script (V6).
Applying it replaces the current panels, so `setup` applies it once and a later re-apply is an
explicit command.

othala's actions in KRunner: the plasma module generates `~/.local/share/applications/othala-*.desktop`
entries (`Exec=othala preset use <name>` and the like, one per shipped preset, plus `othala
update`). KRunner and Kickoff find them as applications. Rejected: a KRunner D-Bus runner in the
binary, which needs a D-Bus crate (`zbus` and its tree) for what `.desktop` files already give.

## 8. The CLI

Changed:

| Part | Today | After |
|---|---|---|
| `merge/` | JSON only (`src/merge.rs`) | JSON and KConfig (section 5) |
| Emitter outputs | Replace the target | Also `merge = "kconfig"` |
| Reload hooks (`src/txn/ops/reload.rs`) | `hyprctl-reload`, `hyprpaper`, ... | Adds `kwin-reconfigure`, `plasma-colorscheme`, `plasma-wallpaper`; the Hyprland two go |
| `desktop` `[input]`/`[idle]` (`src/desktop.rs`) | `hypr-input.lua`, `hypridle.conf` | The same keys written to `kcminputrc`, `kxkbrc`, `powerdevilrc`, `kscreenlockerrc` (mapping from V3) |
| `display` (`src/cmd/display.rs`, `src/theme/screens.rs`) | `hyprctl monitors` | `kscreen-doctor -j` and `kscreen-doctor output.<n>.*`; `--unbind` goes |
| `hardware` (`src/hardware.rs`) | `generated/hypr-hardware.lua` | `~/.config/environment.d/90-othala-hardware.conf` (`KWIN_DRM_DEVICES` replaces `AQ_DRM_DEVICES` in the comment; NVIDIA variables as today) |
| `setup` | Steps `Shell`, `Services` and `Defaults` gated on `shell` and `hyprland` | `Shell` goes; `Services` and `Defaults` gated on `plasma`; a `Layout` step applies the look-and-feel once |
| `doctor` | Hyprland backend check | Plasma session check (`XDG_CURRENT_DESKTOP=KDE`, `kwin_wayland` running) |

Removed: the shell checkout (`Checkout::Shell`, `OTHALA_SHELL_ROOT`, `OTHALA_SHELL_REPO`,
`SHELL_SCHEMA`), `src/shell.rs`, `src/cmd/shell.rs`, `emit --stdin` preview for the shell, the
shell profile's `image_apps` (the image default becomes `org.kde.gwenview.desktop`),
`tests/fixtures/shell/`. [contract.md](contract.md) is the CLI-shell contract; with no shell, what
stays true of it (checkouts, compat, state files) moves to [cli.md](cli.md) and the page goes.

The `RENAMED` map gets `hyprland` to `plasma` and `shell` to nothing, so `othala update` rewrites
an old `local.toml`.

Config's schema rises to 7 with the KConfig merge (a new data format).

## 9. The config

New `modules/desktop/plasma`:

```text
modules/desktop/plasma/
├── module.json            # packages (section 10), emit ["kde"], requires ["theme"]
├── emit/kde/              # Othala.colors.j2, kdeglobals.j2, kcminputrc.j2, emit.toml
├── merge/.config/         # kwinrc, kglobalshortcutsrc, kwinrulesrc, klipperrc, plasmanotifyrc,
│                          # ksmserverrc, breezerc, powerdevilrc (baseline only)
└── home/.local/share/
    ├── plasma/look-and-feel/dev.othala.desktop/   # metadata.json, contents/defaults, layout .js
    └── applications/                              # generated by an emitter or setup, see task 2.6
```

`system/etc/greetd/config.toml`: `--cmd 'startplasma-wayland'` in place of
`--cmd 'uwsm start -- hyprland.desktop'`. greetd stays rather than Plasma Login Manager (extra,
6.8.2): it is configured and mature, and PLM only became KDE's default in 6.6.

Removed: `modules/desktop/hyprland`, `modules/desktop/shell`, `docs/12-shell-backends.md`,
`docs/20-hyprland.md` (replaced by `docs/20-plasma.md`), the Hyprland parts of `.ci/` (Lua checks
of hypr files, the hypr renders in `render-themes.sh`), the `gtk` and `qt` emitters.

## 10. Packages

From extra: a curated subset of `plasma-meta`'s dependencies (V1 settles the list; at least
`plasma-desktop`, `kwin`, `kscreen`, `powerdevil`, `plasma-nm`, `plasma-pa`, `bluedevil`,
`kde-gtk-config`, `breeze-gtk`, `xdg-desktop-portal-kde`, `kdeplasma-addons`, `plasma-systemmonitor`,
`plasma-firewall`),
plus `spectacle`, `gwenview`, `dolphin`, `ark`, `gamemode`, `papirus-icon-theme`. Kept from the
hyprland module where still used: `bluez`, `bluez-utils`, `networkmanager`, `power-profiles-daemon`,
`ddcutil`, `playerctl`, `wl-clipboard`, `xdg-utils`.

`sync` never removes packages: Hyprland's are removed by hand after the switch (task 4.6).

## 11. AUR inside othala

Today othala installs one AUR package, `ttf-rubik-vf` (`modules/tools/theme/module.json`): the
`fonts.ui` of the `aurora`, `daybreak` and `nocturne` presets, read by the hypr and hyprlock
emitters, librewolf and astral. The terminal font is `fonts.mono`, JetBrainsMono Nerd Font, from
extra, and stays. Decided (2026-11-25): `fonts.ui` becomes Inter (`inter-font`, extra, already in
the theme module), which the `kde` emitter also sets as Plasma's UI font; `ttf-rubik-vf` goes.

The CLI keeps its AUR support (the `aur` field, paru, bootstrap's `Helper` step), unused by any
module: decided (2026-11-25) as a mechanism worth having, not a source the config draws on.

## 12. Verification on a real session (phase 0)

Unverified until checked on this machine, in a Plasma session started next to Hyprland:

| # | Question |
|---|---|
| V1 | Settled 2026-11-25: all of `plasma-meta`'s dependencies except `discover`, `flatpak-kcm` (store), `union` (tech preview), `plasma-login-manager` (greetd stays), `aurorae` (store decorations only), `krdp`, `plasma-welcome`, `oxygen`, `oxygen-sounds`, `breeze-grub`, `plasma-keyboard`, `drkonqi`, `plasma-browser-integration`, `kup` (snapper covers it), `plasma-thunderbolt` (no Thunderbolt). Kept by choice: `print-manager`, `kwallet-pam` with `ksshaskpass` (needs a `pam_kwallet5` line in greetd's PAM stack), `plasma-vault`. |
| V2 | Does a GTK 3 and a GTK 4 app follow a custom `.colors` through kde-gtk-config, with no `gtk.css` of ours |
| V3 | The KConfig file, group and key for each of the 15 `[input]`/`[idle]` keys (`docs/cli.md#desktop-settings`), read back with `kreadconfig6` after setting them in System Settings |
| V4 | Do kglobalacceld and KWin pick up `kglobalshortcutsrc` and `kwinrulesrc` changes without a relogin, and with which call |
| V5 | `plasma-apply-wallpaperimage` scope (all screens?), and setting one image per screen through the scripting API |
| V6 | A look-and-feel package with only a layout script and defaults: does `plasma-apply-lookandfeel --resetLayout` build the panels as written |
| V7 | Read side settled 2026-11-25: `kscreen-doctor -j` gives `.outputs[]` with `name`, `id`, `connected`, `enabled`, `priority` (1 is primary), `pos`, `scale`, `currentModeId`, `rotation`. A third connected output, `HDMI-A-2`, is the KVM controller, disabled, and stays out of the layout (`display` must not enable it). Setting primary, position and mode not yet checked. |
| V8 | Does writing `kdeglobals` `[Colors:*]` through the alternate-name apply repaint running Qt and GTK apps |
| V9 | Custom Tiling: layouts per screen, the Shift-drag drop, and the Meta+T editor on 6.8.2 |
| V10 | Does KWin rewrite a merged key on exit (a key we own reverting is a merge bug or a KWin default to set elsewhere) |
| V11 | Settled 2026-11-25: KWin renders on the RX 9070 (card1, `boot_vga` 1) with no variable set, and all three outputs are on that card. `KWIN_DRM_DEVICES` is only named in the comment for machines that need it. |

Results go into this page, replacing the question with the answer and the date.

## 13. Open

- **Q3.** `kwinrulesrc` lists rules by id in `[General] rules=`. Owning that key drops rules added in
  System Settings at the next `link`; not owning it means our rules need their ids listed by hand.
  Decide after V4.

Settled 2026-11-25: Q1 and Q2 in section 11; Q4, the shell repository on GitLab, handled by the
user.

## 14. Firewall

Added 2026-11-25. No firewall runs on this machine today, and t3code listens on `0.0.0.0:3773`.
Independent of Plasma: it lands in phase 1, before the switch.

firewalld (extra), not ufw: native nftables backend, Fedora's default (the same tool on both
distributions othala targets), zones bound to interfaces and NetworkManager connections, and the
D-Bus API `plasma-firewall` (extra) uses for System Settings → Firewall.

| Zone | Bound to | Incoming allowed |
|---|---|---|
| `public` (default) | any interface or connection not bound elsewhere: unknown Wi-Fi, a new cable | `dhcpv6-client`, `mdns` (printer discovery for print-manager) |
| `home` (stock zone, our services) | NetworkManager connections the user marks as home, per machine: `nmcli connection modify '<name>' connection.zone home` | `dhcpv6-client`, `mdns`, `t3code` |
| `netbird` (new) | interface `wt0`, NetBird's default name (V12) | `ssh`, `t3code` |

Everything else incoming is rejected; outgoing is allowed; ICMP echo stays allowed; denied packets
are not logged (`LogDenied=off`, firewalld's default). ssh is reachable over NetBird only, as the
user asked; on this machine the wired connection (`Wired connection 1`) is marked `home`, so the
phone reaches t3code on the LAN.

Files, copied root-owned by `othala system` like greetd's (config's `system/etc/`):

- `firewalld/firewalld.conf` is not shipped: the stock one already has `DefaultZone=public`.
- `firewalld/zones/public.xml`, `home.xml`, `netbird.xml`.
- `firewalld/services/t3code.xml`: `3773/tcp`.

`firewalld` joins `modules/system/base` (its description already covers "security and network
basics"); `firewalld.service` joins `UNITS` in `src/system.rs`, enabled, not started, like the rest.
`plasma-firewall` joins the plasma module's packages.

| # | Question |
|---|---|
| V12 | NetBird's interface name on this machine once `netbird@` runs (`ip -br link`); `wt0` unless set otherwise |
