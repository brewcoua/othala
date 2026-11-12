# Hyprland

Hyprland configures in **Lua** as of 0.56, which is what Arch ships. `hyprland.lua` is the entry
point and `conf.d/*.lua` carries the rest. Nothing in either sets a colour, a gap, a radius or a
font — that is the theme's half ([`10-themes.md`](10-themes.md)).

## Load order

`hyprland.lua` loads four things, and the order is load-bearing:

1. **the `othala` table**, naming every command the binds run: `terminal`, `menu`, `lock`,
   `screenshot`, `session`, `notifications`, `settings`, `utilities`, `clipboard`, `capture`, and
   the six media-key commands. `session`, `notifications`, `settings`, `utilities`, `clipboard` and
   `capture` are empty by default, and the binds that use them
   are registered only when a backend fills them in — there is no standalone session menu to
   fall back to;
2. **`generated/hypr-shell.lua`**, the shell backend, which may replace those names. It comes
   before the binds because `hl.bind` captures a command when the bind is registered, so a later
   change would not reach a bind already made;
3. **`conf.d/*`**, then the saved monitor layouts (`generated/hypr-monitors.lua`, then
   nwg-displays' `~/.config/hypr/monitors.lua`), then **`generated/hypr-input.lua`**, the input
   settings from the Settings app, then **`~/.config/hypr/local.lua`** for this machine's
   monitors and keyboard, which othala never writes and which wins over everything before it;
4. **`generated/hypr-theme.lua`**, the appearance, last so that it wins.

The generated files load with `pcall(require, …)`, which makes their absence a no-op rather
than a config error. Paths carry the `.lua` suffix while wildcards do not, matching Hyprland's
own require tests. Each `require` is its own Lua scope, so an error in one file does not take
the session down with it.

```
modules/desktop/hyprland/home/.config/hypr/
├── hyprland.lua        # the othala table, then the load order above
└── conf.d/
    ├── 10-env.lua        environment for every process Hyprland starts
    ├── 20-monitors.lua   a fallback layout, and a pointer at local.lua
    ├── 30-input.lua      keyboard, pointer, touchpad, gestures
    ├── 35-behaviour.lua  tiling behaviour, focus, animations' timing
    ├── 40-binds.lua      every keybind
    ├── 50-rules.lua      window rules
    └── 60-autostart.lua  what starts with the session
```

## Keybinds

`SUPER` throughout, carried over from the Sway configuration this replaces: vim directions,
workspaces 1 to 10, a scratchpad and a resize mode.

### Programs

| Bind | Action |
|---|---|
| `SUPER + SHIFT + Return` | Terminal (`foot`) |
| `SUPER + Return` | Launcher — the backend's, or `fuzzel` |
| `SUPER + escape` | Lock — the backend's, or `hyprlock` |
| `SUPER + n` | Screenshot a region to the clipboard (`grim` + `slurp` + `wl-copy`) |
| `SUPER + o` | The Settings app ([11-settings.md](11-settings.md)). Registered only when a backend provides one |
| `SUPER + SHIFT + n` | Notification centre. Backend only |
| `SUPER + a`, `SUPER + grave` | Quick settings: networks, Bluetooth, audio devices, displays. Backend only |
| `SUPER + v` | Clipboard history at the pointer. Backend only |
| `Print` | Capture: screenshot or record a region, window or screen; again to stop a recording. Backend only |

### Session

| Bind | Action |
|---|---|
| `SUPER + q` | Close the window |
| `SUPER + SHIFT + c` | Reload the Hyprland configuration |
| `SUPER + SHIFT + e` | The backend's session menu; without one, log out directly |

### Focus and movement

| Bind | Action |
|---|---|
| `SUPER + h/j/k/l` or arrows | Focus left/down/up/right |
| `SUPER + SHIFT + h/j/k/l` or arrows | Move the window that way |
| `SUPER + 1`…`0` | Focus workspace 1 to 10 |
| `SUPER + SHIFT + 1`…`0` | Move the window to that workspace |
| `SUPER + tab` / `SUPER + SHIFT + tab` | Next / previous existing workspace |
| `SUPER + scroll` | Next / previous existing workspace |

### Layout

| Bind | Action |
|---|---|
| `SUPER + f` | Toggle fullscreen |
| `SUPER + SHIFT + space` | Toggle floating |
| `SUPER + space` | Cycle to the next window |
| `SUPER + e` | Toggle the split direction |
| `SUPER + p` | Toggle pseudo-tiling |
| `SUPER + c` | Centre the window |
| `SUPER + w` | Toggle a group — what Sway called a tabbed container |
| `SUPER + [` / `SUPER + ]` | Previous / next window in the group |
| `SUPER + r` | Resize submap: `hjkl` or arrows in 40px steps, `escape` or `Return` to leave |
| `SUPER + left drag` | Move the window |
| `SUPER + right drag` | Resize the window |

### Scratchpad

| Bind | Action |
|---|---|
| `SUPER + t` | Toggle the `scratch` special workspace |
| `SUPER + SHIFT + t` | Send the window to it |

### Media

Volume, mic, brightness and playback, all bound `locked = true` so they work on the lock screen.
The first six route through the `othala` table, so a backend can send them through its own OSD
rather than straight to `wpctl`; playback goes to `playerctl` directly.

## Monitors

`20-monitors.lua` holds a fallback — every output at its preferred mode, auto-placed — and
nothing else. **The real layout belongs in `~/.config/hypr/local.lua`**, which othala neither
writes nor tracks:

```lua
hl.monitor({ output = "eDP-1", mode = "2880x1800@120", position = "0x0",    scale = 1.5 })
hl.monitor({ output = "DP-3",  mode = "3440x1440@100", position = "1920x0", scale = 1 })
```

`hyprctl monitors` prints the names and available modes.

Or arrange them live — astral's displays settings, `hyprctl` — and keep the result
with `othala display save`, which writes every output as Hyprland is running it to
`~/.local/state/othala/generated/hypr-monitors.lua`: mode, position, scale, rotation, and the
mirror, VRR, 10-bit and colour settings that differ from Hyprland's defaults, plus every
workspace bound to a monitor (`hyprctl workspacerules -j`). That file loads after `conf.d/` and
before `local.lua`, so `local.lua` still wins.

```sh
othala display save --icc DP-2=/path/to/profile.icc  # Hyprland does not report ICC profiles back
othala display save --unbind 3                       # leave workspace 3's binding out
othala display primary DP-2                          # the primary, kept in display.json
othala display reset                                 # remove the saved layout and the primary
```

The primary is the monitor `othala display primary` names, else the one at `0,0`, else the
first Hyprland lists. It is where `bar_screens = "primary"` draws the bar and, under the `split`
wallpaper mode, whose picture the colours come from. Hyprland has no primary of its own, so
othala keeps it in `~/.local/state/othala/display.json`. astral also tells XWayland with
`xrandr --output <name> --primary`, for X11 games that open on the primary.

astral's Displays page (`SUPER + o`, then Displays, or `qs ipc -c astral call settings open displays`)
is a page of the Settings window, not a modal:

- Drag the monitors to arrange them; their edges snap together and they never overlap.
- Pick a resolution, a refresh rate, a scale (only those giving whole-pixel sizes), the rotation
  and flip, a monitor to mirror, VRR and 10-bit colour, and under "Colour and custom mode" a mode
  typed by hand, a colour preset (`cm`), the SDR settings for HDR, and an ICC profile.
- **Apply** changes Hyprland now and puts the old layout back after 15 seconds unless you press
  **Keep**, which also saves it, as **Save** does: any Hyprland reload, a theme change among
  them, puts the last saved layout back. The question shows on every monitor, so one gone black
  does not trap you.
- **Identify** shows each monitor's name in its middle for 3 seconds. While the settings are
  open, the selected monitor's frame is lit.
- **Make primary**, **Screen off** (DPMS, not on the monitor showing the settings) and the
  workspace bindings act at once. Hyprland cannot drop a workspace rule live, so setting one back
  to "any" saves the layout without it and reloads Hyprland.
- **Save** is `othala display save`, with the ICC profiles set this session.

`nwg-displays` (the settings' nwg-displays button) works differently: it applies nothing live,
saves `~/.config/hypr/monitors.lua`, and relies on Hyprland reloading when a file it loaded
changes. `hyprland.lua` loads that file after `hypr-monitors.lua`, so a stale nwg-displays save
beats `othala display save`. The displays settings warn while `monitors.lua` exists, and their
"Remove it" button deletes it and reloads Hyprland. A monitor layout is a machine fact, not
a configuration choice, which is why it is the one thing deliberately left outside the
repository — the same reasoning that keeps it out of `local.toml`.

The keyboard layout is the other machine fact: `30-input.lua` sets `kb_layout = "us"`, and a
machine with a different keyboard sets it in the Settings app, which writes
`generated/hypr-input.lua`, or overrides it in `local.lua`, which wins over both.

## Input and idle

`conf.d/30-input.lua` holds the defaults: repeat at 400ms/30Hz, numlock on, `follow_mouse = 1`.
The touchpad taps to click (one finger left, two right, three middle), disables while typing, and
scrolls at half the default speed — the default sends a workspace flying. Three fingers sideways
switches workspace.

The Settings app's Input and Power pages override them per machine, through `othala desktop set`
(and `desktop unset` to drop an override). The values live in `local.toml` under `[input]`,
`[input.touchpad]` and `[idle]`, and are rendered to two generated files:

| File | Written for | Loaded |
|---|---|---|
| `generated/hypr-input.lua` | the `input.*` keys that are set, and only those | by `hyprland.lua`, after `conf.d/` and before `local.lua`, so it beats `30-input.lua` |
| `generated/hypridle.conf` | the `idle.*` timeouts (lock, screen off, suspend, in minutes; 0 is never), and `lock_cmd` from the shell backend's `lock` program, `hyprlock` without one | by `60-autostart.lua`: `hypridle -c <path>` when the file exists, plain `hypridle` otherwise |

`othala shell use` writes both too, because the lock command follows the backend. The keys
`desktop set` accepts are listed in the
[CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#desktop-settings).

## Window rules

Appearance rules — opacity, rounding — belong to the theme, not here. What is here is behaviour:

| Rule | Why |
|---|---|
| Suppress `maximize` on everything | Applications that maximise themselves are a nuisance under a tiling compositor |
| No focus for empty XWayland windows | Dragging from an XWayland window spawns an unmapped helper that steals focus; upstream's fix, verbatim |
| Float and centre pavucontrol, the polkit agent, portal pickers | Dialogs that are the wrong shape tiled |
| Float the screen-sharing indicator, no initial focus | It is a strip, not a window |
| Idle-inhibit browsers in fullscreen | A fullscreen video should not let the screen lock |

## Environment

`10-env.lua` sets what every process Hyprland starts inherits: cursor size, `QT_QPA_PLATFORM`
Wayland-first, `QT_QPA_PLATFORMTHEME=qt6ct` (which is what makes the Qt emitter's palette take
effect), `MOZ_ENABLE_WAYLAND`, `ELECTRON_OZONE_PLATFORM_HINT`, and
`_JAVA_AWT_WM_NONREPARENTING` so Java windows are not blank.

`QT_QPA_PLATFORMTHEME` names exactly one plugin and a Qt 5 application cannot load a Qt 6 one,
so Qt 5 applications keep the system default unless launched with `QT_QPA_PLATFORMTHEME=qt5ct`.
Their palette is generated regardless.

## What the theme controls

`generated/hypr-theme.lua` is written by the `hypr` emitter (`modules/desktop/hyprland/emit/hypr/`) on every theme switch and sets:
`general:gaps_in`/`gaps_out` from `shape.gap`, `general:border_size` from `shape.border`,
`decoration:rounding` from `shape.radius`, `decoration:blur:enabled` from `shape.blur`,
`decoration:active_opacity`/`inactive_opacity` from `shape.opacity`, and the active and inactive
border colours from the `border_active` and `border` roles.

Editing any of those in `conf.d/` would be overwritten on the next theme switch, and
`.ci/check-colours.sh` fails on a colour literal in a tracked config before that can happen.

## Migration from Sway

Mod4, vim-direction focus and move, workspaces 1 to 10, the scratchpad (a special workspace
under Hyprland) and the resize mode (a submap) all carry over unchanged. Sway's tabbed and
stacking layouts become Hyprland groups. `focus mode_toggle` has no equivalent and is dropped —
`SUPER + space` cycles instead. The full table is in [`99-migration.md`](99-migration.md).
