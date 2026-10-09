# The switcher

The switcher is the launcher's `>` commands, inside the shell, not a CLI chore. It is the
primary way a theme changes, and the seamlessness of that switch is the point of the project.

`SUPER + o` opens the launcher on `>theme `; the bar's `theme` module and the control centre's
Themes row do the same. It ships with `astral`.

## The commands

Type `>` in the launcher to list them. The rest of the line filters what a command offers, so
`>theme ember` leaves one row and `>tweak rad` leaves the corner radius.

| Command | Lists | Enter |
|---|---|---|
| `>theme` | every preset: wallpaper thumbnail, name, scheme, swatches; then the presets the engine could not resolve, with its reason | `othala preset use <name>` |
| `>wallpaper` | a strip of every wallpaper installed on this machine, searched by id, tag and colour name (`>wallpaper orange sunset`), "The theme's own" while one is overridden, closest to the applied scheme first, filtered or not (the six closest in hue to its primary and secondary colours carry a palette badge); under one per screen a pick changes the launcher's screen only; Up opens it as a five-across grid, Down past the last row closes it. How the wallpaper covers several monitors is in `>tweak` | `othala theme wallpaper <path> [--screen <monitor>]`: the active theme stays active, only the image changes |
| `>scheme` | every scheme as swatches, "Follow the theme" while one is pinned, and "Colours follow the wallpaper" under a theme that matches its wallpaper, whose Enter turns that off so the schemes preview | `othala theme set scheme <name>`, `othala theme unset scheme`, or `othala theme set match_wallpaper false` |
| `>tweak` (or `>tweaks`) | a panel, not a list: one row per setting with its value (radius, gap, border width, blur, opacity, density, font size, colours from the wallpaper or the scheme, the wallpaper mode, and under across the screens the stretch options: fit, anchor, bezel, panel size), plus "Reset these tweaks"; see [Tweaks](#tweaks) | the whole draft: `othala theme unset <key>…` for the resets, then `othala theme set <key> <value>…`; on "Reset these tweaks", `othala theme unset` with every key the panel shows that is overridden |
| `>preset` | every preset, previewed like a theme: wallpaper thumbnail, name, theme, swatches; with a name typed (`>preset evening`), a first row that saves the look as it is now under it, or replaces that preset | `othala preset use <name>`, or `othala preset save <name>` on the first row; Delete runs `othala preset rm <name>` |
| `>index` | | `othala theme index` |
| `>calc` | the result of the rest of the line, from `qalc` | copies the result with `wl-copy` |
| `>lock`, `>sleep`, `>logout`, `>reboot`, `>shutdown` | | ends the session that way |

A scheme chosen here is an *override*: it pins every theme to it until it is dropped again,
which is why the list opens on the row that drops it. A tweak is one too, written into the
`[overrides…]` sections of `~/.config/othala/local.toml`, so it survives a theme switch until it
is reset.

`>calc` needs `qalc`, from `libqalculate`, which the `astral` profile installs. Without it the row
says so.

## Select, apply, escape

The selected row, under the keyboard or the pointer, previews: the whole shell repaints as the
selection moves, Hyprland follows without a reload, and the wallpaper is drawn over hyprpaper's.
Nothing is written until Enter or a click commits, and the launcher stays open for the next try.
`Esc` closes and clears the preview, which is the same thing as reverting.

How the preview, the wallpaper layer and the apply queue work is in the
[astral specification](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md#interaction).

## Tweaks

`>tweak` edits a draft rather than applying one row at a time, so several settings can be tried
together before anything is written.

| Key | Does |
|---|---|
| Up, Down, Tab | choose a setting |
| Left, Right | step its value: the next choice, the next number, or the other side of the switch |
| Delete | mark it to go back to the theme's own |
| Enter | apply the draft; on "Reset these tweaks", drop the overrides of every setting the panel shows instead. A scheme pinned with `>scheme` stays |
| Esc | close and drop the draft |

The pointer works too: the chips, the switch, the `-` and `+` buttons, and the undo button that
a row overridden now carries, which marks it like Delete.

Numbers step on a grid: radius 0 to 32 by 2, gap 0 to 24 by 2, border 0 to 4, opacity 0.6 to
1 by 0.05, font size 9 to 18, bezel 0 to 60 by 5. A theme's value off that grid, such as a
radius of 25, steps onto it, to 24 or 26. The bezel reads in millimetres while "Stretch by
panel size" is on, in pixels otherwise.

The draft previews as it grows, as a patch of the applied `theme.json`, so the shell and
Hyprland follow radius, gaps, borders, blur, opacity, density, font size and the wallpaper
mode. Three kinds of change wait for Enter instead, and their rows say so:

- colours from the wallpaper: matugen works them out on apply;
- the stretch options: the pieces are cut by the CLI;
- a reset: the theme's own value is the engine's, not the shell's.

The footer counts the changes. Stepping a value back to what is applied drops it from the
draft.

## What one apply does

An apply spawns `othala preset use` (or `theme wallpaper`, `theme set`, `theme unset`), and the
binary's own write of `theme.json` is what repaints the shell. The shell resolves nothing and
writes no application fragment: that logic lives once, in the binary, so themes work headlessly
over SSH and survive swapping the shell backend for one that is not QML. The sequence is in the
[astral specification](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md#apply-path).

### Where an apply lands, application by application

| Application | Reaches it | When |
|---|---|---|
| astral itself | the state file, watched | immediately, no restart |
| Hyprland | `hyprctl reload` | immediately |
| hyprpaper | `hyprctl hyprpaper wallpaper` | immediately |
| tmux | `tmux source-file` on every server | immediately |
| Neovim | `--remote-expr` to each listening instance | immediately |
| mako | `makoctl reload` | immediately |
| GTK applications | a `gsettings` poke the portal broadcasts | immediately, where the toolkit listens |
| foot | nothing | next window |
| starship | nothing | next prompt |
| bat | `bat cache --build` | next invocation |
| fuzzel, hyprlock | nothing | next launch |
| btop | nothing | next start |
| Qt applications | nothing — Qt offers no way to push a palette in | next start |
| LibreWolf | nothing | next start |

## The catalogue

`othala theme index` resolves every theme and writes `~/.local/state/othala/themes.json`, which
the shell watches, so a hover preview is a binding rather than a subprocess. A theme that does not
resolve is listed as broken rather than aborting the build. The file's contents, the wallpaper
colour names that `>wallpaper orange dark` searches, and the thumbnails under
`~/.cache/othala/thumbs/` are specified in the [CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#the-catalogue).

## Everything is local

The switcher lists only what is already installed: a wallpaper appears only if the file is
present under `~/.local/share/othala/wallpapers`. No network call, no install step, no spinner
on switch. That is what "everything preinstalled" buys.
