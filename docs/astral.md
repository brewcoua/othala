# astral

The Quickshell desktop shell, and the switcher inside it: what it draws, how a click becomes a theme change, and how Hyprland talks to it. Read this before changing a service, a module or a launcher command.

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
- `launcher/`: applications, and the `>` commands that are the switcher.
- `notifications/`: toasts that slide in from the edge and swipe away sideways, and the centre: one group per application, the newest three of each until expanded, cleared in a sweep, opened from the bell or with its key. A click on a notification's body invokes its `default` action.
- `wallpaper/`: the switcher's wallpaper preview.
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
qs ipc -c astral call launcher themes     # the launcher on `>theme `
qs ipc -c astral call audio raise
```

Targets are `launcher`, `notifications`, `dashboard`, `utilities`, `clipboard`, `capture`, `viewer`, `session`, `lock`, `audio` and `brightness`. The commands Hyprland binds come from `programs` in `profile.json`. `launcher themes` is the switcher's key. The media keys route through `audio` and `brightness` rather than straight to `wpctl`, so the OSD sees the change. Locking is exposed; unlocking deliberately is not, since the only way out of the lock screen is the PAM stack.

Layer surfaces are namespaced `astral-drawers` (the frame, the bar, and everything that slides out of it: panels, launcher, toasts, popouts, sliders), `astral-border` (the frame's exclusive zones), `astral-osd` (the lock-screen meter, its own window so it can show above the lock), `astral-capture` (the capture overlay, one per monitor, above everything) and `astral-wallpaper` (the switcher's wallpaper preview, on the bottom layer). The `layer_rules` in `profile.json` match on these. Layer blur is still gated by `decoration:blur:enabled`, so the theme's `shape.blur` governs it.

astral replaces `mako`, `fuzzel` and `hyprlock` (the profile's `replaces`), and `othala doctor` reports any of them found running. Two notification daemons is the case worth naming: neither can detect the other, the second to ask for the D-Bus name simply never receives anything, and the only symptom is notifications going somewhere nobody is looking.

No `caelestia-cli`, no caelestia IPC, no vendored QML.

## The switcher

The switcher is the launcher, not a CLI chore. It is the primary way a theme changes, and the seamlessness of that switch is the point of the project. Open it with `SUPER + o`, which opens the launcher on `>theme `, or from the bar's `theme` module.

### Commands

Typed after `>`. `>` alone lists them, and the rest of the line filters what a command offers.

- **`>theme`**: a row per shipped preset with its wallpaper thumbnail, its name, the scheme it resolves to and a row of swatches. Presets the engine could not resolve are listed with the reason it gave under `>preset`, rather than quietly dropped.
- **`>wallpaper`**: a strip of every wallpaper installed on this machine, independent of themes, searched by id, tag and colour name, the selected one showing its main colours. Up opens them as a grid, five across; Down past its last row goes back to the strip. The six whose colourful swatches sit closest in hue to the applied scheme's primary and secondary colours, and whose lightness is nearest its ground, carry a palette badge and, while nothing is typed, lead; every other wallpaper follows by the same measure, filtered or not, and the ones the CLI found no colours in come last. For a theme that matches its wallpaper the scheme is redone on apply, so there the badge means close to the colours now on screen. Picking one is `othala theme wallpaper`: the active theme stays active, and a first entry puts its own wallpaper back. The mode (duplicate, split, stretch) is `>tweak`'s. Under one per screen a pick changes the screen the launcher is on (`--screen`), and the check marks that screen's picture.
- **`>scheme`**: a swatch list. A theme names its own scheme in the config repository, so choosing one here is an override: it writes `scheme` into `[overrides]` and pins every theme to it until it is dropped again. A first row says so and drops it, because a setting that silently outlives the theme it was chosen for is the kind of thing one spends an evening hunting. Under a theme that matches its wallpaper, matugen redoes every colour but the terminal's on apply, so the schemes get no preview; a row says so, and Enter on it sets `match_wallpaper` to false, after which they preview and apply in full.
- **`>tweak`** (or `>tweaks`): a panel rather than a list, one row per setting with its value as a stepper, a switch or a row of chips, grouped: shape (radius, gap, border width, blur, opacity), type (font size), colours (from the wallpaper or the scheme), and the wallpaper mode with the stretch options, which show only while the mode, as applied or as drafted, is across the screens. A row overridden now carries an undo button. Each setting is an `[overrides…]` key in `~/.config/othala/local.toml`, so a tweak survives a theme switch until it is reset. "Reset these tweaks" drops the panel's own keys only; an override set elsewhere, such as a scheme pinned with `>scheme`, stays.
- **`>preset`**: the presets, previewed like themes, each row with its wallpaper thumbnail, name, theme and swatches. Enter is `othala preset use`, Delete is `othala preset rm`. A valid name typed after the command adds a first row that saves the look as it is now under that name (`othala preset save`), or replaces the preset of that name.
- **`>index`** rebuilds the catalogue. The launcher also carries `>calc` (qalc, from `libqalculate`; Enter copies the result) and the session actions `>lock`, `>sleep`, `>logout`, `>reboot` and `>shutdown`.

### Interaction

The selected row, under the keyboard or the pointer, assigns its resolved catalogue entry to `Theme.preview`, and every colour, radius, gap and font in the shell is a binding over the preview when there is one and the applied state otherwise. So the whole shell repaints as the selection moves, having written nothing. A selected scheme previews the colour swap alone, and a theme that derives its colours from its wallpaper gets no scheme preview rather than a wrong one: what a scheme means for a theme is the engine's decision, not the shell's.

Hyprland follows a theme preview too, without a reload: the shell pipes the previewed state to `othala emit hypr --stdout --stdin` and runs the result with `hyprctl eval`, so window gaps, borders, rounding and opacity change with the selection. Dropping the preview evaluates the applied `generated/hypr-theme.lua` again.

The wallpaper follows a preview as well, from `>theme` and from `>wallpaper`. hyprpaper is not asked: setting a wallpaper there takes the keyboard from the launcher, and decodes a full image per keypress. The shell draws the previewed picture on the bottom layer instead, above hyprpaper's and under every window, and fades it out once the preview is dropped or the apply has caught up. A `>wallpaper` preview keeps the applied colours; for a theme that matches its wallpaper, the new ones are matugen's to work out on apply. Under one per screen only the launcher's screen previews the pick. Under across the screens the picture is drawn over the screens' bounding box, without the bezels or panel sizes the applied pieces account for.

`>tweak` edits a draft instead of moving a selection. Up and Down choose a setting; Left and Right step its value (a number off the panel's grid, such as a radius of 25, steps onto it); Delete marks it to go back to the theme's own. The draft previews as it grows, as a patch of the applied `theme.json`. Colours, the stretch options and a reset wait for Enter, since their result is the engine's to work out; their rows say so. Enter applies the whole draft at once: `othala theme unset` for the resets, then one `othala theme set` with every other pair.

Enter or a click commits, and the launcher stays open for the next try. The preview outlives the apply: an apply takes a moment, and falling back to the old theme for the length of it is the flicker the switcher exists to avoid. It follows the selection again once the CLI exits, by which time `theme.json` has caught up. `Esc` closes and clears the preview, which is the same thing as reverting; it drops a `>tweak` draft too.

### Apply path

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

One command runs at a time. A click that lands mid-apply replaces whatever was queued rather than interrupting the run, because an apply is half a dozen emitters and a reload hook each, and killing it halfway leaves the fragments disagreeing with `theme.json`. A non-zero exit surfaces the CLI's last `error:` line above the launcher's field.

### Locality

The switcher lists only what is already installed: a wallpaper appears only if the file is present under `~/.local/share/othala/wallpapers`. No network call, no install step, no spinner.
