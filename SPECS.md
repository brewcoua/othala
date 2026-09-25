# othala specification

`othala` (ᛟ: ancestral estate, inheritance, the homestead) is the single source of truth for
dotfiles, configuration, scripts and documentation across every machine its owner runs. Machines
are named for runes (`thurisaz` is the laptop); othala is the estate they are provisioned from.

**Status: implemented, except `othala diff`.** The CLI, the stow layer, the shell environment,
the look engine and its emitters, astral and its switcher, the look library, the minimal
backend, the documentation, the static checks and `install.sh` all exist and work: one
`curl … | sh` takes a fresh Arch install to a desktop whose entire look changes from inside the
shell. `othala diff` (§7) is the exception, and for that one command this document is still a
contract rather than a description. §13 tracks what is done. Read this document before adding a
file to this repository.

Target platform is **Arch Linux with Hyprland**. The previous generation of this setup
(chezmoi, Fedora, Sway, fish, at `codeberg.org/brewcoua/dotfiles`) is the migration source and
is referenced throughout; it is not a supported target.

## 1. Purpose and principles

othala exists to do two things well:

1. take a bare Arch install to a complete, personal working environment with one command;
2. let the entire desktop look change at runtime, from inside the shell, with no flicker and no
   provisioning step.

Nine rules follow from that. They are enforceable, and a change that breaks one is a bug.

**Standalone.** No upstream rice framework. [caelestia](https://github.com/caelestia-dots/shell)
is the aesthetic reference and nothing more: no `caelestia-cli`, no caelestia IPC, no vendored
QML. Every dependency must be replaceable without touching an unrelated component.

**Modular.** Components swap independently. The shell backend, the look, the terminal and the
launcher are separate axes.

**Shape is hand-written and stowed; appearance is generated and included.** No tracked config
file contains a hex colour, a corner radius, or a font name. See §2 and §3.

**One resolved look state, two front-ends.** See §3 and §4.

**Idempotent.** Every command is safe to re-run. Re-running with nothing drifted changes
nothing and exits zero.

**Declarative data, dumb scripts.** Behaviour lives in JSON under `looks/`, `schemes/`,
`assets/` and `packages/`. Scripts only apply it.

**Everything preinstalled.** Bootstrap installs every look, scheme, wallpaper and font. A look
switch never downloads, installs, or waits.

**Bootstrappable.** One `curl … | sh` on a bare Arch install, with no toolchain prerequisite
beyond what `pacman` provides.

**No secrets.** The repository commits none, ever. Secrets live in `pass` backed by GPG.

Non-goals: this is not Nix, not a framework for other people, not multi-distro, and not a
secret store.

## 2. Repository layout and the stow layer

```
othala/
├── SPECS.md  README.md  install.sh
├── bin/othala               bin/oth -> othala
├── lib/            # common.sh link.sh doctor.sh look.sh emit.sh gtk.sh
│                   # shell.sh assets.sh pkg.sh system.sh bootstrap.sh
├── stow/                    # stow directory; one package per top-level entry
│   ├── hypr/.config/hypr/…
│   ├── zsh/{.zshenv,.config/zsh/…}
│   ├── nvim/.config/nvim/…
│   ├── othala/.local/bin/{othala,oth}   # the CLI on PATH
│   └── foot/ tmux/ git/ starship/ btop/ bat/ yazi/ librewolf/
├── looks/<name>/look.json   # the switchable unit
├── schemes/<name>.json      # colour schemes, shared between looks
├── emit/<app>.sh            # one emitter plus reload hook per app
├── assets/
│   ├── wallpapers.json
│   └── fonts.json
├── shells/                  # pluggable shell backends
│   ├── astral/
│   │   ├── profile.json     # what it is, what it needs, how to start it
│   │   └── stow/astral/.config/quickshell/astral/
│   │       └── {shell.qml,services/,components/,modules/}
│   └── minimal/
│       ├── profile.json
│       ├── emit/waybar.sh   # emitters only this backend needs (§6.2)
│       └── stow/waybar/.config/waybar/modules.jsonc
├── system/                  # root-owned files, copied with sudo, never linked
│   └── etc/
│       ├── greetd/config.toml
│       ├── default/grub
│       ├── default/grub-btrfs/config
│       ├── snapper/configs/root
│       ├── conf.d/snapper
│       ├── snap-pac.ini
│       └── pacman.d/hooks/95-grub-mkconfig.hook
├── packages/*.json
├── docs/
├── .pre-commit-config.yaml  # the static checks, and the hooks that run them
└── .ci/                     # check.sh plus one script per repository-specific check
```

`lib/common.sh` is a port of the helper block at
`~/.local/share/chezmoi/home/.chezmoitemplates/common.tmpl`: `log_info`, `log_warn`,
`log_error`, `die`, `require_cmd`, `ensure_cmd`. Reuse it rather than writing new logging.
Set `local log_scope=<subsystem>` at the top of an entry point to label its lines, and use
`log_step` for the numbered steps of a composite command. Output is coloured only when stderr is a
terminal, `NO_COLOR` is unset and `TERM` is not `dumb`; `OTHALA_COLOR=always|never` overrides
that, as do `CLICOLOR_FORCE` and `FORCE_COLOR`. Everywhere else it is the plain `info:`, `warn:`,
`error:` prefixes, which scripts and `look_index_build` parse.

The `othala` package is the CLI itself: it links `~/.local/bin/othala` and `~/.local/bin/oth`
back to `bin/`, so the checkout never has to be added to `PATH` by hand.

### 2.1 How stow is invoked

GNU stow is the symlink layer. The canonical invocation is:

```sh
stow --dir stow --target "$HOME" --no-folding --restow hypr zsh nvim
```

Four constraints apply, each because the alternative causes a specific failure.

**Always pass `--no-folding`.** Stow's default "tree folding" replaces a missing target
directory with a single symlink, so `~/.config/hypr` becomes a link into the repository.
Anything written into that directory afterwards, including a generated fragment, lands inside
the working tree and shows up as an untracked file. `--no-folding` creates real directories and
links individual files.

**Never pass `--adopt`.** It resolves a conflict by moving the user's existing file into the
repository, silently overwriting tracked content with whatever was on the machine.

**Use `--restow` to re-apply and `-D` to remove.** `--restow` is what makes `othala link`
idempotent. `-D` is what makes a shell backend swap clean (§6).

**Never stow a generated file.** See §2.2.

### 2.2 Three categories of config file

Every managed application falls into exactly one category. Placing an application in the wrong
one either breaks look switching or clobbers a tracked file, so the classification is part of
the contract.

| Category | Meaning | Applications |
|---|---|---|
| **Stowed** | Hand-written, symlinked, never rewritten by othala | `othala`, `git`, `zsh` |
| **Hybrid** | Hand-written and stowed, includes a generated fragment by absolute path | `hypr`, `foot`, `tmux`, `starship`, `nvim`, `bat`, `librewolf` |
| **Generated** | Config format has no include mechanism; the emitter writes the whole file into `~/.config/<app>/` and stow owns no package for it | `hyprpaper`, `mako`, `gtk-3.0`, `gtk-4.0`, `qt5ct`, `qt6ct`, `fuzzel`, `hyprlock`, `btop` |

Several entries have moved since this table was first written, all for the same reason — the
category follows what the application's own configuration can do, not what would be tidy.
`.ci/check-categories.sh` holds the repository to the table: it fails when an application
appears twice, when a stowed or hybrid one has no package in `stow/`, when a package in `stow/`
is not named here, or when a generated one has a package — which would mean an emitter writing
straight through a symlink into this repository.

`librewolf` is hybrid with the inclusion running backwards. A LibreWolf profile directory is
named `<random>.<profile>`, so nothing inside it has a path stow could target: the generated
`userChrome.css` is what lands in the profile, and it `@import`s the hand-written
`~/.librewolf/chrome.css` that stow does own. Shape stays tracked and appearance stays
generated, which is what §1's rule asks for; only the direction differs.

Kvantum was listed as generated and is not managed at all. A Kvantum theme is a palette *and*
an SVG sheet, so generating one from a look would mean vendoring SVGs to recolour — the kind of
dependency this repository exists without (§1). qt5ct and qt6ct with the Fusion style give full
palette control and carry no asset, which is what `emit/qt.sh` writes.

`btop` and `bat` both find their theme by name in a directory of their own rather than by a
path in a config file, so their emitters write into `~/.config/btop/themes/othala.theme` and
`~/.config/bat/themes/othala.tmTheme`. That difference in mechanism is not what separates them.
`bat` is hybrid: its configuration is hand-written, stowed, and says `--theme="othala"` — an
include by name. `btop` is generated and owns no stow package at all, because btop rewrites its
entire configuration file when it exits: a symlinked `btop.conf` would write every setting
changed in its menu back into this repository. `color_theme = "othala"` is set once, by hand,
and btop preserves it across its own rewrites.

`yazi` was listed as stowed and is not managed. It runs on its defaults; the only thing othala
supplies is the `y` shell function that changes directory on exit (§8).

Root-owned files are outside this classification too, for a different reason: they are not in
`$HOME` and are not symlinks at all (§2.4).

Shell backends are outside this classification. Their configuration lives in
`shells/<name>/stow/` and their appearance comes from the resolved state directly (§4.3), so
neither `stow/` nor the table above owns them. A backend that drives a program rather than
drawing its own surfaces is the exception: `minimal` runs waybar, whose stylesheet is generated
and whose `config.jsonc` is generated around a stowed `modules.jsonc`, by an emitter the
backend ships itself (§6.2). The categories still hold; the files simply live under
`shells/minimal/` instead of `stow/` and `emit/`.

A backend may take over an application listed above. `astral` is its own notification daemon,
its own launcher and its own lock screen, so `mako`, `fuzzel` and `hyprlock` must not run
alongside it. Their emitters still render — they are the fallback when no backend is installed,
and `othala shell use minimal` will want them — but the backend names what it replaces in
`profile.json`, and `othala doctor` reports any of them found running. Two notification daemons
is the case worth naming: neither can detect the other, the second to ask for the D-Bus name
simply never receives anything, and the only symptom is notifications going somewhere nobody
is looking.

Hybrid includes always point at `~/.local/state/othala/generated/`, never at a path beside the
config. That is a second line of defence: even if `--no-folding` were dropped, a generated file
could not land in the repository.

Before adding an emitter for a new application, confirm which category it belongs to by
checking whether its config format supports an include directive. `foot` has `include=`,
Hyprland configures in Lua as of 0.56 and includes with `require`, tmux has `source-file`,
starship has no include at all: its config ends with an `# othala:palette` marker, and the
emitter copies everything above that marker into the state directory followed by the active
look's palette. `mako` and `hyprpaper` have neither an include nor a marker trick, which is why
they are fully generated.

### 2.3 Conflicts and backups

`othala link` runs a conflict pre-pass before invoking stow. Any target path that already
exists and is not a symlink into this repository is moved to
`~/.local/state/othala/backup/<timestamp>/`, preserving its relative path. Stow then runs
against a clean target and never reports a conflict in normal operation. If stow does report
one, that is a bug in the pre-pass, not something to resolve with `--adopt`.

Recovery: the backup directory is never pruned automatically. To restore, copy the file back
and re-run `othala link`, which will back it up again on the next run.

### 2.4 Root-owned files

Everything above lives in `$HOME` and is a symlink into the checkout. `system/` is the one
exception, and `othala system` is the one command that touches it:

```
system/etc/greetd/config.toml                   →  /etc/greetd/config.toml
system/etc/default/grub                         →  /etc/default/grub
system/etc/default/grub-btrfs/config            →  /etc/default/grub-btrfs/config
system/etc/snapper/configs/root                 →  /etc/snapper/configs/root
system/etc/conf.d/snapper                       →  /etc/conf.d/snapper
system/etc/snap-pac.ini                         →  /etc/snap-pac.ini
system/etc/pacman.d/hooks/95-grub-mkconfig.hook →  /etc/pacman.d/hooks/95-grub-mkconfig.hook
```

The tree mirrors `/`, so a file's destination is its path with `system/` removed. Files are
**copied with sudo, never symlinked**. A root process must not take its configuration — and in
greetd's and GRUB's case its command line — from a directory the invoking user can write: a
symlink there would turn "edit a file in your own checkout" into "run anything you like as
root, before anyone has logged in or after the next reboot". The copy costs one command after a
`git pull`; the link would cost the boundary between the user and root.

`othala system` compares before it copies, so re-running it is a no-op. A destination that
exists and differs is moved to `~/.local/state/othala/backup/<timestamp>/` first, exactly as
the link pre-pass does (§2.3), because a file already there is either the package's own default
or an edit made on this machine, and neither should vanish. Files land `0644 root:root`. There
is no per-file mode table: none of these holds a secret, and adding the machinery before a file
needs it would be machinery for nothing.

Five of the seven are in their package's `backup=()` array — `/etc/greetd/config.toml`,
`/etc/default/grub`, `/etc/default/grub-btrfs/config`, `/etc/conf.d/snapper` and
`/etc/snap-pac.ini` — so pacman writes a `.pacnew` beside them on upgrade instead of replacing
them. That is the intended behaviour and the reason to check `pacdiff` after upgrading any of
those packages, not a conflict to resolve. The other two are not any package's file:
`/etc/snapper/configs/root` is generated once by `snapper -c root create-config /` and then
owned by this repository, and the pacman hook is othala's own invention.

The greeter is also the one screen that cannot follow the look. It runs before any user
session exists, so it has no access to the resolved state, no fragments to include, and no way
to be reloaded when a look changes — which is why `system/etc/greetd/config.toml` is
hand-written, contains no colour, and is not a category in §2.2.

Nothing in `system/` is a §2.2 category, and that is deliberate rather than an omission.
`.ci/check-categories.sh` cross-checks every row of that table against a package in `stow/`, so
a category for the boot stack would fail the check, correctly: these files are not stowed, do
not live in `$HOME`, and are not generated from a look. They are a fourth kind, and this section
is the whole specification of it.

`othala system` additionally enables the **system** units those files configure. They have to be
system units — every one of them either starts a session, or runs when no session exists:

| Unit | Why othala enables it |
|---|---|
| `greetd.service` | what starts a session at all, so it cannot be left to a user instance that only exists once a session has started |
| `grub-btrfsd.service` | watches `/.snapshots` and regenerates the snapshot submenu. Without it a snapshot exists on disk but never appears in the boot menu — the half of the feature you only find missing when you need it |
| `snapper-timeline.timer` | creates the hourly snapshots the daily and weekly buckets in `/etc/snapper/configs/root` are filled from. snapper has no "create daily" setting; the buckets are retention, not creation |
| `snapper-cleanup.timer` | the only thing that applies `NUMBER_LIMIT` and the timeline buckets. snap-pac creates a pair per pacman transaction and nothing else ever deletes one, so without this timer the whole retention config is decorative and the disk fills |

Units are **enabled, not started**. Starting greetd mid-bootstrap would take away the terminal
bootstrap is running in, and the rest have nothing to do until the next boot anyway — that boot's
job. Enabling greetd takes tty1 over from the getty, because `greetd.service` declares
`Conflicts=getty@tty1.service`, so nothing has to be disabled by hand.

Enabling greetd works through an alias rather than a `WantedBy`: `greetd.service`'s `[Install]`
section is the single line `Alias=display-manager.service`, and `graphical.target` declares
`Wants=display-manager.service`. `othala system` therefore tests `systemctl is-enabled`, which
reports `enabled` on the strength of that alias, rather than looking for a `.wants` link that
will never exist.

Nothing is installed under `/etc/systemd/system/`, so `othala system` needs no `daemon-reload`.
Worth recording because the reverse was nearly built: an earlier draft overrode
`snapper-timeline.timer` to `OnCalendar=daily`, which would have made `TIMELINE_LIMIT_HOURLY`
unfillable — a bucket can only hold a snapshot taken in that hour.

### 2.5 Snapshots

`othala snapshot <command…>` brackets a command with a snapper `pre`/`post` pair, both created
with `--cleanup-algorithm number` so `snapper-cleanup.timer` can expire them under
`NUMBER_LIMIT`. It is an adaptation of the widely circulated `snp` script, and exists as an
othala command rather than a second script so that it inherits `log_*`, `run`, `DRY_RUN`, the
usage text and doctor instead of growing its own conventions.

Three rules define it:

- **The command's exit status is the command's.** A failed command still gets its post snapshot,
  because that pair is exactly the diff worth reading, and then `othala snapshot` exits with the
  status the command produced. The script it is adapted from swallows it.
- **The command is run, not evaluated.** `"$@"` directly, never `eval "$*"`, so quoting and
  arguments containing spaces survive.
- **Everything after `snapshot` belongs to the command.** `othala snapshot make -n` passes `-n`
  to make. othala's own options therefore have to come first: `othala --dry-run snapshot make
  install`. This is the one place where §7's "options may trail" does not hold, and it cannot be
  otherwise.

`EMPTY_PRE_POST_CLEANUP="yes"` in the tracked snapper config means a command that changed nothing
leaves no pair behind, which is what makes the `snp` alias cheap enough to use reflexively.

`pacman` is the one thing not worth wrapping: snap-pac already snapshots every pacman
transaction, the AUR helpers included, so wrapping `-Syu` would only create a redundant second
pair. That is also why `othala update` has no snapshot around it.

`othala update` is the maintenance loop of `docs/90-maintenance.md` as one command, and is
composition only — every step is a command that exists on its own. The order matters in three
places: the pull comes first because everything after it acts on what it brought, the upgrade
comes before `sync pkg` so a newly declared package installs against current databases rather
than a stale `-Sy`, and `link` comes before the look because fragments are only read through
configs that are already symlinked.

A pull that moves `HEAD` has replaced the libraries this process already sourced, so `othala
update` re-execs itself once — guarded by `OTHALA_UPDATE_RESUMED` so it cannot loop — and the
remaining steps run from the new checkout rather than the old code.

## 3. The look model

A **look** is a complete visual identity: colours, wallpaper, geometry, and fonts together.
Switching one is meant to read as a different rice, not a recolour.

### 3.1 Look schema

```jsonc
// looks/nocturne/look.json
{
  "name": "Nocturne",
  "scheme": "nocturne-dark",        // schemes/nocturne-dark.json; carries the light/dark variant
  "match_wallpaper": false,         // true derives the accent roles from the wallpaper (§3.3)
  "wallpaper": "wallhaven-ml9g38",  // id in assets/wallpapers.json
  "shape": {
    "radius": 16,                   // px, corner rounding
    "gap": 8,                       // px, window and widget gaps
    "border": 2,                    // px, border width
    "blur": true,
    "opacity": 0.92
  },
  "layout": {
    "bar": "top",                   // top | bottom | left | right
    "density": "comfortable",       // compact | comfortable
    "dock": false,
    // "spacer" expands to fill; everything after one is pushed to the far end
    "bar_modules": ["workspaces", "window", "spacer", "mpris", "spacer",
                    "tray", "audio", "battery", "look", "notifications", "clock"]
  },
  "fonts": {
    "ui": "Rubik",
    "mono": "MesloLGS Nerd Font Mono",
    "size": 13
  }
}
```

`bar_modules` is a flat list, read left to right on a horizontal bar. The entry `spacer`
expands to fill the space left over, which is how one list produces a left group, a centre
group and a right group without a second schema; a bar with no spacer is simply left-aligned.
The other names are `workspaces`, `window`, `mpris`, `tray`, `audio`, `battery`, `look` (the
active look, and the way into the switcher), `notifications` and `clock`. A backend warns on a
name it does not implement and carries on, so a look is never unusable because a bar module is
missing.

`shape` and `fonts` are not decoration for the shell alone. They reach Hyprland (rounding,
gaps, blur, border width), GTK and Qt (font, corner radius), and the terminal (font family and
size). An emitter that ignores them produces a look that only half applies.

### 3.2 Colour schemes and the role vocabulary

`schemes/<name>.json` carries a `variant` (`dark` or `light`), a raw `palette` and a `roles`
map, where a role references a palette key rather than repeating a hex value. A role may also
carry a literal `#rrggbb`, for the one-off colour that belongs to no palette entry. This indirection is inherited from
`home/.chezmoidata/20-themes.yaml` in the previous repository and is kept because it makes a
scheme editable in one place.

The role vocabulary is fixed. Every scheme defines all of it, and every emitter may rely on all
of it. Names follow Material 3 so that matugen output maps in without translation.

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

A scheme missing a role fails CI (§12) rather than falling back silently. A silent fallback
produces an unreadable widget somewhere nobody looks.

### 3.3 Two colour sources, one output

Every look names a curated scheme. `"match_wallpaper": true` additionally runs
[matugen](https://github.com/InioX/matugen) over the look's wallpaper and overlays the result
onto that scheme. Emitters never learn which was used, and no emitter branches on it. The
switcher exposes this as the per-look "match colours to wallpaper" toggle.

It is an overlay rather than a replacement because matugen does not produce the whole
vocabulary. It supplies the fifteen Material 3 roles (`base` through `border_active`, minus
`success` and `warning`); the scheme underneath keeps `success`, `warning` and `ansi0`-`ansi15`.
Terminal colours in particular must not come from matugen: its `base16` block is derived from
the same tonal palettes as everything else, and renders as sixteen near-greys, which would
leave red and green indistinguishable in a terminal.

Material 3 offers three accent hues where othala's vocabulary has four, so `accent` follows the
tertiary tone. `matugen --prefer saturation` is passed because matugen refuses to choose
between candidate source colours when it has no terminal to ask.

### 3.4 Resolution

```
looks/<name>/look.json
  → [overrides] from ~/.config/othala/local.toml, merged over the look
    → schemes/<scheme>.json, optionally overlaid with matugen(wallpaper)
      → [overrides.colors] from local.toml
        → ~/.local/state/othala/look.json      (canonical resolved state)
```

Overrides are merged into the look *before* the scheme is read, so `[overrides] scheme = …`
picks a different scheme and `[overrides.shape] radius = 4` reshapes every look on this
machine. `[overrides.colors]` is applied afterwards, since it overrides the scheme's output
rather than the look's input.

`look.json` in the state directory is the only thing downstream consumers read:

```jsonc
{
  "look": "nocturne", "name": "Nocturne",
  "scheme": "nocturne-dark", "variant": "dark", "match_wallpaper": false,
  "wallpaper": { "id": "wallhaven-og3p6m", "path": "/…/wallhaven-og3p6m.jpg", "override": false },
  "colors": { "base": "#0e1119", … , "ansi15": "#eef1fa" },   // every role, resolved to hex
  "shape": { … }, "layout": { … }, "fonts": { … },
  "applied_at": "2026-09-23T13:11:35Z"
}
```

`wallpaper.override` records that the path came from `othala look wallpaper <file>` rather than
from the look, so `othala look reapply` keeps it instead of snapping back.

Resolution fails loudly. A scheme missing a role, a role naming a palette key that does not
exist, a resolved colour that is not `#rrggbb`, a wallpaper id absent from the manifest, or a
look missing `shape`, `fonts` or `layout` each abort before anything is written.

### 3.5 Emitters

`emit/<app>.sh` reads the resolved state and writes the files it owns. Each emitter declares
its output paths and its reload hook. Required emitters:

| Emitter | Output | Reload |
|---|---|---|
| `hypr` | `generated/hypr-look.lua` | `hyprctl reload` |
| `hyprpaper` | `~/.config/hypr/hyprpaper.conf` | `hyprctl hyprpaper wallpaper` |
| `foot` | `generated/foot.ini` | none: applies to new windows; running windows keep their colours |
| `tmux` | `generated/tmux.conf` | `tmux source-file` on every server |
| `starship` | `generated/starship.toml` (whole config; `STARSHIP_CONFIG` points at it) | none: applies to the next prompt |
| `nvim` | `generated/look.lua` | `nvim --server … --remote-expr` to each listening instance |
| `gtk3` `gtk4` | `~/.config/gtk-{3,4}.0/settings.ini` and `gtk.css` | `gsettings set` poke, which the portal broadcasts to running applications |
| `qt` | `~/.config/qt{5,6}ct/qt{5,6}ct.conf` and `colors/othala.conf` | none: Qt offers no way to push a palette into a running process; restart |
| `mako` | `~/.config/mako/config` | `makoctl reload` |
| `fuzzel` | `~/.config/fuzzel/fuzzel.ini` | none: read at launch |
| `hyprlock` | `~/.config/hypr/hyprlock.conf` | none: read at launch |
| `btop` | `~/.config/btop/themes/othala.theme` | none: read once at startup, so a running instance keeps the colours it started with |
| `bat` | `~/.config/bat/themes/othala.tmTheme` | `bat cache --build`, which compiles the theme into the cache bat actually reads |
| `librewolf` | `<profile>/chrome/userChrome.css`, one per profile in `profiles.ini` | none: parsed when a window opens; restart |

A shell backend may ship emitters of its own, in `shells/<name>/emit/`, and othala runs them
only while that backend is installed. `minimal` ships one: `waybar`, writing
`~/.config/waybar/config.jsonc` and `style.css`, reloaded with `SIGUSR2`. Nothing else here
uses waybar, and `emit/` is meant to hold what every machine needs whatever shell it runs, so
putting it there would make the global set depend on one backend's choices. This is also what
lets a backend be added without editing `emit/`, which §6.2 requires.

There is deliberately no emitter for the shell. A backend reads
`~/.local/state/othala/look.json` itself, so a fragment rendered for it would be a second copy
of the file it is already watching, stale between the two writes (§4.3).

Applications that cannot live-reload are listed as such deliberately. Do not claim a look
switch is instant for them; document the restart.

An emitter may own several files: `output` prints one path per line, and `emit` renders each in
turn, passing the path so the emitter knows which file it was asked for. It may also own none —
`emit/librewolf.sh` has nothing to write until LibreWolf has created a profile, and a fresh
machine is not a failure.

Two omissions are deliberate and must not be quietly filled in. Qt fonts: qt5ct and qt6ct
serialise them as `@Variant(...)` `QDataStream` blobs, which cannot be written by hand in any
way that survives a Qt version bump, so Qt applications use the fontconfig default rather than
the look's UI font. GTK 4 corner radius: libadwaita hard-codes its radii and exposes no
colour-like override, so there is nothing to write that would not be a guess at a selector.
GTK 3 does take the radius, through its `decoration` rule.

Each emitter is a standalone script taking a subcommand: `output` prints the paths it owns,
`emit [state.json]` renders them, `reload` fires the hook alone. `lib/emit.sh` supplies the
runtime (`emit_color`, `emit_shape`, `emit_font`, `emit_header`, atomic writes, `--dry-run`),
so an emitter is three functions and a `emit_run "$@"`. A reload hook must succeed when the
application is not running: a look switch cannot fail because nothing was listening.

### 3.6 The library

Four looks ship, chosen to span the axes the schema exposes rather than to be four variations on
one idea. A fifth should earn its place the same way: by being the first look to demonstrate
something.

| Look | Scheme | Colours from | Shape | Bar |
|---|---|---|---|---|
| `nocturne` | `nocturne-dark` | the scheme | radius 14, gap 8, border 2, blurred | top, comfortable |
| `daybreak` | `daybreak-light` | the scheme | radius 10, gap 10, border 1, opaque | top, compact |
| `aurora` | `nocturne-dark` | **the wallpaper** (matugen) | radius 18, gap 6, border 3, blurred | bottom, comfortable, dock |
| `ember` | `ember-dark` | the scheme | radius 4, gap 4, border 1, blurred | bottom, compact |

Between them they cover both variants, both colour sources (§3.3), both bar edges, both
densities, radii from nearly square to fully rounded, and two UI typefaces — so a change to the
engine that breaks one of those paths breaks a look somebody would notice, and
`.ci/render-looks.sh` renders every one of them on every commit.

`aurora` is the one that reaches for matugen (`extra/matugen`), which makes it the look that
fails first when matugen is missing. That is deliberate: the other three are unaffected, and the switcher lists
it as broken rather than refusing to open (§4.6).

### 3.7 Checklists

**Add a scheme.** Create `schemes/<name>.json` with the full palette and every role. Run
`othala look reapply`. Run the CI role check locally.

**Add a look.** Create `looks/<name>/look.json`. Reference an existing scheme, and set
`match_wallpaper` if its colours should follow the wallpaper. Reference a wallpaper id that
exists in `assets/wallpapers.json`, and add the look to that entry's `looks`. Every font it
names must be in `assets/fonts.json`. Run `othala look use <name>`.

**Add an application.** Decide its category (§2.2). If hybrid, add the include line to the
stowed config and a package under `stow/`. Write `emit/<app>.sh` with an output path and a
reload hook. Add it to the emitter table above and to `docs/10-looks.md`.

## 4. The switcher

The switcher is a Quickshell module inside the shell, not a CLI chore. It is the primary way a
look changes, and the seamlessness of that switch is the point of the project.

### 4.1 Surfaces

A single overlay with four tabs:

- **Looks**: a card grid. Each card carries the look's wallpaper thumbnail, its name, the
  scheme it resolves to and a row of swatches. Looks the engine could not resolve are listed
  underneath with the reason it gave, rather than quietly dropped.
- **Wallpapers**: a grid over every wallpaper installed on this machine, independent of looks.
  Picking one is `othala look wallpaper`: the active look stays active, and one chip puts its
  own wallpaper back.
- **Schemes**: a swatch list. A look names its own scheme in the repository, so choosing one
  here is an override — it writes `scheme` into `[overrides]` and pins every look to it until
  it is dropped again. The pane says so, because a setting that silently outlives the look it
  was chosen for is the kind of thing one spends an evening hunting.
- **Tweaks**: radius, gap, border width, blur, opacity, bar edge, density, font size, and the
  "match colours to wallpaper" toggle. Each writes an `[overrides…]` key in
  `~/.config/othala/local.toml`, so a tweak survives a look switch until it is reset.

Bound to `SUPER + o`, and reachable from the bar's `look` module.

### 4.2 Interaction

Hovering a look card assigns its resolved catalogue entry to `Look.preview`, and every colour,
radius, gap and font in the shell is a binding over the preview when there is one and the
applied state otherwise — so the whole shell repaints under the cursor, having written nothing
and spawned nothing. Hovering a scheme previews the colour swap alone, and a look that derives
its colours from its wallpaper gets no scheme preview rather than a wrong one: what a scheme
means for a look is the engine's decision, not the shell's.

Clicking commits, and the preview deliberately outlives the click: an apply takes a moment, and
falling back to the old look for the length of it is the flicker the switcher exists to avoid.
Moving the pointer away clears it, by which time `look.json` has caught up. `Esc` closes and
clears the preview, which is the same thing as reverting.

### 4.3 Apply path

The shell resolves nothing and writes nothing. A click spawns the CLI, and the CLI's own write
of `look.json` is what repaints the shell.

```
click
 └─ spawn `othala look use <name>`   (or look wallpaper / look set / look unset)
      ├─ resolve: look → scheme → overrides → matugen   (§3.4)
      ├─ write ~/.local/state/othala/look.json
      │    → services/Look.qml FileView
      │    → shell repaints, no restart, no reload
      ├─ emitters write fragments
      │    → reload hooks fire: hyprctl reload, makoctl reload,
      │      tmux source-file, nvim remote, gsettings poke
      └─ refresh the catalogue (§4.6) if anything it derives from has moved
```

The shell **never writes application fragments itself**, and never resolves a look. That logic
lives once, in the CLI, for two reasons: looks must work headlessly over SSH with no Wayland
session, and they must survive swapping the shell backend for one that is not QML.

One command runs at a time. A click that lands mid-apply replaces whatever was queued rather
than interrupting the run, because an apply is half a dozen emitters and a reload hook each,
and killing it halfway leaves the fragments disagreeing with `look.json`. A non-zero exit
surfaces the CLI's last `error:` line in the switcher's footer.

### 4.4 Thumbnails

`~/.cache/othala/thumbs/<wallpaper id>.png`, 480×270, cropped from the centre, written with
ImageMagick — `magick` on 7, `convert` on 6. The collection is roughly 113 MB across 23 files,
so the gallery must not decode originals at open time. Thumbnails are built by the look engine
as it builds the catalogue, and only when the source is newer than the thumbnail. Neither
binary being installed is not an error: the switcher falls back to the full-size image.

Resolving a look that matches its wallpaper runs matugen, which is far too slow to repeat for
every look on every catalogue build, so matugen output is cached under
`~/.cache/othala/matugen/`, keyed by the image path, its mtime and size, and the variant.

### 4.5 Locality

The switcher lists only what is already installed: a wallpaper appears only if the file is
present under `~/.local/share/othala/wallpapers`. No network call, no install step, no spinner.

### 4.6 The catalogue

§4.3 forbids the shell from resolving a look; §4.2 requires it to show what every look would
look like before any of them is applied. The reconciliation is a file. `othala look index`
resolves every look and writes `~/.local/state/othala/looks.json`, which the shell watches with
the same kind of `FileView` it uses for `look.json`, so a hover preview is a binding rather than
a subprocess.

```jsonc
{
  "generated_at": "2026-09-23T11:04:12Z",
  "looks":      [ /* each look exactly as look.json would hold it, minus applied_at and plus
                     wallpaper.thumb — so an entry can be previewed unchanged */ ],
  "schemes":    [ { "scheme": "nocturne-dark", "variant": "dark", "colors": { } } ],
  "wallpapers": [ { "id": "wallhaven-ml9g38", "path": "…", "thumb": "…",
                    "looks": ["nocturne"], "attribution": "…" } ],
  "broken":     [ { "look": "aurora", "error": "…is not on this machine" } ],
  "overrides":  { /* the [overrides] sections of local.toml, for the Tweaks pane */ }
}
```

A look that does not resolve is listed in `broken` rather than aborting the build: one unusable
look must not cost the switcher the other three. The catalogue is derived data, so every apply
rebuilds it when anything it derives from — `looks/`, `schemes/`, `assets/wallpapers.json`,
`local.toml`, or the installed wallpapers — is newer, and the switcher offers a manual rebuild.
A shell that finds no catalogue at all builds one, once.

## 5. Assets

### 5.1 Wallpapers

`assets/wallpapers.json` is the manifest:

```jsonc
{
  "wallhaven-ml9g38": {
    "source_url": "https://w.wallhaven.cc/full/ml/wallhaven-ml9g38.png",
    "sha256": "<64 hex chars>",
    "bytes": 17729585,
    "looks": ["nocturne"],
    "attribution": "wallhaven.cc/w/ml9g38"
  }
}
```

Bootstrap downloads to `~/.local/share/othala/wallpapers/`, verifies every `sha256`, and skips
files already present and matching. A checksum mismatch is a hard failure, not a warning: it
means the file at the other end is not the file the manifest describes, and deciding which of
the two is right is a person's job.

The manifest covers the whole collection — all 23 files, every one a wallhaven id, which is why
it is keyed that way. `looks` is the reverse index: the looks that name this wallpaper, empty
for one that is only ever picked from the switcher's Wallpapers tab. The checksums were computed
from the local files rather than taken from the remote, which is also how a new entry is added:
drop the file in, hash it, record the URL it came from.

A wallpaper the manifest describes but the machine does not have is a warning, not a failure.
The look still resolves and its colours still apply; only the image is missing. What the
switcher offers, though, is narrower: it lists the wallpapers actually on this machine, because
it must never show something it cannot apply instantly (§4.5).

### 5.2 Fonts

`assets/fonts.json` lists the union of every look's font stack, keyed by the family name as a
look writes it, so no look can render with fallback glyphs:

```jsonc
{
  "Rubik": { "source": "aur", "package": "ttf-rubik-vf", "used_for": "ui" }
}
```

Fonts are installed as packages, not fetched: `othala bootstrap` installs them long before it
applies a look. So the manifest records where a family comes from, and the check that matters is
whether fontconfig can see it — not whether a package is recorded as installed. Every font in
use is packaged for Arch today; the release-archive flow the previous repository used for Nerd
Fonts (download, unzip into `~/.local/share/fonts`, `fc-cache`) is the documented fallback for a
family that is not, and is deliberately not implemented until one is.

A font a look names and the manifest does not list is a check failure (§12.2), because the
symptom on a fresh machine is a look quietly rendering in the wrong face. `used_for` is checked
against the slot a look actually puts the family in, since swapping `ui` and `mono` is a typo
that yields a valid config and an unreadable terminal.

### 5.3 Command

| Command | Contract |
|---|---|
| `othala assets fetch [id…]` | Download what is missing, verify every checksum, report the fonts. Defaults to the whole manifest. Re-runnable; called by `othala bootstrap`. |
| `othala assets verify [id…]` | Change nothing. Report what is missing, corrupt or unrenderable. Non-zero exit on problems. |
| `othala assets prune [--yes]` | Delete local wallpapers no manifest entry describes, and thumbnails whose wallpaper is gone. |

A download lands in a `.part` file and is moved into place only once its checksum matches, so an
interrupted fetch leaves nothing that looks installed. A local file that is present but does not
match is never silently replaced — `fetch` stops and says so.

`prune` deletes data that may exist nowhere else, so it lists every file first and asks. With no
terminal to ask it refuses rather than assuming; `--yes` is how a script means it.

This is the one command allowed to reach the network. Everything else — resolving a look,
applying one, opening the switcher — works offline, by construction (§1, §4.5).

## 6. Shell backends

A backend is a whole shell implementation. This axis is the escape hatch from lock-in, and it
changes rarely. It is not the switcher.

`shells/<name>/` contains `profile.json` and `stow/`, its own stow directory, and may contain
`emit/` (§3.5). The implementation is inside the stow directory rather than beside it, so the
files that run are the files in the checkout — for `astral`,
`stow/astral/.config/quickshell/astral/`, which is what `qs -c astral` resolves to.

`profile.json`:

| Key | Meaning |
|---|---|
| `name`, `description` | What `othala shell list` prints |
| `components` | Which of bar, launcher, notifications, osd, lock, session, switcher it provides |
| `packages` | `packages/<name>.json` manifests it needs |
| `stow` | Its stow packages. Defaults to every directory in its `stow/` |
| `start`, `stop`, `reload` | Lists of steps, each an argv run without a shell: `["qs", "-c", "astral"]`, or `{"run": [...], "may_fail": true}` for one whose failure is expected and not worth a warning. Best-effort: none of them may fail a switch |
| `programs` | Entries for the `othala` table in `hyprland.lua`, replacing the defaults. Omitted by a backend that runs what Hyprland already defaults to |
| `layer_rules` | `hl.layer_rule` entries matching the backend's own layershell namespaces |
| `replaces` | Applications that must not run alongside it (§2.2) |

`othala shell use <name>` runs `stow -D` over the old backend's packages, stows the new one's
through the same conflict pre-pass as `othala link` (§2.3), regenerates
`generated/hypr-shell.lua`, reloads Hyprland and starts it. Because stow records exactly which
links it created, the swap leaves no orphans.

`generated/hypr-shell.lua` is the only place Hyprland learns which shell is running, which
keeps `hyprland.lua` and `conf.d/` backend-agnostic. It is written from `profile.json` and
holds three things: the `othala` table overrides, the layer rules, and one
`hl.on("hyprland.start", …)` that runs `start`. That handler does not displace the one in
`conf.d/60-autostart.lua` — Hyprland keeps a vector of callbacks per event and runs all of
them. It is written by `othala shell use`, not by an emitter, because it changes when the
backend changes and emitters run on every look switch.

### 6.1 astral (primary)

Quickshell and QML, run as `qs -c astral`. Three directories under `shell.qml`:

- `services/` — singletons, and the only things that talk to the outside world: `Look` (the
  resolved state), `Hypr`, `Audio` (PipeWire), `Battery` (UPower), `Brightness`
  (`brightnessctl`), `Players` (MPRIS), `Apps` (desktop entries), `Notifs`, `Session`, `Ui`
  (what is currently open) and `Looks` (the catalogue of §4.6, and the only place the shell
  runs the CLI). No module reaches past them.
- `components/` — `StyledText`, `Glyph`, `Surface`, `BarPill`, `Chip`, `Icons`.
- `modules/` — `bar/` (one `PanelWindow` per monitor, contents from `layout.bar_modules`),
  `launcher/`, `notifications/` (toasts and the centre), `osd/`, `switcher/` (§4), `lock/` and
  `session/`.

The dashboard is the one component in §6 that astral does not have yet.

Colours, shape, layout and fonts arrive from `~/.local/state/othala/look.json` at runtime
through a `FileView` with `watchChanges`, so a look switch needs no QML reload. `services/Look`
is the only file that reads it, and nothing else in the shell names a colour, a radius or a
font. Every window maps transparent and draws its own background, because a surface that maps
opaque can never become translucent afterwards and the look has not been read when the first
window appears.

Hyprland reaches the shell over Quickshell's IPC: `qs ipc call -c astral <target> <function>`,
with targets `launcher`, `notifications`, `switcher`, `session`, `lock`, `audio` and
`brightness`.
`qs ipc show -c astral` lists them. The media keys route through `audio` and `brightness`
rather than straight to `wpctl` so that the OSD sees the change; locking is exposed and
unlocking deliberately is not, since the only way out of the lock screen is the PAM stack.

Layer surfaces are namespaced `astral-bar`, `astral-launcher`, `astral-centre`,
`astral-notifications`, `astral-osd`, `astral-switcher` and `astral-session`, which is what the
`layer_rules` in `profile.json` match on. Layer blur is still gated by
`decoration:blur:enabled`, so the look's `shape.blur` governs it.

Constraint restated because it is the reason this project exists: no `caelestia-cli`, no
caelestia IPC, no vendored QML.

### 6.2 minimal

waybar, fuzzel, mako and hyprlock: four separate programs, no shell of its own. Its purpose is
to prove the abstraction is real, and it was built after `astral` worked, so that it had to fit
an existing design rather than shape it.

It provides bar, launcher, notifications and lock. There is no OSD, no session menu and no
switcher: `othala look use` from a terminal is what switches a look under this backend, which
is the same path §4.3 already requires the CLI to support headlessly.

Three of its four programs are the ones every machine has anyway — `fuzzel`, `mako` and
`hyprlock` are what `othala.menu` and `othala.lock` run with no backend installed, and their
emitters in `emit/` already render for every look. So `minimal` declares no `programs` at all:
its keybinds are the defaults in `hyprland.lua`, and the file `othala shell use` writes for it
contains only waybar's layer rule and its start hook.

waybar is the part that is genuinely new, and it is what makes the backend a real test rather
than a formality:

- `~/.config/waybar/style.css` is generated whole. It is GTK 3 CSS, which has `@define-color`
  but no `var()`, so a radius or a font size cannot be reached through a variable the way
  librewolf's can (§2.2).
- `~/.config/waybar/config.jsonc` is generated too, but holds only what the look decides —
  edge, height, spacing, margins — and pulls in the hand-written
  `shells/minimal/stow/waybar/.config/waybar/modules.jsonc`, which says what the bar shows and
  names no colour. waybar's `include` takes an absolute path, and the generated file is free to
  spell one.
- Both are written by `shells/minimal/emit/waybar.sh`, which reloads waybar with `SIGUSR2`.

The test this backend exists to pass: adding it required no edit to `stow/hypr/`, `looks/`,
`schemes/` or `emit/`. The one change outside `shells/` was to `lib/look.sh`, which learned that
a backend may ship emitters — a generalisation of the mechanism, not a mention of `minimal`.

## 7. The othala CLI

`bin/othala`, with `bin/oth` as a symlink alias. Bash and `jq`, no build step.

| Command | Contract |
|---|---|
| `othala bootstrap` | packages, assets, link, plugins, render looks, shell backend, system files, services, `chsh`. Composition only; no logic of its own. |
| `othala link [pkg…] [--dry-run]` | Conflict pre-pass, then `stow --no-folding --restow`. Defaults to every package. `--dry-run` maps to stow's `-n -v`. |
| `othala unlink <pkg…>` | `stow -D`. Leaves generated files and state alone. Names are required; `--all` removes every package. |
| `othala look list` | Looks available locally, marking the active one. |
| `othala look use <name>` | Resolve, write state, run emitters, fire reload hooks. This is what the switcher calls. |
| `othala look show [--json]` | Print the resolved state. |
| `othala look wallpaper <path>` | Set wallpaper without changing look; re-derives colours when the look matches them to its wallpaper. Survives `reapply`. |
| `othala look reapply` | Re-run emitters against the current state. Use after editing a scheme. |
| `othala look set <key> <value>…` | Write `[overrides…]` into `local.toml`, then apply. Keys are dotted: `scheme`, `match_wallpaper`, `shape.radius`, `layout.bar`, `colors.primary`. A value is read as JSON where it parses and as a string otherwise. Takes any number of pairs. |
| `othala look unset <key>…` | Drop overrides, then apply. `--all` drops every one. |
| `othala look index` | Rebuild the switcher's catalogue (§4.6). |
| `othala assets fetch\|verify\|prune` | Install, check and tidy the wallpaper collection; report the looks' fonts. §5.3. |
| `othala shell list\|use <name>\|show\|restart\|stop` | §6. |
| `othala system` | Copy `system/` into `/` with sudo, backing up anything that differs, and enable the four system units those files configure: `greetd.service`, `grub-btrfsd.service`, `snapper-timeline.timer`, `snapper-cleanup.timer`. Copied, never linked. §2.4. |
| `othala sync [pkg\|plugins\|all]` | Reconcile declared against installed. |
| `othala snapshot <command…>` | Take a snapper `pre` snapshot, run the command, take the `post` snapshot, exit with the command's status. Everything after `snapshot` is the command, passed through untouched, so othala's own options must come first. Aliased to `snp`. §2.5. |
| `othala update` | `pull` → system upgrade → `sync pkg` → `link` → `look reapply` → `system` → `doctor`. The maintenance loop of `docs/90-maintenance.md` as one command. §2.5. |
| `othala doctor` | Verify links, dependencies, services, fragments. Non-zero exit on problems. |
| `othala root` | Print the checkout's path. |
| `othala cd` | `cd` into the checkout. A zsh function in `40-alias.zsh`, since a program cannot change its parent shell's directory; the binary itself only says so. |
| `othala diff` | Report drift, change nothing. |

Every mutating command accepts `--dry-run`. Every script starts with `set -eu`, checks its hard
dependencies, and logs outcomes to stderr with `info:` / `warn:` / `error:` prefixes.

## 8. Component scope

### Hyprland
Hyprland configures in **Lua** as of 0.56, which is what Arch ships. `hyprland.lua` is the
entry point; `conf.d/*.lua` covers environment, monitors, input, behaviour, binds and rules.
Nothing in either sets a colour, a gap, a radius or a font: that is the look's half.

`hyprland.lua` loads four things in this order, and the order is load-bearing:

1. the `othala` table, naming every command the binds run: `terminal`, `menu`, `lock`,
   `screenshot`, `session`, `notifications`, and the six media-key commands. `session` and
   `notifications` are empty by default, and the binds that use them are registered only when a
   backend fills them in — there is no standalone session menu to fall back to;
2. `generated/hypr-shell.lua`, the shell backend, which may replace those names. It comes
   before the binds because `hl.bind` captures a command when the bind is registered, so a
   later change would not reach a bind already made;
3. `require("./conf.d/*")`, then `~/.config/hypr/local.lua` for this machine's monitors and
   keyboard layout, which othala never writes;
4. `generated/hypr-look.lua`, the appearance, last so that it wins.

Both generated files are loaded with `pcall(require, …)`, which makes their absence a no-op
rather than a config error, and paths carry the `.lua` suffix while wildcards do not, matching
Hyprland's own require tests. Each `require` is its own Lua scope: an error in one file does
not take the session down with it.

Keybind migration reference:
`~/.local/share/chezmoi/home/dot_config/sway/config.d/40-bind.conf.tmpl`. Mod4, vim-direction
focus and move, workspaces 1 to 10, the scratchpad (a special workspace under Hyprland) and the
resize mode (a submap) all carry over. Sway's tabbed and stacking layouts become Hyprland
groups; `focus mode_toggle` has no equivalent and is dropped.

### zsh
`ZDOTDIR=~/.config/zsh`, set from `~/.zshenv`. **No oh-my-zsh and no plugin manager at all**:
`zsh-autosuggestions`, `zsh-syntax-highlighting` and `zsh-completions` are Arch packages,
sourced directly from `/usr/share`. Nothing to update, nothing to vendor.

Numbered `conf.d/*.zsh` mirroring the fish layout being replaced: `20-gpg`, `30-node`,
`40-alias`, `45-tools`, `50-prompt`, `60-plugins`. PATH and exported environment move up into
`~/.zshenv`, so non-interactive shells get them too; `conf.d` is interactive-only. Port from
`~/.local/share/chezmoi/home/dot_config/private_fish/`: the conditional PATH blocks, the
GPG-agent-as-SSH-agent setup (`GPG_TTY`, `SSH_AUTH_SOCK` from `gpgconf --list-dirs`), fzf,
zoxide and eza integration, the `y` yazi-cd wrapper, and XDG history paths. fish abbreviations
become plain aliases.

**Install from the repositories, never from a vendor script.** `curl | sh` installers
(rustup, bun, deno, nvm and friends) append their own lines to whatever rc file they find.
Those files are symlinks into this repository, so an append edits tracked content. Three things
keep that from happening, in order:

1. every tool in `packages/*.json` comes from `pacman`, so the installers are never run;
2. `ZDOTDIR` means a naive append to `~/.zshrc` produces a stray file zsh does not read;
3. `othala doctor` reports both a stray `~/.zshrc` and any uncommitted change under `stow/`.

When a vendor installer is genuinely unavoidable, pass its opt-out (`rustup-init
--no-modify-path`, `fnm install --skip-shell`) and put the line it wanted into
`~/.config/zsh/conf.d/99-local.zsh`, which is machine-local and outside the repository.

### starship
Replaces tide: two lines, sparse, dotted connection to a right-hand side carrying the language
versions and a 12-hour clock. Style strings name roles from §3.2, never colours. The stowed
config ends with a fallback `[palettes.othala]` mapping each role to a terminal colour, so the
prompt is themed by the terminal palette before any look is applied; from the `# othala:palette`
marker down is what the emitter replaces.

### Neovim
`init.lua`; `lua/core/{options,keymaps,autocmds}.lua`;
`lua/plugins/{lsp,completion,treesitter,ui,git,editor}.lua`; lazy.nvim with its lockfile
committed; `lua/look.lua` reading the generated colours. No distribution: the reason for
avoiding caelestia applies equally to LazyVim.

Keep the habits from the current `init.vim`: `;` opens the file finder, `<C-h/j/k/l>` moves
between windows, relative numbers on, `F11` toggles spell. Drop vim-plug, NERDTree, lightline
and the manual gruvbox pinning.

`lazy-lock.json` is stowed, so `:Lazy update` writes straight into the working tree. That is
the point, and it is also why `othala doctor` reports uncommitted changes under `stow/` as a
note rather than a problem: after updating plugins, commit the lockfile.

### Terminal
foot is primary, including the `--server` plus systemd socket arrangement already in use.
ghostty is a documented drop-in: only the generated fragment differs.

### tmux
Port `tmux.conf` close to as-is: `C-a` prefix, vi mode keys, XDG plugin path
(`~/.config/tmux/plugins`), tpm, `resurrect` and `continuum`. Colours via fragment.

### git
Port `config` verbatim. The alias set is long and deliberate. Keep GPG signing and the
`includeIf gitdir:~/cwd/tud/` identity split.

### librewolf
Two stowed files, both at fixed paths in `~/.librewolf`, because a profile directory is named
`<random>.<profile>` and nothing inside it can be stowed. `librewolf.overrides.cfg` carries the
preferences LibreWolf's own `librewolf.cfg` reads at startup — portal file dialogs, hardware
video decoding, a new tab that is not a feed, and the
`toolkit.legacyUserProfileCustomizations.stylesheets` toggle the next file needs. It replaces
the `user.js` this section used to call for, which has nowhere to live. `chrome.css` is the
browser chrome itself, written entirely in `var(--othala-*)`; `emit/librewolf.sh` generates the
`userChrome.css` that defines those properties and imports it, into every profile
`profiles.ini` names (§2.2).

Extensions and search engines are documented rather than provisioned, in
`docs/23-browser.md`: both live inside the profile, they carry logged-in state, and installing
them from a manifest would mean either tracking profile data or driving a browser headlessly at
bootstrap. A checklist is the honest form. Profile data is never tracked, and no credential or
account setting is ever written to a tracked file.

### CLI toolbelt
eza, fzf, ripgrep, fd, zoxide, yazi, bat, btop, jq, croc, task, pass.

### Dropped, and why
chezmoi (replaced by stow plus a CLI); fish, tide and fisher (replaced by zsh and starship);
Sway, swaylock, swayidle and the nwg-* tools (replaced by Hyprland, hyprlock, hypridle);
waybar as the default bar (moved to the deferred `minimal` backend); rofi (replaced by the
Quickshell launcher); the KDE and GNOME default-application scripts (no longer relevant);
Flatpak provisioning (unused on this target); and the bespoke Helium and Zen portable-upgrade
scripts with their systemd timers, since the AUR packages those browsers.

## 9. Packages and machine data

`packages/*.json`, one file per set: `base`, `desktop`, `dev`, and one per shell backend
(`shell-astral`, `shell-minimal`). Each splits `pacman` and `aur`. paru is the AUR helper,
installed by `install.sh` when absent; `OTHALA_AUR_HELPER` overrides which one is called.

`othala sync pkg` installs what is declared and missing, and never removes anything: it cannot
tell a package this repository used to declare from one installed by hand, so pruning would be
guesswork with root privileges. Given no set names it installs every set *except* the backends',
plus the installed backend's own — `othala shell use` owns that one, because installing every
backend's dependencies would defeat the point of having backends (§6).

Arch official repositories come first, and the AUR only when nothing official provides the
software: `ttf-rubik-vf` is currently the single AUR entry in the repository.

`~/.config/othala/local.toml` holds per-machine state and is gitignored:

```toml
hostname = "thurisaz"
profile  = "laptop"          # laptop | desktop
look     = "nocturne"        # the look to apply when none is active yet

[overrides]                  # merged over the active look (§3.4)
scheme = "daybreak-light"

[overrides.shape]            # switcher Tweaks land here
radius = 4
blur   = false

[overrides.colors]           # forces one role, whatever the scheme says
primary = "#ff0066"

[packages]
extra = []
```

`othala look set` and `othala look unset` own the `[overrides]` and `[overrides.<table>]`
sections and nothing else in the file: everything outside them is copied through untouched,
comments and ordering included. Those sections are regenerated from scratch, so a comment
written inside one does not survive the next write.

This replaces the per-machine facts previously derived in `.chezmoi.yaml.tmpl`. Monitor
layouts are the exception: they live in `~/.config/hypr/local.lua` as `hl.monitor()` calls
(§8), because transliterating Hyprland syntax through TOML buys nothing.

othala parses the subset above itself rather than taking a TOML library as a dependency:
`[section]` and `[a.b]` headers, and `key = value` where the value is a string, a number, a
boolean or a flat array. Anything else is a hard error naming the line. This is defensible only
because the file is ours and nothing else reads it; do not grow the format without revisiting
that.

Secrets stay in `pass` backed by GPG, outside this repository. othala configures the GPG agent
(including `SSH_AUTH_SOCK` via `gpgconf`) and references secrets by path; it stores none.

## 10. Bootstrap

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/brewcoua/othala/-/raw/master/install.sh | sh
```

`install.sh`:

1. refuses to run on a non-Arch system, and refuses to run as root;
2. `pacman -S --needed git base-devel jq stow`;
3. installs paru if absent;
4. clones to `~/.local/share/othala/repo`, overridable with `OTHALA_ROOT`, or pulls if already
   present;
5. `exec bin/othala bootstrap`.

`othala bootstrap` then installs packages, fetches every wallpaper and font, links every stow
package, restores the Neovim and tmux plugins, renders all looks, applies the default one,
starts `astral`, installs the root-owned files and enables the system units (§2.4), enables user
services, and sets the login shell to zsh.

The greeter step is what makes the machine reachable without this repository: after the next
reboot `greetd` presents `tuigreet` on tty1 and starts the session with
`uwsm start -- hyprland.desktop`. It comes after the shell backend, because the session it
launches expects the backend to be there.

The script must be safe to re-run and must work from a local checkout (`./install.sh`). When
piped to `sh`, `$0` is `sh` rather than a path;
`~/.local/share/chezmoi/install.sh` already solves this and is the reference.

## 11. Documentation set

| File | Covers |
|---|---|
| `docs/00-arch-install.md` | Installing Arch from the ISO through to first boot, ending at the single `curl … \| sh` line. |
| `docs/01-bootstrap.md` | What that script does, environment variables, re-running, recovery. |
| `docs/02-stow.md` | Package layout, the three file categories, conflicts and backups, adding and removing a package. |
| `docs/10-looks.md` | Look schema, role vocabulary, adding a look, scheme or emitter, wallpaper mode. |
| `docs/11-switcher.md` | Using the switcher, and how one click reaches every application. |
| `docs/12-shell-backends.md` | Backend anatomy, switching, writing a new one. |
| `docs/20-hyprland.md` | Keybind map, monitor configuration, window rules. |
| `docs/21-shell-env.md` | zsh layout, starship, foot, tmux, the toolbelt. |
| `docs/22-neovim.md` | Structure, plugin set, LSP servers, keymaps. |
| `docs/23-browser.md` | librewolf preferences and their rationale, extensions, theming. |
| `docs/90-maintenance.md` | `othala update`, `doctor`, snapshots and rollback, assets, plugins, the static checks. |
| `docs/91-troubleshooting.md` | Failure modes with symptoms and recovery. |
| `docs/99-migration.md` | chezmoi to othala, fish to zsh, Sway to Hyprland mapping tables. |

## 12. Conventions and checks

Shell: `set -eu`, shellcheck clean (`shellcheck -x`), `shfmt -i 4` formatted, functions over
inline blocks. zsh is exempt from both, because shellcheck has no zsh mode and shfmt formats
zsh as though it were bash, mangling constructs like `(( $+commands[x] ))`; `zsh -n` stands in
for them.
Naming: kebab-case files, `lower_snake` bash functions, `OTHALA_*` environment prefix.
Commits: conventional-commit prefixes, matching the existing `init:` style.

### 12.1 Running the checks

`.pre-commit-config.yaml` is the gate and `.ci/check.sh` runs it over every file. The checks
run before a commit rather than after a push, so the feedback is immediate and nothing broken
leaves the machine. `.gitlab-ci.yml` runs the same entry point on a runner, in a clean Arch
container — a second opinion, not the thing that decides whether the work is good. The gate is
here, and the pipeline exists so that a machine without the hooks installed cannot push
something the hooks would have caught.

```sh
uv tool install pre-commit   # git hooks need pre-commit on PATH, so install it
pre-commit install           # installs both the pre-commit and pre-push hooks
.ci/check.sh                 # everything, over every file, at any time
```

`.ci/check.sh` falls back to `uvx pre-commit` when pre-commit is not installed, so a fresh
checkout can be checked with nothing but `uv` present.

Hooks from other repositories are pinned by revision and are pure Python, so pre-commit builds
their environments without a toolchain: whitespace and JSON hygiene, broken and destroyed
symlinks, shebang and executable-bit agreement, `shellcheck -x`, `shfmt -i 4`.

### 12.2 The repository's own checks

| Script | What it protects |
|---|---|
| `.ci/check-zsh.sh` | zsh parses, since shellcheck and shfmt cannot read it |
| `.ci/check-lua.sh` | Lua parses. Hyprland and Neovim only report a syntax error when the session or the editor next starts, which is the worst possible moment |
| `.ci/check-qml.sh` | QML parses. A backend that will not parse is a session with no bar, no launcher and no way to lock. Syntax only: qmllint cannot resolve Quickshell's modules, so its semantic warnings are all false and are filtered out. Skips loudly when qmllint is absent |
| `.ci/check-colours.sh` | §1's rule: no colour literal in a tracked config. Comment-only lines are exempt, since a colour in a comment documents the contract rather than setting anything |
| `.ci/check-looks.sh` | Every scheme resolves through the engine's own resolver; every look names a scheme, a wallpaper and fonts that exist; the manifest and the looks agree about each other |
| `.ci/render-looks.sh` | Every emitter renders every look, into a throwaway `HOME` with the reload hooks pointed at throwaway directories so a running session is never touched |
| `.ci/check-categories.sh` | §2.2's table and `stow/` agree: no application in two categories, every stowed or hybrid one has a package, every package is named by the table, and no generated one has a package. A stowed file an emitter also writes is a look switch clobbering tracked content |
| `.ci/check-links.sh` | Every relative link in the documentation points at a file that exists. Nothing else notices a renamed file, and a dead link in a repository whose purpose is rebuilding a machine from its own instructions is worse than no link |

`.ci/render-looks.sh` is the smoke test this section used to describe. It checks that every
fragment is written and non-empty, that foot receives 8 regular and 8 bright colours, that
Neovim and LibreWolf receive all 34 roles, that each Qt palette is exactly 20 colours long —
the file is positional, so a short line recolours widgets at random rather than failing — that
both Lua fragments parse and that starship accepts the configuration. It creates a LibreWolf
profile in the throwaway `HOME`, since that emitter writes nothing without one. A look that
matches its colours to a wallpaper is skipped, loudly, when matugen or the wallpaper file is
absent. Emitters a shell backend ships (§6.2) are run directly against the same state, so a
look cannot become unrenderable under a backend nobody has installed on the machine running the
check; a generated `.jsonc` has its comment banner stripped and is parsed as JSON.

## 13. Roadmap

Each phase has an explicit completion condition.

| Phase | Done when | Status |
|---|---|---|
| 0. Scaffold and CLI | `othala link`, `unlink`, `doctor` work against one trivial stow package | done |
| 1. Shell environment | zsh, starship, tmux, git, Neovim and the toolbelt usable on a fresh machine | done |
| 2. Hyprland and look engine | `othala look use` changes colours across Hyprland, foot, tmux and Neovim | done |
| 3. astral | Bar, launcher, notifications and lock run as the daily shell | done |
| 4. Switcher | A look change from inside the shell repaints without a restart | done |
| 5. Look library | Three or four complete looks over the existing wallpaper collection | done |
| 6. Browser, GTK, Qt | Application chrome follows the active look | done |
| 7. minimal backend | `othala shell use minimal` works with no edit outside `shells/` | done |
| 8. Docs and CI | Every file in §11 exists; CI gates every rule in §12 | done |
| 9. Bootstrap | `install.sh` takes a fresh Arch install to a working desktop unattended | done |

`othala diff` (§7) is the one command in the contract that is still unwritten. Every other
command, and every file listed in §11 and §12.2, exists. Phase 9 was not in the original plan:
it is the work §10 always specified, split out once phase 8 made clear that the documentation
was describing a script that did not exist.

Phase 9 also closed a gap the plan never noticed. Nothing anywhere installed a display manager,
so a machine provisioned exactly as specified booted to a TTY and had no way to start a
Hyprland session at all. `system/`, `othala system` and §2.4 are the answer, and the shape of
the answer — one root-owned file, copied rather than linked — is why it needed a section of its
own rather than a line in §10.
