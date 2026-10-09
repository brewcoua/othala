# Shell backends

A backend is a whole shell implementation — bar, launcher, notifications, lock. This axis is the
escape hatch from lock-in, and it changes rarely. It is not the switcher: a *theme* changes what
the desktop looks like, a *backend* changes what draws it.

```sh
othala shell list        # backends, marking the active one
othala shell show        # what is active and what it provides
othala shell use minimal
othala shell restart
othala shell stop
```

Two ship: `astral` (Quickshell, primary) and `minimal` (waybar, fuzzel, mako, hyprlock).

## Anatomy

```
shells/<name>/
├── profile.json     # what it is, what it needs, how to start it
├── emit/<app>/      # optional: emitters only this backend needs
└── stow/            # its own stow directory, one package per entry
```

The implementation lives *inside* the stow directory rather than beside it, so the files that
run are the files in the checkout — for astral, `stow/astral/.config/quickshell/astral/`, which
is what `qs -c astral` resolves to. Editing a QML file and restarting the shell needs no copy
step.

`profile.json`:

| Key | Meaning |
|---|---|
| `name`, `description` | What `othala shell list` prints |
| `components` | Which of bar, launcher, notifications, osd, lock, session, switcher, dashboard, utilities it provides |
| `packages` | `packages/<name>.json` manifests it needs |
| `stow` | Its stow packages. Defaults to every directory in its `stow/` |
| `start`, `stop`, `reload` | Lists of steps, each an argv run without a shell: `["qs", "-c", "astral"]`, or `{"run": [...], "may_fail": true}` for one whose failure is expected and not worth a warning. Best-effort: none of them may fail a switch |
| `programs` | Entries for the `othala` table in `hyprland.lua`, replacing the defaults |
| `layer_rules` | `hl.layer_rule` entries matching the backend's own layershell namespaces |
| `replaces` | Applications that must not run alongside it |

## Switching

`othala shell use <name>`:

1. unlinks the old backend's packages — exactly the links that point into them, so the swap
   leaves no orphans;
2. links the new one's packages, with the same backups as `othala link`;
3. regenerates `~/.local/state/othala/generated/hypr-shell.lua`;
4. `hyprctl reload`, then rebuilds `~/.local/share/applications/mimeinfo.cache` with
   `update-desktop-database`, because GIO, and so Thunar's "Open With", reads a backend's desktop
   entries through that cache;
5. runs the new backend's `start`.

`hypr-shell.lua` is the **only** place Hyprland learns which shell is running, which keeps
`hyprland.lua` and `conf.d/` backend-agnostic. It is written from `profile.json` and holds three
things: the `othala` table overrides, the layer rules, and one `hl.on("hyprland.start", …)` that
runs `start`. That handler does not displace the one in `conf.d/60-autostart.lua` — Hyprland
keeps a vector of callbacks per event and runs all of them.

It is written by `othala shell use`, not by an emitter, because it changes when the backend
changes and emitters run on every theme switch.

Nothing in `stow/hypr/`, `themes/`, `schemes/` or `emit/` changes when the backend does. If a
backend needs one of them edited, the abstraction has sprung a leak.

## astral

Quickshell and QML, run as `qs -c astral`. Three directories under `shell.qml`:

- **`services/`** — singletons, and the only things that talk to the outside world: `Theme` (the
  resolved state), `Hypr`, `Audio` (PipeWire), `Battery` (UPower), `Brightness`
  (`brightnessctl` for a backlight, else `ddcutil` over DDC/CI), `Players` (MPRIS), `Apps` (desktop entries), `Notifs` (with do not
  disturb, kept across restarts in `~/.local/state/othala/astral.json`), `Network` (`nmcli`), `Bluetooth` (BlueZ, with
  `bluetoothctl` as its pairing agent), `Monitors` (`hyprctl`), `Power` (power
  profiles, idle inhibition), `NightLight` (`hyprsunset`), `Airplane` (`rfkill`), `GameMode` (`hyprctl`), `Clipboard` (`cliphist`, with pins kept in `~/.local/state/othala/clipboard.json`), `Capture` (`grim` for screenshots, `gpu-screen-recorder` for recordings, with the audio toggles kept in `~/.local/state/othala/capture.json`; a click on its "saved" notification shows the file in the file manager), `Viewer` (the picture the image viewer shows, its siblings and its properties, read with `magick identify`), `SysStats` (`/proc`, hwmon, `nvidia-smi`, `top`), `Weather` (ip-api.com for the place,
  Open-Meteo for the forecast), `Cava` (the `cava` spectrum), `Lyrics` (lrclib.net), `Session`, `Ui`
  (what is currently open) and `Themes` (the catalogue, and the only place the shell runs the
  CLI). No module reaches past them.
- **`components/`** — `StyledText`, `Glyph` and `Icons` (Material Symbols
  ligatures), `Surface`, `BarPill`, `Chip`, `Slider`, `StateLayer`, `ToolBar`, `ToolButton`, `ToolDivider`, `Anim` and `CAnim`.
- **`modules/`** — `drawers/` (one full-screen window per monitor: a frame around the screen
  whose widest side is the bar, with panels such as the notification centre sliding out of
  it), `bar/` (contents from `layout.bar_modules`, and the popouts that a click on the status
  icons, the active window, the player, the power button or a tray item's right click opens
  beside the bar; a popout near the top or bottom of the bar sits in that corner of the frame.
  Nothing opens on hover except the dashboard, and nothing closes when the pointer leaves: a
  click outside, Escape or the same click again does), `dashboard/` (tabs: an overview of user, weather,
  time, month, load and what is playing, with caelestia's `assets/bongocat.gif` drumming at the
  tempo `Cava` hears; media with a player picker, a spectrum ring and synced
  lyrics; CPU and GPU with temperatures, memory, disk, network and the busiest processes; every
  workspace with live window pictures, where a window dragged onto another workspace moves
  there; and the week's weather. Opened from the clock or by hovering the middle of the top edge, on every monitor),
  `utilities/` (the control centre, in the popout beside the bar: sliders; tiles for
  network, Bluetooth and the power profile beside icon toggles for do not disturb, night light,
  keep awake, the microphone, airplane mode (every radio blocked through rfkill) and game mode
  (Hyprland's animations, blur and shadows off and windows opaque, until it is turned off or
  Hyprland reloads its configuration, a theme change included); pages for wired, VPN and Wi-Fi networks, Bluetooth with pairing, audio devices
  and power, a tile opening `displays/`, and the session actions at its foot; opened from the power module or
  with its key, while a status icon opens one of its pages alone),
  `displays/` (the displays settings, a modal over the focused monitor: drag-to-arrange, mode, refresh rate, scale, rotation, mirror, VRR, 10-bit, colour management, the primary, workspace bindings and Identify; Apply reverts after 15 seconds unless kept, [20-hyprland](20-hyprland.md#monitors)),
  `clipboard/` (the clipboard history, at the pointer on the monitor under it: pins first, then what `cliphist` kept, filtered as you type; picking one copies it back, without pasting),
  `capture/` (on `Print`: every monitor frozen and dimmed, a toolbar for a region, a window or a whole screen, as a photo or a video, with desktop audio and the microphone for a video; a photo is copied and saved to `~/Pictures/Screenshots`, a video goes to `~/Videos/Recordings`, and a pill in the bar stops it, as `Print` does), `viewer/` (the image viewer: a window of its own, tiled like any other, opened by the `astral-images` desktop entry; it zooms, pans and rotates, with an overview of the whole picture in the corner while zoomed in, walks the other pictures in the folder, and shows the file's properties and EXIF tags in a side panel),
  `launcher/` (applications, and the `>` commands that are the switcher, [11-switcher](11-switcher.md)), `notifications/` (toasts that slide in from the edge and swipe away sideways, and the centre: one group per application, the newest three of each until expanded, cleared in a sweep, opened from the bell or with its key; a click on a notification's body invokes its `default` action), `wallpaper/` (the switcher's wallpaper preview), `osd/` (volume, microphone and
  brightness sliders for a moment after a change, and a meter over the lock screen), `lock/`.


Colours, shape, layout and fonts arrive from `~/.local/state/othala/theme.json` at runtime,
through a `FileView` with `watchChanges`, so a theme switch needs no QML reload.
`services/Theme` is the only file that reads it, and nothing else in the shell names a colour,
a radius or a font. All of the shell's text is set in the theme's `fonts.mono`. The one font it
names is the icon font, Material Symbols Rounded, which belongs to the shell rather than the
theme — icons are its ligatures, so no other family could draw them — and ships in
`packages/shell-astral.json`.
Every window maps transparent and draws its own background: a surface that maps opaque can
never become translucent afterwards, and the theme has not been read when the first window
appears.

Hyprland reaches the shell over Quickshell's IPC:

```sh
qs ipc -c astral show                      # what it can call
qs ipc -c astral call launcher toggle
qs ipc -c astral call launcher themes     # the launcher on `>theme `
qs ipc -c astral call audio raise
```

Targets are `launcher`, `notifications`, `dashboard`, `utilities`, `clipboard`, `capture`, `viewer`, `session`, `lock`,
`audio` and `brightness`. `launcher themes` is the switcher's key. The media keys route through `audio` and `brightness` rather than straight to
`wpctl` so the OSD sees the change. Locking is exposed; unlocking deliberately is not — the only
way out of the lock screen is the PAM stack.

Layer surfaces are namespaced `astral-drawers` (the frame, the bar, and everything that slides
out of it: panels, launcher, toasts, popouts, sliders), `astral-border` (the frame's exclusive
zones), `astral-osd` (the lock-screen meter, its own window so it can show above the lock),
`astral-capture` (the capture overlay, one per monitor, above everything) and
`astral-wallpaper` (the switcher's wallpaper preview, on the bottom layer), which is what `layer_rules` matches on. Layer blur is still gated by
`decoration:blur:enabled`, so the theme's `shape.blur` governs it.

No `caelestia-cli`, no caelestia IPC, no vendored QML. That constraint is why this project
exists.

## minimal

waybar, fuzzel, mako and hyprlock: four separate programs, no shell of its own. Its purpose is
to prove the abstraction is real, and it was built after astral worked, so it had to fit an
existing design rather than shape one.

It provides bar, launcher, notifications and lock. No OSD, no session menu, no switcher — under
this backend a theme changes with `othala theme use` from a terminal, which is the same path the
CLI already has to support headlessly.

Three of its four programs are the ones every machine has anyway: `fuzzel`, `mako` and
`hyprlock` are what `othala.menu` and `othala.lock` run with no backend installed, and their
emitters in `emit/` already render for every theme. So `minimal` declares no `programs` at all —
its keybinds are the defaults in `hyprland.lua`, and the file `othala shell use` writes for it
contains only waybar's layer rule and its start hook.

waybar is the genuinely new part, and what makes this a real test:

- `~/.config/waybar/style.css` is generated whole. It is GTK 3 CSS, which has `@define-color`
  but no `var()`, so a radius or a font size cannot be reached through a variable.
- `~/.config/waybar/config.jsonc` is generated too, but holds only what the theme decides — edge,
  height, spacing, margins — and pulls in the hand-written
  `shells/minimal/stow/waybar/.config/waybar/modules.jsonc`, which says what the bar shows and
  names no colour. waybar's `include` takes an absolute path, and a generated file is free to
  spell one.
- Both are written by the emitter in `shells/minimal/emit/waybar/`, which reloads waybar with
  `SIGUSR2`.
- waybar's bar here is horizontal only: a theme whose bar is on the left or right, such as
  `aurora`, gets it along the top.

Adding this backend required no edit to `stow/hypr/`, `themes/`, `schemes/` or `emit/`. The one
change outside `shells/` was to the theme engine, which learned that a backend may ship emitters —
a generalisation of the mechanism, not a mention of `minimal`.

## Writing a new one

1. `shells/<name>/profile.json`. Declare `components` honestly: a component you do not provide
   falls back to the default program, and one you claim and do not have is a dead keybind.
2. `shells/<name>/stow/<pkg>/…` mirroring `$HOME`, as in [`02-stow.md`](02-stow.md). No colour,
   radius or font in any of it.
3. `packages/<name>.json` for what it needs.
4. If it drives programs that need repainting, `shells/<name>/emit/<app>.sh` — the same emitter
   contract as [`10-themes.md`](10-themes.md), and `.ci/render-themes.sh` will run it against every
   theme automatically.
5. `replaces` for anything that must not run alongside it. `othala doctor` reports a conflict;
   two notification daemons is the case worth naming, because neither can detect the other and
   the only symptom is notifications going somewhere nobody is looking.
6. `othala shell use <name>`, then `othala doctor`.

If any step required editing something outside `shells/` and `packages/`, that is the finding —
write it down rather than working around it.
