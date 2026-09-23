# othala specification

`othala` (ᛟ: ancestral estate, inheritance, the homestead) is the single source of truth for
dotfiles, configuration, scripts and documentation across every machine its owner runs. Machines
are named for runes (`thurisaz` is the laptop); othala is the estate they are provisioned from.

**Status: roadmap phase 1.** The CLI, the stow layer and `othala doctor` work, and the shell
environment (zsh, starship, tmux, git, Neovim, the toolbelt) is written and linkable. The look
engine, the shell backends and the bootstrap are not implemented: for those, this document is
still a contract, not a description of behaviour. §13 tracks what is done.
Read this document before adding a file to this repository.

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
├── lib/                     # common.sh link.sh doctor.sh look.sh shell.sh pkg.sh state.sh assets.sh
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
│   └── astral/{profile.json,stow/…,qml/{shell.qml,modules/,services/,components/}}
├── packages/*.json
├── docs/
└── .ci/
```

`lib/common.sh` is a port of the helper block at
`~/.local/share/chezmoi/home/.chezmoitemplates/common.tmpl`: `log_info`, `log_warn`,
`log_error`, `die`, `require_cmd`, `ensure_cmd`. Reuse it rather than writing new logging.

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
| **Stowed** | Hand-written, symlinked, never rewritten by othala | `othala`, `git`, `yazi`, `zsh` |
| **Hybrid** | Hand-written and stowed, includes a generated fragment by absolute path | `hypr`, `foot`, `tmux`, `starship`, `nvim`, `btop`, `bat`, `librewolf` |
| **Generated** | Config format has no include mechanism; the emitter writes the whole file into `~/.config/<app>/` and stow owns no package for it | `mako`, `gtk-3.0`, `gtk-4.0`, `qt5ct`, `qt6ct`, `Kvantum`, `fuzzel`, `hyprlock` |

Shell backends are outside this classification. Their configuration lives in
`shells/<name>/stow/` and their appearance comes from the resolved state directly (§4.3), so
neither `stow/` nor the table above owns them.

Hybrid includes always point at `~/.local/state/othala/generated/`, never at a path beside the
config. That is a second line of defence: even if `--no-folding` were dropped, a generated file
could not land in the repository.

Before adding an emitter for a new application, confirm which category it belongs to by
checking whether its config format supports an include directive. `foot` has `include=`,
Hyprland has `source =`, tmux has `source-file`, starship has no include at all: its config
ends with an `# othala:palette` marker, and the emitter copies everything above that marker
into the state directory followed by the active look's palette. `mako` has none and no marker
trick either, which is why it is fully generated.

### 2.3 Conflicts and backups

`othala link` runs a conflict pre-pass before invoking stow. Any target path that already
exists and is not a symlink into this repository is moved to
`~/.local/state/othala/backup/<timestamp>/`, preserving its relative path. Stow then runs
against a clean target and never reports a conflict in normal operation. If stow does report
one, that is a bug in the pre-pass, not something to resolve with `--adopt`.

Recovery: the backup directory is never pruned automatically. To restore, copy the file back
and re-run `othala link`, which will back it up again on the next run.

## 3. The look model

A **look** is a complete visual identity: colours, wallpaper, geometry, and fonts together.
Switching one is meant to read as a different rice, not a recolour.

### 3.1 Look schema

```jsonc
// looks/nocturne/look.json
{
  "name": "Nocturne",
  "scheme": "nocturne-dark",        // schemes/nocturne-dark.json, or "auto" to derive from wallpaper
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
    "bar_modules": ["workspaces", "window", "mpris", "tray", "audio", "battery", "clock"]
  },
  "fonts": {
    "ui": "Rubik",
    "mono": "MesloLGS Nerd Font Mono",
    "size": 13
  }
}
```

`shape` and `fonts` are not decoration for the shell alone. They reach Hyprland (rounding,
gaps, blur, border width), GTK and Qt (font, corner radius), and the terminal (font family and
size). An emitter that ignores them produces a look that only half applies.

### 3.2 Colour schemes and the role vocabulary

`schemes/<name>.json` carries a raw `palette` and a `roles` map, where a role references a
palette key rather than repeating a hex value. This indirection is inherited from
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

`"scheme": "<name>"` reads a curated file. `"scheme": "auto"` runs
[matugen](https://github.com/InioX/matugen) against the look's wallpaper and normalises the
result into the same role map. Emitters never learn which was used, and no emitter branches on
it. The switcher exposes this as a per-look "match colours to wallpaper" toggle.

### 3.4 Resolution

```
looks/<name>/look.json
  → schemes/<name>.json  or  matugen(wallpaper)
    → ~/.config/othala/local.toml overrides
      → per-app overrides
        → ~/.local/state/othala/look.json      (canonical resolved state)
```

`look.json` in the state directory is the only thing downstream consumers read. It contains
resolved colours (hex, no references), shape, layout, fonts, and the absolute wallpaper path.

### 3.5 Emitters

`emit/<app>.sh` reads the resolved state and writes one file. Each emitter declares its output
path and its reload hook. Required emitters:

| Emitter | Output | Reload |
|---|---|---|
| `hypr` | `generated/hypr.conf` | `hyprctl reload` |
| `quickshell` | `generated/shell.json` | none: QML binds to state directly |
| `foot` | `generated/foot.ini` | none: applies to new windows; running windows keep their colours |
| `tmux` | `generated/tmux.conf` | `tmux source-file` on every server |
| `starship` | `generated/starship.toml` (whole config; `STARSHIP_CONFIG` points at it) | none: applies to the next prompt |
| `nvim` | `generated/look.lua` | `nvim --server … --remote-send` to each listening instance |
| `gtk3` `gtk4` | `~/.config/gtk-{3,4}.0/settings.ini` | `gsettings set` poke |
| `qt` | `~/.config/qt{5,6}ct/` | restart required, document it |
| `mako` | `~/.config/mako/config` | `makoctl reload` |
| `fuzzel` | `~/.config/fuzzel/fuzzel.ini` | none: read at launch |
| `hyprlock` | `~/.config/hypr/hyprlock.conf` | none: read at launch |
| `btop` | `generated/btop.theme` | restart required |
| `bat` | `generated/bat.tmTheme` | none: read at launch |
| `librewolf` | `generated/librewolf-vars.css` | restart required |

Applications that cannot live-reload are listed as such deliberately. Do not claim a look
switch is instant for them; document the restart.

### 3.6 Checklists

**Add a scheme.** Create `schemes/<name>.json` with the full palette and every role. Run
`othala look reapply`. Run the CI role check locally.

**Add a look.** Create `looks/<name>/look.json`. Reference an existing scheme or `"auto"`.
Reference a wallpaper id that exists in `assets/wallpapers.json`. Run `othala look use <name>`.

**Add an application.** Decide its category (§2.2). If hybrid, add the include line to the
stowed config and a package under `stow/`. Write `emit/<app>.sh` with an output path and a
reload hook. Add it to the emitter table above and to `docs/10-looks.md`.

## 4. The switcher

The switcher is a Quickshell module inside the shell, not a CLI chore. It is the primary way a
look changes, and the seamlessness of that switch is the point of the project.

### 4.1 Surfaces

A single overlay with four tabs:

- **Looks**: a card grid. Each card shows a thumbnail composited from the look's wallpaper plus
  its scheme swatches, and the look's name.
- **Wallpapers**: a grid over the whole collection, independent of looks.
- **Scheme**: a swatch list, with the "match colours to wallpaper" toggle.
- **Tweaks**: light/dark, radius, blur, bar position. These write back to
  `~/.config/othala/local.toml` as overrides, so they survive a look switch until cleared.

Bound to a Hyprland keybind and reachable from the bar.

### 4.2 Interaction

Hover previews live where it is cheap: shell chrome recolours under the cursor. Click commits.
`Esc` reverts to the committed state.

### 4.3 Apply path

One click starts two tracks in parallel.

```
click
 ├─ write ~/.local/state/othala/look.json
 │    → every QML component bound through a FileView
 │    → shell repaints, no restart, no flicker
 │
 └─ spawn `othala look use <name>`
      → emitters write fragments
      → reload hooks fire: hyprctl reload, makoctl reload,
        tmux source-file, nvim remote, gsettings poke
```

The shell **never writes application fragments itself**. That logic lives once, in the CLI, for
two reasons: looks must work headlessly over SSH with no Wayland session, and they must survive
swapping the shell backend for one that is not QML.

### 4.4 Thumbnails

Generated once at bootstrap with ImageMagick into `~/.cache/othala/thumbs/`, keyed by wallpaper
id. The collection is roughly 113 MB across 23 files, so the gallery must not decode originals
at open time. Regenerating is part of `othala assets fetch`.

### 4.5 Locality

The switcher lists only what bootstrap already installed. No network call, no install step, no
spinner.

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
files already present and matching. A checksum mismatch is a hard failure, not a warning.

The existing collection in `~/Pictures/Wallpapers` is 23 files, all wallhaven, which is why the
manifest is keyed by wallhaven id. To seed the manifest from those files, compute each
`sha256sum` locally rather than trusting the remote.

### 5.2 Fonts

`assets/fonts.json` lists the union of every look's font stack, so no look can render with
fallback glyphs. Prefer Arch packages; fall back to the release-archive flow the previous
repository used for Nerd Fonts (download, unzip into `~/.local/share/fonts`, `fc-cache`).

### 5.3 Command

`othala assets fetch [--verify] [--prune]`. Standalone, re-runnable, and called by
`othala bootstrap`. `--prune` removes local files with no manifest entry; it warns and requires
confirmation, since it deletes data.

## 6. Shell backends

A backend is a whole shell implementation. This axis is the escape hatch from lock-in, and it
changes rarely. It is not the switcher.

`shells/<name>/` contains:

- `profile.json`: `components` (bar, launcher, notifications, osd, lock, session, switcher),
  `packages`, `exec_once` lines for Hyprland, and `start` / `stop` / `reload` commands;
- `stow/`: its own stow directory of config packages;
- implementation (for `astral`, `qml/`).

`othala shell use <name>` runs `stow -D` over the old backend's packages, stows the new one's,
starts it, and regenerates `~/.config/hypr/shell.conf`. That file is the only place Hyprland
learns which shell is running, which keeps `hyprland.conf` backend-agnostic. Because stow
records exactly which links it created, the swap leaves no orphans.

### 6.1 astral (primary)

Quickshell and QML. Modules: bar, launcher, notification centre, OSD, dashboard, **switcher**,
lockscreen, session menu. A `services/` layer isolates audio, network, battery, brightness,
mpris and notifications from the UI.

Colours, shape, layout and fonts arrive from `~/.local/state/othala/look.json` at runtime
through a `FileView`, so a look switch needs no QML reload.

Constraint restated because it is the reason this project exists: no `caelestia-cli`, no
caelestia IPC, no vendored QML.

### 6.2 minimal (deferred)

waybar, fuzzel, mako, hyprlock. Its purpose is to prove the abstraction is real. It must
consume the same emitters, and adding it must require no edit to `stow/hypr/`, `looks/`,
`schemes/`, or `emit/`. Build it after `astral` works.

## 7. The othala CLI

`bin/othala`, with `bin/oth` as a symlink alias. Bash and `jq`, no build step.

| Command | Contract |
|---|---|
| `othala bootstrap` | packages, assets, link, render looks, shell backend, services, `chsh`. Composition only; no logic of its own. |
| `othala link [pkg…] [--dry-run]` | Conflict pre-pass, then `stow --no-folding --restow`. Defaults to every package. `--dry-run` maps to stow's `-n -v`. |
| `othala unlink <pkg…>` | `stow -D`. Leaves generated files and state alone. Names are required; `--all` removes every package. |
| `othala look list` | Looks available locally, marking the active one. |
| `othala look use <name>` | Resolve, write state, run emitters, fire reload hooks. This is what the switcher calls. |
| `othala look show [--json]` | Print the resolved state. |
| `othala look wallpaper <path>` | Set wallpaper without changing look; re-derives colours if the look is `"auto"`. |
| `othala look reapply` | Re-run emitters against the current state. Use after editing a scheme. |
| `othala assets fetch\|verify\|prune` | §5.3. |
| `othala shell list\|use <name>\|restart` | §6. |
| `othala sync [pkg\|plugins\|all]` | Reconcile declared against installed. |
| `othala doctor` | Verify links, dependencies, services, fragments. Non-zero exit on problems. |
| `othala diff` | Report drift, change nothing. |

Every mutating command accepts `--dry-run`. Every script starts with `set -eu`, checks its hard
dependencies, and logs outcomes to stderr with `info:` / `warn:` / `error:` prefixes.

## 8. Component scope

### Hyprland
`hyprland.conf` plus `conf.d/` covering input, monitors, binds, rules, animations and
decoration. `shell.conf` (backend) and `look.conf` (appearance) are generated and sourced.

Keybind migration reference:
`~/.local/share/chezmoi/home/dot_config/sway/config.d/40-bind.conf.tmpl`. Carry over Mod4 as
the modifier, vim-direction focus and move, workspaces 1 to 10, the scratchpad bindings, and
the resize mode.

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
`user.js` for privacy preferences, `chrome/userChrome.css` importing the generated colour
variables, search engines, and `EXTENSIONS.md` listing the 16 extensions currently installed
(uBlock Origin, SponsorBlock, DeArrow, Proton Pass, Multi-Account Containers, Facebook
Container, Consent-O-Matic, and others). Profile data is never tracked.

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

`packages/*.json`, one file per set: `base`, `desktop`, `shell-astral`, `dev`, `fonts`,
`optional`. Each splits `pacman` and `aur`. paru is the AUR helper, installed by `install.sh`
when absent.

`~/.config/othala/local.toml` holds per-machine state and is gitignored:

```toml
hostname = "thurisaz"
profile  = "laptop"          # laptop | desktop
look     = "nocturne"

[monitors]
# hyprland monitor= lines for this machine

[overrides]
# switcher Tweaks land here: radius, blur, bar position, light/dark

[packages]
extra = []
```

This replaces the per-machine facts previously derived in `.chezmoi.yaml.tmpl`.

Secrets stay in `pass` backed by GPG, outside this repository. othala configures the GPG agent
(including `SSH_AUTH_SOCK` via `gpgconf`) and references secrets by path; it stores none.

## 10. Bootstrap

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://codeberg.org/brewcoua/othala/raw/branch/master/install.sh | sh
```

`install.sh`:

1. refuses to run on a non-Arch system, and refuses to run as root;
2. `pacman -S --needed git base-devel jq stow`;
3. installs paru if absent;
4. clones to `~/cwd/othala`, overridable with `OTHALA_ROOT`, or pulls if already present;
5. `exec bin/othala bootstrap`.

`othala bootstrap` then installs packages, fetches every wallpaper and font, links every stow
package, renders all looks, applies the default one, starts `astral`, enables user services,
and sets the login shell to zsh.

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
| `docs/21-shell-env.md` | zsh layout, starship, the toolbelt. |
| `docs/22-neovim.md` | Structure, plugin set, LSP servers, keymaps. |
| `docs/23-browser.md` | librewolf preferences and their rationale, extensions, theming. |
| `docs/90-maintenance.md` | `sync`, `doctor`, `diff`, updating a machine. |
| `docs/91-troubleshooting.md` | Failure modes with symptoms and recovery. |
| `docs/99-migration.md` | chezmoi to othala, fish to zsh, Sway to Hyprland mapping tables. |

## 12. Conventions and CI

Shell: `set -eu`, shellcheck clean (`shellcheck -x`), `shfmt -i 4` formatted, functions over
inline blocks.
Naming: kebab-case files, `lower_snake` bash functions, `OTHALA_*` environment prefix.
Commits: conventional-commit prefixes, matching the existing `init:` style.

CI runs shellcheck, shfmt, a markdown link check, and a container smoke test that renders
**every emitter against every look**. The smoke test fails on:

- a scheme missing a role in the §3.2 vocabulary;
- a look referencing a font absent from `assets/fonts.json`;
- a look referencing a wallpaper id absent from `assets/wallpapers.json`;
- an application appearing in more than one category in §2.2, or in none.

## 13. Roadmap

Each phase has an explicit completion condition.

| Phase | Done when | Status |
|---|---|---|
| 0. Scaffold and CLI | `othala link`, `unlink`, `doctor` work against one trivial stow package | done |
| 1. Shell environment | zsh, starship, tmux, git, Neovim and the toolbelt usable on a fresh machine | done |
| 2. Hyprland and look engine | `othala look use` changes colours across Hyprland, foot, tmux and Neovim | |
| 3. astral | Bar, launcher, notifications and lock run as the daily shell | |
| 4. Switcher | A look change from inside the shell repaints without a restart | |
| 5. Look library | Three or four complete looks over the existing wallpaper collection | |
| 6. Browser, GTK, Qt | Application chrome follows the active look | |
| 7. minimal backend | `othala shell use minimal` works with no edit outside `shells/` | |
| 8. Docs and CI | Every file in §11 exists; CI gates every rule in §12 | |
