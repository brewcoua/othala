# The Settings app

The Settings app is where the look changes, inside the shell, not a CLI chore. Changing the
look from there is the primary way it changes, and the seamlessness of that change is the point of
the project. It ships with `astral`: one window, with a page per area, of which Appearance is the
look. The other pages (network, Bluetooth, sound, displays, input, power, bar, notifications, date
and time, apps, about) are the shell's and the machine's, not the look's.

`SUPER + o` opens it. So do the bar's right-click menu (**Settings…**), the launcher (`>settings`,
or a plain search such as `wifi`, which lists the pages that match) and
`qs ipc -c astral call settings open appearance/wallpaper`, which takes a page and, after a slash,
one of its tabs. The window floats, centred, 1100 by 720 (the `float-settings` rule in
`modules/desktop/hyprland/home/.config/hypr/conf.d/50-rules.lua`). The page list, the window and the shell's own
settings are in the
[astral specification](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md#settings-app).

## The Appearance page

Four tabs. Each control runs one `othala` command; nothing is written by the shell itself.

| Tab | Control | Runs |
|---|---|---|
| Presets | a card per shipped preset: wallpaper, name, scheme, swatches | `othala preset use <name>` |
| Presets | **Save current look as…**, then a name; an existing name of yours is replaced | `othala preset save <name>` |
| Presets | the delete button on a card of yours | `othala preset rm <name>` |
| Colours | **Match wallpaper** | `othala theme set match_wallpaper <true\|false>` |
| Colours | a scheme row, grouped Dark and Light | `othala theme set scheme <name>` |
| Colours | copy, on any scheme, then a name; the copy is selected | `othala scheme copy <src> <new>`, then `othala theme set scheme <new>` |
| Colours | edit, on a scheme of yours: pick a role, then a palette key or a `#rrggbb` | `othala scheme set <name> <role> <value>` |
| Colours | delete, on a scheme of yours; off while it is the one in use | `othala scheme rm <name>` |
| Wallpaper | a thumbnail, closest to the applied scheme first | `othala theme wallpaper <path> [--screen <monitor>]` |
| Wallpaper | **The preset's own**, shown while a wallpaper is overridden | `othala preset use <current preset>` |
| Wallpaper | **Screens**: Same, One each, Across | `othala theme set wallpaper_mode duplicate\|split\|stretch` |
| Wallpaper | under Across: fit, anchor, panel size, bezel | `othala theme set stretch.fit\|stretch.anchor\|stretch.physical\|stretch.bezel <value>` |
| Fonts & shape | interface font, monospace font, font size | `othala theme set fonts.ui\|fonts.mono\|fonts.size <value>` |
| Fonts & shape | corner radius, gap, border, opacity, blur | `othala theme set shape.radius\|gap\|border\|opacity\|blur <value>` |

A preset is a whole look; everything else on the page is an *override* on top of it, written into
the `[overrides…]` sections of `~/.config/othala/local.toml`, so it survives a switch of
scheme or wallpaper until the preset changes. Choosing a shipped preset clears the overrides and
takes its own wallpaper; choosing one of yours brings back what it saved. Shipped presets and
schemes are read-only: the way to change one is to save a preset of your own, or to copy the
scheme. A preset that cannot be resolved (`aurora` without matugen, a preset of yours naming a
picture that is gone) is listed under the cards with the reason, rather than hidden.

A scheme chosen on the Colours tab is an override too: it pins every preset to it until a preset
is chosen again. Under a preset that matches its colours to its wallpaper the scheme sets the
terminal's colours only, and turning **Match wallpaper** off makes the scheme the source.

Layout is not on this page. The bar's edge, density, modules and screens are the shell's own
settings, on the **Bar & icons** page, and are not part of a preset.

### Trying before applying

A slider (radius, gap, border, opacity, font size) previews as it is dragged: the shell and
Hyprland repaint from a patched copy of the applied state, nothing is written, and letting go runs
one `othala theme set`. The other controls apply on the click. Colours from the wallpaper
(matugen), the stretch pieces and a reset are the engine's to work out, so they wait for the
command to finish.

How the preview, the wallpaper layer and the apply queue work is in the
[astral specification](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md#applying-a-look).

## The other settings pages that write here

These pages do not touch the look, but two of them write `local.toml`, and one is a Hyprland
setting. `othala desktop` is their command.

- **Displays** is where monitors are arranged: see [Monitors](20-hyprland.md#monitors).
- **Input** and **Power** run `othala desktop set` and `othala desktop unset`, which keep
  `input.*` and `idle.*` keys in `local.toml` and render `generated/hypr-input.lua` and
  `generated/hypridle.conf`. What those override is in [20-hyprland.md](20-hyprland.md#input-and-idle).

## What one apply does

An apply spawns `othala preset use` (or `theme wallpaper`, `theme set`, `scheme set`), and the
binary's own write of `theme.json` is what repaints the shell. The shell resolves nothing and
writes no application fragment: that logic lives once, in the binary, so presets work headlessly
over SSH and survive swapping the shell backend for one that is not QML. The sequence is in the
[astral specification](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md#applying-a-look).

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
| Qt applications | nothing: Qt offers no way to push a palette in | next start |
| LibreWolf | nothing | next start |

## The catalogue

`othala theme index` resolves every preset and writes `~/.local/state/othala/themes.json`, which
the shell watches, so a preview is a binding rather than a subprocess. A preset that does not
resolve is listed as broken rather than aborting the build. The file's contents, the wallpaper
colour names the catalogue derives, and the thumbnails under `~/.cache/othala/thumbs/` are
specified in the [CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#the-catalogue).

## Everything is local

The Appearance page lists only what is already installed: a wallpaper appears only if the file is
present under `~/.local/share/othala/wallpapers`. No network call, no install step, no spinner
on switch. That is what "everything preinstalled" buys.
