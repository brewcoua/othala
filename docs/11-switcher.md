# The switcher

The switcher is a module inside the shell, not a CLI chore. It is the primary way a theme
changes, and the seamlessness of that switch is the point of the project.

`SUPER + o` opens it; the bar's `theme` module and the control centre's Themes row are the other ways in. It ships with `astral`;
`minimal` has no switcher, and `othala theme use` from a terminal is how a theme changes there.

## The four tabs

**Themes.** A card grid. Each card carries the theme's wallpaper thumbnail, its name, the scheme
it resolves to and a row of swatches. Themes the engine could not resolve are listed underneath
with the reason the engine gave, rather than quietly dropped.

**Wallpapers.** A grid over every wallpaper installed on this machine, independent of themes.
Picking one runs `othala theme wallpaper`: the active theme stays active, only the image changes,
and one chip puts the theme's own wallpaper back.

**Schemes.** A swatch list. A theme names its own scheme in the repository, so choosing one here
is an *override*: it writes `scheme` into `[overrides]` and pins every theme to it until it is
dropped again. The pane says so, because a setting that silently outlives the theme it was
chosen for is the kind of thing one spends an evening hunting.

**Tweaks.** Radius, gap, border width, blur, opacity, bar edge, density, font size, and the
"match colours to wallpaper" toggle. Each writes an `[overrides…]` key into
`~/.config/othala/local.toml`, so a tweak survives a theme switch until it is reset — from the
terminal, `othala theme unset --all`.

## Hover, click, escape

Hovering a theme card assigns its resolved catalogue entry to `Theme.preview`, and every colour,
radius, gap and font in the shell is a binding over the preview when there is one and the
applied state otherwise. The whole shell repaints under the cursor, having written nothing and
spawned nothing.

Hovering a scheme previews the colour swap alone. A theme that derives its colours from its
wallpaper gets no scheme preview rather than a wrong one: what a scheme means for such a theme is
the engine's decision, not the shell's.

Clicking commits, and the preview deliberately outlives the click. An apply takes a moment, and
falling back to the old theme for the length of it is exactly the flicker the switcher exists to
avoid. Moving the pointer away clears it, by which time the state file has caught up.

`Esc` closes and clears the preview, which is the same thing as reverting.

## What one click actually does

The shell resolves nothing and writes nothing. A click spawns the CLI, and the CLI's own write
of `theme.json` is what repaints the shell.

```
click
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

One command runs at a time. A click landing mid-apply replaces whatever was queued rather than
interrupting the run — an apply is half a dozen emitters and a reload hook each, and killing it
halfway leaves the fragments disagreeing with `theme.json`. A non-zero exit surfaces the CLI's
last `error:` line in the switcher's footer.

### Where a click lands, application by application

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
                    "themes": ["nocturne"], "attribution": "…" } ],
  "broken":     [ { "theme": "aurora", "error": "…is not on this machine" } ],
  "overrides":  { /* the [overrides] sections of local.toml, for the Tweaks pane */ }
}
```

A theme that does not resolve goes into `broken` rather than aborting the build: one unusable
theme must not cost the switcher the other three. The catalogue is derived data, so every apply
rebuilds it when anything it derives from — `themes/`, `schemes/`, `assets/wallpapers.json`,
`local.toml` or the installed wallpapers — is newer. The switcher offers a manual rebuild, and
a shell that finds no catalogue at all builds one, once.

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
