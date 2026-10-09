# Themes

A **theme** is a complete visual identity — colours, wallpaper, geometry and fonts together.
Switching one is meant to read as a different rice, not a recolour.

Four ship:

| Theme | Scheme | Colours from | Shape | Bar |
|---|---|---|---|---|
| `nocturne` | `nocturne-dark` | the scheme | radius 14, gap 8, border 2, blurred | top, comfortable |
| `daybreak` | `daybreak-light` | the scheme | radius 10, gap 10, border 1, opaque | top, compact |
| `aurora` | `nocturne-dark` | **the wallpaper**, via matugen | radius 25, gap 10, no border, blurred | left, comfortable |
| `ember` | `ember-dark` | the scheme | radius 4, gap 4, border 1, blurred | bottom, compact |

They span both variants, both colour sources, three bar edges, both densities and radii from
nearly square to fully rounded — so an engine change that breaks one of those paths breaks a
theme somebody would notice. A fifth should earn its place the same way.

## Using them

```sh
othala theme list                 # what is installed, marking the active one
othala theme use ember
othala theme show                 # the resolved state, human-readable
othala theme show --json          # the same file every consumer reads
othala theme wallpaper ~/pic.png  # change the image, keep the theme
othala theme reapply              # re-render after editing a scheme
```

Machine-local overrides, which survive theme switches until dropped:

```sh
othala theme set shape.radius 4
othala theme set layout.bar bottom match_wallpaper true
othala theme set colors.primary '#ff0066'
othala theme unset shape.radius
othala theme unset --all
```

Keys are dotted: `scheme`, `match_wallpaper`, `wallpaper_mode`, `stretch.*`, `shape.*`, `layout.*`, `colors.*`. A value is read
as JSON where it parses and as a string otherwise, so `4` is a number, `true` is a boolean and
`#ff0066` is a string. They are written into `~/.config/othala/local.toml`, which othala never
commits — the switcher's Tweaks pane writes the same keys.

To keep a look, save it as a preset. A preset holds the theme, every override, the wallpaper set
with `othala theme wallpaper`, and under one per screen each monitor's pick:

```sh
othala preset save evening   # the look as it is now
othala preset list
othala preset use evening    # all of it back, in one transaction
othala preset rm evening
```

Presets are files on this machine, `~/.config/othala/presets/<name>.toml`, outside the
repository; the format is in SPECS.md §9. `othala theme unset --all` and switching themes leave
them alone, so `othala preset use` undoes both. A picture that is no longer on the machine is
dropped with a warning, and the theme's own wallpaper stands in. In the launcher, `>preset`
does the same.

## The schema

`themes/<name>/theme.json`:

```jsonc
{
  "name": "Nocturne",
  "scheme": "nocturne-dark",        // schemes/nocturne-dark.json; carries the light/dark variant
  "match_wallpaper": false,         // true also derives the accents from the wallpaper
  "wallpaper": "wallhaven-og3p6m",  // id in assets/wallpapers.json
  "shape":  { "radius": 14, "gap": 8, "border": 2, "blur": true, "opacity": 0.94 },
  "layout": {
    "bar": "top",                   // top | bottom | left | right; astral is always left
    "density": "comfortable",       // compact | comfortable
    "dock": false,
    "bar_modules": ["logo", "workspaces", "activeWindow",
                    "tray", "clock", "status", "power"],
    "bar_screens": "all"            // all | primary; optional, all when absent
  },
  "fonts":  { "ui": "Rubik", "mono": "JetBrainsMono Nerd Font Mono", "size": 13 }
}
```

`themes/defaults.json`, when present, is merged *under* every `theme.json` (objects key by key,
the theme wins), and everything downstream sees the merged result. It holds what all four themes
repeat: `layout.dock`, `layout.bar_modules` and `fonts.mono`. A theme that differs sets the key again.

`bar_modules` is a flat list read left to right, or top to bottom when `bar` is `left` or
`right`. astral ignores `bar` and always draws its bar on the left, where labels give way to
icons; `bar` is for the other backends. `spacer` expands to fill what is left over,
which is how one list produces a left, centre and right group without a second schema; a bar
with no spacer is simply left-aligned. `activeWindow` fills what is left over too, with its
title centred in it. `bar_screens` `primary` draws the bar on the primary monitor only, the
one at 0,0, else the first Hyprland lists; the others keep a plain frame. The module names are `logo` (the way into the launcher), `workspaces`
(with a symbol per window), `activeWindow`, `mpris` (a note: a click opens a small player, a middle click plays or pauses), `tray`, `audio`, `battery`, `theme` (the
active theme, and the way into the switcher), `notifications`, `clock` (the time; a click opens
the dashboard), `status` (a bell lit by the most urgent notification the centre has not shown
yet, which opens the centre; an icon for each setting left on (keep awake, a power profile other than balanced, night light, airplane mode, game mode, a VPN, a muted microphone); then network, Bluetooth, volume and battery icons, each opening only its own
page of the control centre beside the bar) and `power` (the control centre, whose
foot holds the session actions; the session key opens it with the keyboard on them). A backend warns about a name it does not implement and carries on.

`shape` and `fonts` are not for the shell alone. They reach Hyprland (rounding, gaps, blur,
border width), GTK and Qt (font, corner radius) and the terminal (family and size). An emitter
that ignores them produces a theme that only half applies.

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

`"match_wallpaper": true` runs [matugen](https://github.com/InioX/matugen) over the theme's
wallpaper and overlays the result onto the scheme the theme already names. It is an overlay, not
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
`packages/desktop.json` — so `aurora` is the theme that fails first when it is missing. That is
deliberate: the other three are unaffected, and the switcher lists `aurora` as broken rather
than refusing to open.

## Resolution

```
themes/defaults.json, under themes/<name>/theme.json
  → [overrides] from ~/.config/othala/local.toml, merged over the theme
    → schemes/<scheme>.json, optionally overlaid with matugen(wallpaper)
      → [overrides.colors] from local.toml
        → ~/.local/state/othala/theme.json      (canonical resolved state)
```

Overrides merge into the theme *before* the scheme is read, so `[overrides] scheme = …` picks a
different scheme and `[overrides.shape] radius = 4` reshapes every theme on this machine.
`[overrides.colors]` applies afterwards, because it overrides the scheme's output rather than
the theme's input.

The resolved state is the only thing downstream consumers read:

```jsonc
{
  "theme": "nocturne", "name": "Nocturne",
  "scheme": "nocturne-dark", "variant": "dark", "match_wallpaper": false,
  "wallpaper": { "id": "wallhaven-og3p6m", "path": "/…/wallhaven-og3p6m.jpg", "override": false },
  "colors": { "base": "#0e1119", … , "ansi15": "#eef1fa" },
  "shape": { … }, "layout": { … }, "fonts": { … },
  "applied_at": "2026-09-23T13:11:35Z"
}
```

`wallpaper.override` records that the path came from `othala theme wallpaper <file>` rather than
from the theme, so `reapply` keeps it instead of snapping back.

Resolution fails loudly. A scheme missing a role, a role naming a palette key that does not
exist, a resolved colour that is not `#rrggbb`, a wallpaper id absent from the manifest, or a
theme missing `shape`, `fonts` or `layout` each abort before anything is written.

## Emitters

`emit/<app>/` holds one emitter: an `emit.toml` saying which files it writes and how the running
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
| `fuzzel` | `~/.config/fuzzel/fuzzel.ini` | none: read at launch |
| `hyprlock` | `~/.config/hypr/hyprlock.conf` | none: read at launch |
| `btop` | `~/.config/btop/themes/othala.theme` | none: read once at startup |
| `bat` | `~/.config/bat/themes/othala.tmTheme` | `bat cache --build` |
| `librewolf` | `<profile>/chrome/userChrome.css`, one per profile | none: restart |

Applications that cannot live-reload are listed as such on purpose. Do not claim a theme switch
is instant for them.

There is deliberately **no emitter for the shell itself**: a backend reads the resolved state directly, so a fragment rendered for
it would be a second copy of the file it is already watching, stale between the two writes.

### Writing one

An emitter is data: an `emit.toml` and [minijinja](https://docs.rs/minijinja) templates beside
it. `mako`'s is the whole pattern:

```toml
# emit/mako/emit.toml
[[output]]
path = "{{ paths.config_home }}/mako/config"
template = "config.j2"

[[reload]]
hook = "makoctl"
```

```jinja
{{ header("#") }}

anchor={{ "bottom-right" if layout.bar == "bottom" else "top-right" }}
margin={{ shape.gap * 2 }}
font={{ fonts.ui }} {{ fonts.size }}
background-color={{ c.surface }}{{ alpha }}
```

A template sees the resolved state as it is in `theme.json` (`colors`, `shape`, `layout`,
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
profile, with `profile` set to its directory; `vars = { … }` passes extra values, which is how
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

**Add a theme.** Create `themes/<name>/theme.json`; keys already in `themes/defaults.json` need
not be repeated. Reference an existing scheme; set
`match_wallpaper` if its colours should follow the wallpaper. Reference a wallpaper id that
exists in `assets/wallpapers.json`, and add the theme to that entry's `themes` array. Every font
it names must be in `assets/fonts.json`. Then `othala theme use <name>`.

**Add an application.** Decide its category ([`02-stow.md`](02-stow.md)). If hybrid, add the
include line to the stowed config and the package under `stow/`. Write `emit/<app>/emit.toml`
and its templates, and check them with `othala emit <app> --stdout`. Add it to the emitter table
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
wallpaper a theme names, and the one on screen. `themes` is the reverse index — the themes naming
this wallpaper — and is empty for one only ever picked from the switcher. `tags` are wallhaven's.
The colour names (`orange`, `dark`, …) are not stored: they are worked out from the thumbnail
whenever the catalogue is built, for every wallpaper, wallhaven's or not.

A wallpaper the manifest describes but the machine does not have is a warning: the theme still
resolves and its colours still apply. The switcher is narrower, and lists only what is present,
because it must never offer something it cannot apply instantly.

`assets/fonts.json` lists the union of every theme's font stack, keyed by family name as a theme
writes it, with `used_for` recording the slot — swapping `ui` and `mono` is a typo that yields
a valid config and an unreadable terminal. Fonts are installed as packages, not fetched.

`othala assets fetch`, `othala wallpaper add` and `othala wallpaper tag` are the only commands
in othala that reach the network. Resolving a theme, applying one and opening the switcher all
work offline, by construction.
