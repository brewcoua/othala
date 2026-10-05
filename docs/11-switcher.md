# The switcher

The switcher is the launcher's `>` commands, inside the shell, not a CLI chore. It is the
primary way a theme changes, and the seamlessness of that switch is the point of the project.

`SUPER + o` opens the launcher on `>theme `; the bar's `theme` module and the control centre's
Themes row do the same. It ships with `astral`; `minimal` has no switcher, and `othala theme use`
from a terminal is how a theme changes there.

## The commands

Type `>` in the launcher to list them. The rest of the line filters what a command offers, so
`>theme ember` leaves one row and `>tweak rad` leaves the corner radius.

| Command | Lists | Enter |
|---|---|---|
| `>theme` | every theme: wallpaper thumbnail, name, scheme, swatches; then the themes the engine could not resolve, with its reason | `othala theme use <name>` |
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

`>calc` needs `qalc`, from `libqalculate` in `packages/shell-astral.json`. Without it the row
says so.

## Select, apply, escape

The selected row, under the keyboard or the pointer, assigns its resolved catalogue entry to
`Theme.preview`, and every colour, radius, gap and font in the shell is a binding over the
preview when there is one and the applied state otherwise. The whole shell repaints as the
selection moves.

Hyprland follows a theme preview too, without a reload: the shell pipes the previewed state to
`othala emit hypr --stdout --stdin` and runs the result with `hyprctl eval`, so window gaps,
borders, rounding and opacity change with the selection. Nothing is written. Dropping the
preview evaluates the applied `generated/hypr-theme.lua` again.

The wallpaper follows a preview as well, from `>theme` and from `>wallpaper`. hyprpaper is not
asked: setting a wallpaper there takes the keyboard from the launcher, and decodes a full image
per keypress. The shell draws the previewed picture on the bottom layer instead, above
hyprpaper's and under every window, and fades it out once the preview is dropped or the apply
has caught up. A `>wallpaper` preview keeps the applied colours; for a theme that matches its
wallpaper, the new ones are matugen's to work out on apply. Under one per screen only the
launcher's screen previews the pick. Under across the screens the picture is drawn over the
screens' bounding box, without the bezels or panel sizes the applied pieces account for.

A selected scheme previews the colour swap alone. A theme that derives its colours from its
wallpaper gets no scheme preview rather than a wrong one: what a scheme means for such a theme
is the engine's decision, not the shell's.

Enter or a click commits, and the launcher stays open for the next try. The preview outlives
the apply: an apply takes a moment, and falling back to the old theme for the length of it is
exactly the flicker the switcher exists to avoid. It follows the selection again once the CLI
exits, by which time the state file has caught up.

`Esc` closes and clears the preview, which is the same thing as reverting.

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

## What one apply actually does

The shell resolves nothing and writes nothing. An apply spawns the CLI, and the CLI's own write
of `theme.json` is what repaints the shell.

```
Enter
 └─ spawn `othala theme use <name>`   (or theme wallpaper / theme set / theme unset)
      ├─ resolve: theme → scheme → overrides → matugen
      ├─ write ~/.local/state/othala/theme.json
      │    → services/Theme.qml FileView (watchChanges)
      │    → shell repaints, no restart, no reload
      ├─ emitters write their fragments
      │    → reload hooks fire: hyprctl reload, makoctl reload,
      │      tmux source-file, nvim remote, gsettings poke, bat cache --build
      └─ rebuild the catalogue if anything it derives from has moved
```

The shell **never writes application fragments and never resolves a theme**. That logic lives
once, in the CLI, for two reasons: themes must work headlessly over SSH with no Wayland session,
and they must survive swapping the shell backend for one that is not QML.

One command runs at a time. A second apply landing mid-apply replaces whatever was queued rather than
interrupting the run — an apply is half a dozen emitters and a reload hook each, and killing it
halfway leaves the fragments disagreeing with `theme.json`. A non-zero exit surfaces the CLI's
last `error:` line above the launcher's field.

### Where an apply lands, application by application

| Application | Reaches it | When |
|---|---|---|
| astral itself | the state file, watched | immediately, no restart |
| Hyprland | `hyprctl reload` | immediately |
| hyprpaper | `hyprctl hyprpaper wallpaper` | immediately |
| tmux | `tmux source-file` on every server | immediately |
| Neovim | `--remote-expr` to each listening instance | immediately |
| mako, waybar | `makoctl reload`, `SIGUSR2` | immediately |
| GTK applications | a `gsettings` poke the portal broadcasts | immediately, where the toolkit listens |
| foot | nothing | next window |
| starship | nothing | next prompt |
| bat | `bat cache --build` | next invocation |
| fuzzel, hyprlock | nothing | next launch |
| btop | nothing | next start |
| Qt applications | nothing — Qt offers no way to push a palette in | next start |
| LibreWolf | nothing | next start |

## The catalogue

The shell may not resolve a theme, but must show what every theme would look like before any of
them is applied. The reconciliation is a file.

`othala theme index` resolves every theme and writes `~/.local/state/othala/themes.json`, which the
shell watches with the same kind of `FileView` it uses for `theme.json` — which is what makes a
hover preview a binding rather than a subprocess.

```jsonc
{
  "generated_at": "2026-09-23T11:04:12Z",
  "themes":      [ /* each theme as theme.json would hold it, minus applied_at, plus
                     wallpaper.thumb — so an entry can be previewed unchanged */ ],
  "schemes":    [ { "scheme": "nocturne-dark", "variant": "dark", "colors": { } } ],
  "wallpapers": [ { "id": "wallhaven-ml9g38", "path": "…", "thumb": "…",
                    "themes": ["nocturne"], "attribution": "…",
                    "tags": ["clouds", "scenery"],          // the manifest's, from wallhaven
                    "colors": ["#2a4f8c", "#e9eef5"],       // the main colours of the thumbnail
                    "color_names": ["blue", "white", "light"] } ],
  "broken":     [ { "theme": "aurora", "error": "…is not on this machine" } ],
  "overrides":  { /* the [overrides] sections of local.toml, for >tweak */ }
}
```

A theme that does not resolve goes into `broken` rather than aborting the build: one unusable
theme must not cost the switcher the other three. The catalogue is derived data, so every apply
rebuilds it when anything it derives from — `themes/`, `schemes/`, `assets/wallpapers.json`,
`local.toml` or the installed wallpapers — is newer. `>index` rebuilds it by hand, and
a shell that finds no catalogue at all builds one, once.

`colors` and `color_names` are worked out from the thumbnail as the catalogue is built: every pixel
falls into one of twelve families — red, orange, yellow, green, teal, blue, purple, pink, brown,
black, grey, white — by hue, or by lightness for a neutral one. A family covering at least 8% of
the picture names it, the most first, and `dark` or `light` follows for a picture that is mostly
either. The average of each of the five biggest is a swatch. That is what `>wallpaper orange dark`
searches, along with the id and the tags.

## Thumbnails

`~/.cache/othala/thumbs/<wallpaper id>.png`, 480×270, cropped from the centre, decoded and
scaled by othala itself — no ImageMagick. The collection is roughly 113 MB across 23 files, so the
gallery must not decode originals at open time. Thumbnails are built as the catalogue is built,
and only when the source is newer than the thumbnail. An image that cannot be decoded is not an
error: the switcher falls back to the full-size image.

Resolving a theme that matches its wallpaper runs matugen, far too slow to repeat for every theme
on every catalogue build, so its output is cached under `~/.cache/othala/matugen/`, keyed by the
image path, its mtime and size, and the variant.

## Everything is local

The switcher lists only what is already installed: a wallpaper appears only if the file is
present under `~/.local/share/othala/wallpapers`. No network call, no install step, no spinner
on switch. That is what "everything preinstalled" buys.
