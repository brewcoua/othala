# Themes and presets

The look of the machine is one resolved state: a **scheme** (colours), a **wallpaper**, a
**shape** (radius, gap, border, blur, opacity) and **fonts**, each set on its own. A **preset**
is a named starting point for all four. Four ship in `presets/` and are read-only; your own are
saved from the current state (below). Switching a preset is meant to read as a different rice,
not a recolour.

Bar layout (edge, density, modules) is not part of this. The shell keeps it in its own settings.

| Preset | Scheme | Colours from | Shape |
|---|---|---|---|
| `nocturne` | `nocturne-dark` | the scheme | radius 14, gap 8, border 2, blurred |
| `daybreak` | `daybreak-light` | the scheme | radius 10, gap 10, border 1, opaque |
| `aurora` | `nocturne-dark` | **the wallpaper**, via matugen | radius 25, gap 10, no border, blurred |
| `ember` | `ember-dark` | the scheme | radius 4, gap 4, border 1, blurred |

They span both variants, both colour sources and radii from nearly square to fully rounded, so
an engine change that breaks one of those paths breaks a preset somebody would notice. A fifth
should earn its place the same way.

## Using them

```sh
othala preset list                 # shipped and yours, marking the active one
othala preset use ember
othala theme show                 # the resolved state, human-readable
othala theme show --json          # the same file every consumer reads
othala theme wallpaper ~/pic.png  # change the image, keep the rest
othala theme reapply              # re-render after editing a scheme
```

Machine-local overrides, which survive preset switches until dropped:

```sh
othala theme set shape.radius 4
othala theme set scheme nocturne-dark match_wallpaper true
othala theme set colors.primary '#ff0066'
othala theme unset shape.radius
othala theme unset --all
```

Keys are dotted: `scheme`, `match_wallpaper`, `wallpaper_mode`, `stretch.*`, `shape.*`, `fonts.*`, `colors.*`. A value is read
as JSON where it parses and as a string otherwise, so `4` is a number, `true` is a boolean and
`#ff0066` is a string. They are written into `~/.config/othala/local.toml`, which othala never
commits.

To keep a look, save it as a preset. A user preset holds the base preset, every override, the wallpaper set
with `othala theme wallpaper`, and under one per screen each monitor's pick:

```sh
othala preset save evening   # the look as it is now
othala preset list
othala preset use evening    # all of it back, in one transaction
othala preset rm evening
```

Presets are files on this machine, `~/.config/othala/presets/<name>.toml`, outside the
repository; the format is in SPECS.md §9. `othala theme unset --all` and switching presets leave
them alone, so `othala preset use` undoes both. A picture that is no longer on the machine is
dropped with a warning, and the preset's own wallpaper stands in. The Settings app's Appearance
page does the same ([11-settings.md](11-settings.md)).

## The schema

`presets/<name>/preset.json`:

```jsonc
{
  "name": "Nocturne",
  "scheme": "nocturne-dark",        // schemes/nocturne-dark.json; carries the light/dark variant
  "match_wallpaper": false,         // true also derives the accents from the wallpaper
  "wallpaper": "wallhaven-og3p6m",  // id in assets/wallpapers.json
  "shape":  { "radius": 14, "gap": 8, "border": 2, "blur": true, "opacity": 0.94 },
  "fonts":  { "ui": "Rubik", "mono": "JetBrainsMono Nerd Font Mono", "size": 13 }
}
```

`presets/defaults.json`, when present, is merged *under* every `preset.json` (objects key by key,
the preset wins), and everything downstream sees the merged result. It holds what all four
presets repeat: `fonts.mono`. A preset that differs sets the key again.

`shape` and `fonts` are not for the shell alone. They reach Hyprland (rounding, gaps, blur,
border width), GTK and Qt (font, corner radius) and the terminal (family and size). An emitter
that ignores them produces a look that only half applies.

## The role vocabulary

`schemes/<name>.json` carries a `variant`, a raw `palette`, and a `roles` map where each role
names a palette key rather than repeating a hex value — so a colour is edited in one place. A
role may also carry a literal `#rrggbb` for the one-off that belongs to no palette entry.

```jsonc
{
  "name": "Nocturne Dark",
  "variant": "dark",
  "palette": { "night": "#0e1119", "azure": "#7fb0f2", … },
  "roles":   { "base": "night", "primary": "azure", … }
}
```

The vocabulary is fixed. Every scheme defines all of it and every emitter may rely on all of
it. The names follow Material 3 so matugen output maps in without translation.

| Role | Use |
|---|---|
| `base` | Deepest background, behind everything |
| `surface` | Panel and widget background |
| `surface_alt` | Raised or alternate surface |
| `overlay` | Popups, tooltips, modal scrims |
| `on_surface` | Primary text on `surface` |
| `on_surface_dim` | Secondary text, disabled states |
| `primary` | Main accent: focus, selection, active workspace |
| `on_primary` | Text on `primary` |
| `secondary` | Secondary accent |
| `on_secondary` | Text on `secondary` |
| `tertiary` | Third accent, sparing use |
| `accent` | Highlight distinct from `primary` |
| `success` `warning` `error` | Status |
| `on_error` | Text on `error` |
| `border` | Inactive border |
| `border_active` | Focused border |
| `ansi0`–`ansi15` | Terminal palette |

A scheme missing a role fails the checks rather than falling back silently: a silent fallback
produces an unreadable widget somewhere nobody looks.

## Colours from the wallpaper

`"match_wallpaper": true` runs [matugen](https://github.com/InioX/matugen) over the preset's
wallpaper and overlays the result onto the scheme the preset already names. It is an overlay, not
a replacement, because matugen does not produce the whole vocabulary: it supplies the fifteen
Material 3 roles (`base` through `border_active`, minus `success` and `warning`), and the
scheme underneath keeps `success`, `warning` and `ansi0`–`ansi15`.

Terminal colours must not come from matugen. Its `base16` block derives from the same tonal
palettes as everything else and renders as sixteen near-greys, which would leave red and green
indistinguishable in a terminal.

Material 3 offers three accent hues where othala's vocabulary has four, so `accent` follows the
tertiary tone. `matugen --prefer saturation` is passed because matugen otherwise refuses to
choose between candidate source colours when it has no terminal to ask.

Emitters never learn which source was used, and none of them branches on it.

matugen is the only extra dependency in the theme path — `extra/matugen`, listed in
the `theme` module's `module.json` — so `aurora` is the preset that fails first when it is missing. That is
deliberate: the other three are unaffected, and the Settings app lists `aurora` as broken rather
than refusing to open.

## Resolution

```
presets/defaults.json, under presets/<name>/preset.json
  → [overrides] from ~/.config/othala/local.toml, merged over the preset
    → schemes/<scheme>.json, optionally overlaid with matugen(wallpaper)
      → [overrides.colors] from local.toml
        → ~/.local/state/othala/theme.json      (canonical resolved state)
```

Overrides merge into the preset *before* the scheme is read, so `[overrides] scheme = …` picks a
different scheme and `[overrides.shape] radius = 4` reshapes every preset on this machine.
`[overrides.colors]` applies afterwards, because it overrides the scheme's output rather than
the preset's input.

The resolved state is the only thing downstream consumers read:

```jsonc
{
  "preset": "nocturne", "name": "Nocturne",
  "scheme": "nocturne-dark", "variant": "dark", "match_wallpaper": false,
  "wallpaper": { "id": "wallhaven-og3p6m", "path": "/…/wallhaven-og3p6m.jpg", "override": false },
  "colors": { "base": "#0e1119", … , "ansi15": "#eef1fa" },
  "shape": { … }, "fonts": { … },
  "applied_at": "2026-09-23T13:11:35Z"
}
```

`wallpaper.override` records that the path came from `othala theme wallpaper <file>` rather than
from the preset, so `reapply` keeps it instead of snapping back.

Resolution fails loudly. A scheme missing a role, a role naming a palette key that does not
exist, a resolved colour that is not `#rrggbb`, a wallpaper id absent from the manifest, or a
preset missing `shape` or `fonts` each abort before anything is written.

## Emitters

`emit/<app>/` in a module (`modules/<layer>/<module>/emit/<app>/`) holds one emitter: an `emit.toml` saying which files it writes and how the running
application is told, and the templates those files are rendered from.

| Emitter | Output | Reload |
|---|---|---|
| `hypr` | `generated/hypr-theme.lua` | `hyprctl reload` |
| `hyprpaper` | `~/.config/hypr/hyprpaper.conf` | `hyprctl hyprpaper wallpaper` |
| `foot` | `generated/foot.ini` | none: applies to new windows |
| `tmux` | `generated/tmux.conf` | `tmux source-file` on every server |
| `starship` | `generated/starship.toml` | none: applies to the next prompt |
| `nvim` | `generated/theme.lua` | `nvim --server … --remote-expr` to each listening instance |
| `gtk3` `gtk4` | `~/.config/gtk-{3,4}.0/settings.ini` and `gtk.css` | a `gsettings` poke, which the portal broadcasts |
| `qt` | `~/.config/qt{5,6}ct/…` and `colors/othala.conf` | none: restart the application |
| `mako` | `~/.config/mako/config` | `makoctl reload` |
| `kde` | `~/.local/share/color-schemes/Othala.colors` and `OthalaAlt.colors`; fonts, icons and cursor merged into `~/.config/kdeglobals` and `kcminputrc` | the colour scheme is re-applied under its other name, then KWin reconfigures |
| `fuzzel` | `~/.config/fuzzel/fuzzel.ini` | none: read at launch |
| `hyprlock` | `~/.config/hypr/hyprlock.conf` | none: read at launch |
| `btop` | `~/.config/btop/themes/othala.theme` | none: read once at startup |
| `bat` | `~/.config/bat/themes/othala.tmTheme` | `bat cache --build` |
| `pi` | `~/.pi/agent/themes/othala.json` | none: Pi hot-reloads it |
| `librewolf` | `<profile>/chrome/userChrome.css`, one per profile | none: restart |

Applications that cannot live-reload are listed as such on purpose. Do not claim a theme switch
is instant for them.

There is deliberately **no emitter for the shell itself**: a backend reads the resolved state directly, so a fragment rendered for
it would be a second copy of the file it is already watching, stale between the two writes.

### Writing one

An emitter is data: an `emit.toml` and [minijinja](https://docs.rs/minijinja) templates beside
it. `mako`'s is the whole pattern:

```toml
# modules/desktop/hyprland/emit/mako/emit.toml
[[output]]
path = "{{ paths.config_home }}/mako/config"
template = "config.j2"

[[reload]]
hook = "makoctl"
```

```jinja
{{ header("#") }}

anchor=top-right
margin={{ shape.gap * 2 }}
font={{ fonts.ui }} {{ fonts.size }}
background-color={{ c.surface }}{{ alpha }}
```

A template sees the resolved state as it is in `theme.json` (`colors`, `shape`,
`fonts`, `wallpaper`, `variant`, …) plus:

| Name | What it is |
|---|---|
| `c.<role>` | a colour, `#rrggbb` |
| `alpha` | `shape.opacity` as two hex digits |
| `icon_theme`, `gtk_prefer_dark`, `color_scheme` | what the GTK and Qt emitters need from the variant |
| `paths.generated`, `paths.config_home`, `paths.home` | where outputs go |
| `input.<name>` | a repository file named by an `[[input]]` (starship's config, up to its marker) |
| `\|hex` | a colour without its `#` |
| `header(prefix)` | the "generated by othala, do not edit" banner, in the file's comment syntax |

Undefined names are errors — a typo in a role fails the render instead of writing an empty
string — and templates can neither read files nor run commands. An output path must be absolute
and outside the checkout. `each = "librewolf-profile"` renders an output once per LibreWolf
profile, with `profile` set to its directory, and `each = "preset"` once per shipped preset, with
`preset` set to its name; `vars = { … }` passes extra values, which is how
one Qt template serves both qt5ct and qt6ct.

Reloads are built into the CLI, never a command in the spec: `hyprctl-reload`, `hyprpaper`,
`tmux`, `nvim`, `gsettings`, `bat-cache`, `makoctl`, and `signal` with a `process` and a
`signal`. An application that needs another is a change to `cli/src/emit/`. Two rules every hook
obeys: it succeeds when the application is not running — a theme switch cannot fail because
nothing was listening — and it does not block.

Every output of every emitter is rendered before anything is written, then written together in
one transaction, so a template that fails leaves every file as it was. An emitter may own
several files, one `[[output]]` each, or none: `librewolf` has nothing to write until LibreWolf
has created a profile, and a fresh machine is not a failure.

`othala emit <app> --stdout` prints what an emitter would write against the active theme, which
is the quickest way to see a template change; `othala emit <app>` writes it and fires its reload.
With `--stdin` as well, it renders a theme state read from stdin, shaped like `theme.json`,
instead of the active one.

Two omissions are deliberate. **Qt fonts**: qt5ct and qt6ct serialise them as `@Variant(…)`
`QDataStream` blobs, which cannot be hand-written in any way that survives a Qt version bump, so
Qt applications use the fontconfig default. **GTK 4 corner radius**: libadwaita hard-codes its
radii and exposes no colour-like override. GTK 3 does take the radius, through `decoration`.

## Checklists

**Add a scheme.** Create `schemes/<name>.json` with the full palette and every role.
`.ci/check-themes.sh` to verify, then `othala theme reapply`.

**Add a preset.** Create `presets/<name>/preset.json`; keys already in `presets/defaults.json` need
not be repeated. Reference an existing scheme; set
`match_wallpaper` if its colours should follow the wallpaper. Reference a wallpaper id that
exists in `assets/wallpapers.json`, and add the preset to that entry's `themes` array. Every font
it names must be in `assets/fonts.json`. Then `othala preset use <name>`.

**Add an application.** Decide its category ([`02-stow.md`](02-stow.md)). If hybrid, add the
include line to the linked config in the application's module (`home/`). Write
`emit/<app>/emit.toml` and its templates in that module, list the emitter under `emit` in its
`module.json`, and check them with `othala emit <app> --stdout`. Add it to the emitter table
above and to SPECS.md §3.5.

## Wallpapers

`assets/wallpapers.json` describes the whole collection — 23 files, each a wallhaven id, which
is why it is keyed that way:

```jsonc
{
  "wallhaven-ml9g38": {
    "source_url": "https://w.wallhaven.cc/full/ml/wallhaven-ml9g38.png",
    "sha256": "<64 hex chars>",
    "bytes": 17729585,
    "themes": ["nocturne"],
    "attribution": "wallhaven.cc/w/ml9g38",
    "tags": ["shirayuki (artist)", "clouds", "scenery"]
  }
}
```

```sh
othala assets fetch          # download what is missing, verify every checksum
othala assets verify         # change nothing, report problems, non-zero exit
othala assets prune          # delete local files no manifest entry describes; asks first
```

Each lands as a KDE wallpaper package, so System Settings' wallpaper page lists it:
`~/.local/share/wallpapers/<id>/metadata.json` (the id, `name` or else the first two tags
title-cased as the title, `attribution` as the author) and `contents/images/<W>x<H>.<ext>`. An
optional `name` sets the title.

A download lands in a `.part` file and moves into place only once its checksum matches, so an
interrupted fetch leaves nothing that looks installed. A local file present but not matching is
never silently replaced: `fetch` stops and says so. A **checksum mismatch is a hard failure** —
the file at the other end is not the file the manifest describes, and deciding which is right
is a person's job.

`prune` deletes data that may exist nowhere else, so it lists every file and asks. With no
terminal to ask, it refuses; `--yes` is how a script means it.

```sh
othala wallpaper add https://wallhaven.cc/w/d8vg3g   # download, record, install; brings wallhaven's tags
othala wallpaper add https://example.com/dune.jpg    # any https image; the id is the file name, or --id
othala wallpaper rm wallhaven-d8vg3g                  # from the manifest and the machine
othala wallpaper tag                                  # wallhaven's tags for every wallhaven entry
othala wallpaper list orange dark                     # search by id, tag and colour name
```

### Several monitors

`wallpaper_mode` decides what each monitor shows:

```sh
othala theme set wallpaper_mode split                  # a picture per monitor, each starting on the current one
othala theme wallpaper ~/pic.png --screen DP-2         # change one monitor; names from hyprctl monitors
othala theme set wallpaper_mode stretch                # one picture across them all
othala theme set stretch.fit contain stretch.bezel 10  # whole picture; skip 10 px behind the frames
othala theme set stretch.physical true                 # size monitors by their panels; bezel is now mm
othala theme unset wallpaper_mode                      # back to the same picture everywhere
```

Check the result with `hyprctl hyprpaper listactive`, which lists each monitor's file. Under
`split`, colours matched to the wallpaper come from the primary monitor, the one at `0,0`. After
moving monitors, run `othala display save`: it records the layout and cuts the stretched pieces
again. SPECS.md §5.1 has the details.

`add`, `rm` and `tag` edit `assets/wallpapers.json`; commit it to keep the change. `rm` refuses a
wallpaper a preset names, and the one on screen. `themes` is the reverse index — the presets naming
this wallpaper — and is empty for one only ever picked in the Settings app. `tags` are wallhaven's.
The colour names (`orange`, `dark`, …) are not stored: they are worked out from the thumbnail
whenever the catalogue is built, for every wallpaper, wallhaven's or not.

A wallpaper the manifest describes but the machine does not have is a warning: the theme still
resolves and its colours still apply. The Appearance page is narrower, and lists only what is present,
because it must never offer something it cannot apply instantly.

`assets/fonts.json` lists the union of every preset's font stack, keyed by family name as a preset
writes it, with `used_for` recording the slot — swapping `ui` and `mono` is a typo that yields
a valid config and an unreadable terminal. Fonts are installed as packages, not fetched.

`othala assets fetch`, `othala wallpaper add` and `othala wallpaper tag` are the only commands
in othala that reach the network. Resolving a preset, applying one and opening the Appearance page all
work offline, by construction.
