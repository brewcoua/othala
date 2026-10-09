# astral

The Quickshell desktop shell: what it draws, how a click becomes a theme change, and how Hyprland talks to it. Read this before changing a service, a module or a launcher command.

Related documents:

- [contract.md](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/contract.md): the state files the shell reads, the `othala` commands it calls, the `profile.json` format.
- [cli.md](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md): what those commands do, including how `othala shell use` installs a backend and how the catalogue is built.
- [SPECS.md](https://gitlab.com/futharkd/othala/config/-/blob/master/SPECS.md) in the config repository: the theme schema, the role vocabulary and the wallpaper modes the shell displays.
- The config repository's `docs/12-shell-backends.md`: writing another backend.

## Shape

astral is Quickshell and QML, started as `qs -c astral` by the `start` step in `shells/astral/profile.json`. It is a frame around the screen whose widest side is the bar, with everything else sliding out of it.

```
shells/astral/
├── profile.json                 # packages, start/stop/reload, programs, layer rules
└── stow/astral/.config/quickshell/astral/
    ├── shell.qml
    ├── services/                # astral's own singletons (Style)
    ├── components/              # the bar's own widgets (BarPill, Tool*)
    └── modules/                 # one directory per surface
lib/                             # the common QML library: Othala, StateFile, Util, services/, launcher/, components/
```

The singletons that talk to the outside world are in `lib/services/`, and `lib/Othala.qml` owns the state directory and the one queue through which the shell runs the `othala` binary. The library is being extracted from astral; if a path below does not exist, look in `lib/`.

The implementation is inside the stow directory, so the files that run are the files in the checkout. Editing a QML file reloads the running shell; if the reload count in `qs log -c astral` does not rise, restart `qs`.

## Services

Singletons, and the only things that talk to the outside world. No module reaches past them.

| Service | Talks to |
|---|---|
| `Theme` | `~/.local/state/othala/theme.json`, the resolved state |
| `Settings` | `~/.config/othala/<shell>.json`, the shell's own settings |
| `Appearance` | `themes.json`, the catalogue, and the only place the shell runs the CLI |
| `Hypr`, `Monitors`, `GameMode` | `hyprctl` |
| `Audio` | PipeWire |
| `Battery` | UPower |
| `Brightness` | `brightnessctl` for a backlight, else `ddcutil` over DDC/CI |
| `Players` | MPRIS |
| `Apps` | desktop entries |
| `Notifs` | the notification bus; do not disturb is kept across restarts in `~/.local/state/othala/astral.json` |
| `Network` | `nmcli` |
| `Bluetooth` | BlueZ, with `bluetoothctl` as its pairing agent |
| `Power` | power profiles, idle inhibition |
| `NightLight` | `hyprsunset` |
| `Airplane` | `rfkill` |
| `Clipboard` | `cliphist`; pins are kept in `~/.local/state/othala/clipboard.json` |
| `Capture` | `grim` for screenshots, `gpu-screen-recorder` for recordings; audio toggles are kept in `~/.local/state/othala/capture.json`; a click on its "saved" notification shows the file in the file manager |
| `Viewer` | the picture the image viewer shows, its siblings and its properties, read with `magick identify` |
| `SysStats` | `/proc`, hwmon, `nvidia-smi`, `top` |
| `Weather` | ip-api.com for the place, Open-Meteo for the forecast |
| `Cava` | the `cava` spectrum |
| `Lyrics` | lrclib.net |
| `Session`, `Ui` | the session actions; what is currently open |

`astral.json`, `clipboard.json` and `capture.json` belong to the shell; the CLI never writes them ([contract.md](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/contract.md) section 6).

## Components and modules

`components/` holds the bar's own widgets: `BarPill`, `ToolBar`, `ToolButton`, `ToolDivider`. The shared widgets (`StyledText`, `Glyph` and `Icons` with its Material Symbols ligatures, `Surface`, `Chip`, `Slider`, `Switch`, `StateLayer`, `Anim`, `CAnim` and the rest) are in `lib/components/`, imported as `qs.lib.components`.

### The Style contract

`lib/components/` styles itself through `Style` (`import qs.services`) and the lib `Theme`, so every shell that uses it provides `services/Style.qml` with:

- `edge` (`left`, `right`, `top` or `bottom`, from `Settings.bar.edge`) and `vertical` (`edge` is left or right)
- `iconFont`, `iconSize`, `iconSizes.normal`, `ink(size)`, `innerRadius()`
- `padding.{small,normal,larger}`, `spacing.{small,normal}`, `rounding.{small,normal}`, `fontSizes.small`
- `anim.durations.{small,normal,expressiveFast,expressiveDefault,expressiveSlow}`
- `anim.curves.{standard,expressiveFastSpatial,expressiveDefaultSpatial,expressiveSlowSpatial}`, each a bezier control-point list for `easing.bezierCurve`

`modules/`, one directory per surface:

- `drawers/`: one full-screen window per monitor, the frame, with panels such as the notification centre sliding out of it.
- `bar/`: contents from `bar.modules` of the settings file, and the popouts that a click on the status icons, the active window, the player, the power button or a tray item's right click opens beside the bar. A popout near the top or bottom of the bar sits in that corner of the frame. Nothing opens on hover except the dashboard, and nothing closes when the pointer leaves: a click outside, Escape or the same click again does.
- `dashboard/`: tabs for an overview (user, weather, time, month, load and what is playing, with `assets/bongocat.gif` drumming at the tempo `Cava` hears), media (a player picker, a spectrum ring and synced lyrics), CPU and GPU with temperatures, memory, disk, network and the busiest processes, every workspace with live window pictures (a window dragged onto another workspace moves there), and the week's weather. Opened from the clock or by hovering the middle of the top edge, on every monitor.
- `utilities/`: the control centre, in the popout beside the bar. Sliders; tiles for network, Bluetooth and the power profile beside icon toggles for do not disturb, night light, keep awake, the microphone, airplane mode (every radio blocked through rfkill) and game mode (Hyprland's animations, blur and shadows off and windows opaque, until it is turned off or Hyprland reloads its configuration, a theme change included); pages for wired, VPN and Wi-Fi networks, Bluetooth with pairing, audio devices and power; a tile opening `displays/`; and the session actions at its foot. Opened from the power module or with its key, while a status icon opens one of its pages alone.
- `displays/`: the displays settings, a modal over the focused monitor: drag-to-arrange, mode, refresh rate, scale, rotation, mirror, VRR, 10-bit, colour management, the primary, workspace bindings and Identify. Apply reverts after 15 seconds unless kept.
- `clipboard/`: the clipboard history, at the pointer on the monitor under it. Pins first, then what `cliphist` kept, filtered as you type; picking one copies it back, without pasting.
- `capture/`: on `Print`, every monitor frozen and dimmed, and a toolbar for a region, a window or a whole screen, as a photo or a video, with desktop audio and the microphone for a video. A photo is copied and saved to `~/Pictures/Screenshots`, a video goes to `~/Videos/Recordings`, and a pill in the bar stops it, as `Print` does.
- `viewer/`: the image viewer, a window of its own, tiled like any other, opened by the `astral-images` desktop entry. It zooms, pans and rotates, with an overview of the whole picture in the corner while zoomed in, walks the other pictures in the folder, and shows the file's properties and EXIF tags in a side panel.
- `launcher/`: applications, Settings pages, and the `>` commands.
- `notifications/`: toasts that slide in from the edge and swipe away sideways, and the centre: one group per application, the newest three of each until expanded, cleared in a sweep, opened from the bell or with its key. A click on a notification's body invokes its `default` action.
- `wallpaper/`: the wallpaper preview.
- `osd/`: volume, microphone and brightness sliders for a moment after a change, and a meter over the lock screen.
- `lock/`.

## Theme state

Colours, shape and fonts arrive from `~/.local/state/othala/theme.json` at runtime through a `FileView` with `watchChanges`, so a preset switch needs no QML reload. The file is schema 2: `preset` names the shipped preset the look is based on, and there is no `layout` block. `Theme` is the only service that reads it, and nothing else in the shell names a colour, a radius or a font. The one font the shell names itself is the icon font, Material Symbols Rounded: icons are its ligatures, so no other family could draw them, and it is installed by the `packages` of `shells/astral/profile.json`.

Every window maps transparent and draws its own background, because a surface that maps opaque can never become translucent afterwards, and the theme has not been read when the first window appears.

## Settings

What is the shell's own rather than the look's is `~/.config/othala/<shell>.json` (`$XDG_CONFIG_HOME/othala`), `astral.json` for astral: `<shell>` is the last component of `Quickshell.shellDir`, the config directory `qs -c astral` runs from. The `Settings` singleton (`lib/Settings.qml`) writes it with the defaults when it is missing, writes it back on every change and watches it, so editing it by hand applies at once. The CLI never touches it and a preset does not carry it.

| Key | Default | Meaning |
|---|---|---|
| `bar.edge` | `"left"` | `left`, `right`, `top` or `bottom` |
| `bar.screens` | `"all"` | `"all"`, or `"primary"` for the monitor `othala display primary` names |
| `bar.modules` | `["logo","workspaces","activeWindow","tray","mpris","clock","status","power"]` | order of the bar's modules; `spacer` fills the space left over |
| `bar.hidden` | `[]` | module ids left out of the bar |
| `density` | `"comfortable"` | `comfortable` or `compact` |
| `clock24h` | `true` | 24-hour clock |
| `notifications.timeout` | `7000` | milliseconds a normal-urgency toast stays |
| `notifications.maxPopups` | `4` | toasts on screen at once |

## IPC and layers

Hyprland reaches the shell over Quickshell's IPC:

```sh
qs ipc -c astral show                     # what it can call
qs ipc -c astral call launcher toggle
qs ipc -c astral call audio raise
```

Targets are `launcher`, `notifications`, `dashboard`, `utilities`, `clipboard`, `capture`, `viewer`, `session`, `lock`, `audio` and `brightness`. The commands Hyprland binds come from `programs` in `profile.json`. The media keys route through `audio` and `brightness` rather than straight to `wpctl`, so the OSD sees the change. Locking is exposed; unlocking deliberately is not, since the only way out of the lock screen is the PAM stack.

Layer surfaces are namespaced `astral-drawers` (the frame, the bar, and everything that slides out of it: panels, launcher, toasts, popouts, sliders), `astral-border` (the frame's exclusive zones), `astral-osd` (the lock-screen meter, its own window so it can show above the lock), `astral-capture` (the capture overlay, one per monitor, above everything) and `astral-wallpaper` (the wallpaper preview, on the bottom layer). The `layer_rules` in `profile.json` match on these. Layer blur is still gated by `decoration:blur:enabled`, so the theme's `shape.blur` governs it.

astral replaces `mako`, `fuzzel` and `hyprlock` (the profile's `replaces`), and `othala doctor` reports any of them found running. Two notification daemons is the case worth naming: neither can detect the other, the second to ask for the D-Bus name simply never receives anything, and the only symptom is notifications going somewhere nobody is looking.

No `caelestia-cli`, no caelestia IPC, no vendored QML.

## The launcher

Applications, the Settings pages and a few `>` commands. It does not change the look: themes, wallpapers, schemes and tweaks are the Settings app's Appearance page. Open it with the profile's `menu` program or from the bar's logo.

Typing searches installed applications, best match nearest the field. From two characters it also searches the Settings pages (`lib/settings/Pages.qml`, by title and keyword), so `wifi` finds Network. A page whose title or keyword the query starts takes the second place, behind the best application; any other page matching follows the applications. Enter opens the page in the Settings window (`Ui.openSettings`) and closes the launcher.

### Commands

Typed after `>`. `>` alone lists them, and the rest of the line filters what a command offers.

- **`>settings [page]`**: every Settings page, filtered by title and keyword.
- **`>calc <expression>`**: qalc, from `libqalculate`; Enter copies the result.
- **`>lock`, `>sleep`, `>logout`, `>reboot`, `>shutdown`**: the session actions.

## Applying a look

The shell resolves nothing and writes nothing. A click spawns the CLI, and the CLI's own write of `theme.json` is what repaints the shell.

```
click
 └─ spawn `othala preset use <name>`   (or theme wallpaper / theme set / theme unset)
      ├─ resolve: theme → scheme → overrides → matugen
      ├─ write ~/.local/state/othala/theme.json
      │    → Theme FileView
      │    → shell repaints, no restart, no reload
      ├─ emitters write fragments
      │    → reload hooks fire: hyprctl reload, makoctl reload,
      │      tmux source-file, nvim remote, gsettings poke
      └─ refresh the catalogue if anything it derives from has moved
```

The shell never writes application fragments itself, and never resolves a theme. That logic lives once, in the CLI, for two reasons: themes must work headlessly over SSH with no Wayland session, and they must survive swapping the shell backend for one that is not QML.

One command runs at a time. A click that lands mid-apply replaces whatever was queued rather than interrupting the run, because an apply is half a dozen emitters and a reload hook each, and killing it halfway leaves the fragments disagreeing with `theme.json`. A non-zero exit surfaces the CLI's last `error:` line (`Othala.error`).

## Locality

The Appearance page lists only what is already installed: a wallpaper appears only if the file is present under `~/.local/share/othala/wallpapers`. No network call, no install step, no spinner.
