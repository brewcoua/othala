# othala

ᛟ Ancestral estate, inheritance, the homestead.

The data checkout: the modules (dotfiles, package lists and emitters), presets, schemes and documentation that
`othala` applies to a machine. Everything declarative lives here; nothing executable does.

```
modules/    one directory per module: its packages, dotfiles and emitters
system/     root-owned files
schemes/    colour schemes
presets/    shipped presets
assets/     wallpaper manifest (images are fetched, never committed)
docs/       guides; SPECS.md is the contract
```

Three repositories make up othala, one owner each:

| Repository | Holds | Found by othala at |
|---|---|---|
| [`othala/cli`](https://gitlab.com/futharkd/othala/cli) | the Rust binary, `install.sh`, the CLI-shell contract | `~/.local/bin/othala` |
| `othala/config` (this one) | the data | `OTHALA_ROOT`, default `~/.local/share/othala/config` |
| [`othala/shell`](https://gitlab.com/futharkd/othala/shell) | the Quickshell desktop (`astral`) | `OTHALA_SHELL_ROOT`, default `~/.local/share/othala/shell` |

`othala.toml` at the root says which binary this checkout works with (`cli`) and which data
layout it has (`schema`); every command checks it. The checks under `.ci/` need an `othala`
binary: set `OTHALA_BIN` or put one on `PATH`.

Machines are named for runes (`thurisaz` is the laptop). othala is the estate they are
provisioned from.

## What it will do

- Take a bare Arch Linux install to a complete working environment with one command.
- Switch the whole desktop theme, colours, wallpaper, geometry and fonts together, from a
  Quickshell Settings app, with no restart and no download.
- Keep every component replaceable: the shell backend, the theme, the terminal and the launcher
  are separate axes.
- Keep a machine recoverable: every pacman transaction is bracketed by a btrfs snapshot, and
  every snapshot is an entry in the boot menu.

Built on Arch with Hyprland, Quickshell, zsh, starship and Neovim. Inspired by
[caelestia](https://github.com/caelestia-dots/shell), dependent on none of it.

## What works today

Once `install.sh` has put `othala` on `PATH`:

```sh
othala bootstrap            # Arch: the system layer; run again, it resumes
othala setup                # choose the modules, install them, set up the desktop; on Arch and Fedora
othala sync pkg             # install what the enabled modules declare and is missing
othala hardware             # this machine's CPU and GPU: microcode, drivers, early KMS
othala link                 # symlink the enabled modules' home/ into $HOME
othala diff                 # what link and the theme would change, changing nothing
othala preset list            # presets on this machine, shipped and yours, marking the active one
othala preset use aurora
othala theme set shape.radius 4  # machine override, kept across theme switches
othala assets fetch         # download the wallpapers this machine is missing, checksummed
othala wallpaper add https://wallhaven.cc/w/d8vg3g  # grow the collection, tags included
othala shell use astral     # install the desktop shell and tell Hyprland about it
othala display save         # keep the monitor layout Hyprland is running now
othala display primary DP-2 # the monitor the bar and wallpaper colours call primary
othala snapshot make install  # wrap a command in a snapper pre/post pair
othala update               # itself, the checkout, upgrade, sync, hardware, link, reapply, system files, doctor
othala doctor               # check the binary, the checkout, dependencies, links and fragments
othala history              # what othala changed; othala txn rollback <id> undoes one
othala unlink tmux          # remove one package's links again
```

`othala link` backs up anything already sitting at a target path to
`~/.local/state/othala/backup/<timestamp>/` before it links. Every change is a transaction: a
command that fails halfway undoes what it did. Every command takes `--dry-run`.

Linkable today: `hypr` (Hyprland, configured in Lua), `foot`, `zsh` (with starship, no plugin
manager), `tmux`, `git`, `nvim` (own Lua config on lazy.nvim), `starship`, `bat`, `librewolf`,
`agents-common` (the rules and skills opencode, Claude Code and Pi share), `opencode`, `claude` (Claude Code), `pi` and `searxng`
(Pi's web access: a local metasearch engine for `web_search`, chromium for `web_render`).
`documents` has nothing to link: it installs the tools the shared `documents` skill uses for PDF, Word,
spreadsheet and slide files.
On Fedora only the modules under `tools` that have a Fedora package list or another recipe that
applies there run.
Each module's `module.json` lists what it needs — 121 Arch packages across all modules, one of them
from the AUR, and Fedora lists for the `tools` modules — and `othala sync pkg` installs the ones a machine is missing. `othala module list`
shows the modules and which are enabled; `othala module add` and `rm` change that. No vendor install script ever runs,
because those append to rc files that are symlinks into this repository.

No tracked config holds a colour. `othala preset use <name>` resolves the look into
`~/.local/state/othala/theme.json` and renders it into `~/.local/state/othala/generated/`, where
every config picks it up: Hyprland and tmux reload in place, a running Neovim repaints, foot
applies to the next window. Until a preset is applied, everything falls back to the terminal's own
colours.

Four presets ship — `nocturne` (navy, dark), `daybreak` (light), `aurora` (colours derived from
its wallpaper with matugen) and `ember` (charcoal and firelight) — chosen to cover both
variants, both colour sources, three bar edges and both densities, so nothing in the engine goes
untested. `assets/wallpapers.json` describes all 75 wallpapers by checksum;
`othala assets fetch` installs the ones a machine is missing and refuses anything whose hash
does not match. `othala wallpaper add <url>` grows the collection from a wallhaven page or any
image link, bringing wallhaven's tags, which `othala wallpaper list <word>` searches. These are the only commands here that touch the network.

**astral** is the desktop shell: Quickshell and QML, in the shell repository's `shells/astral/`. A frame around the
screen whose widest side is the bar, with everything else sliding out of it: a dashboard
(calendar, media, system load) under the clock, a control centre (Wi-Fi, Bluetooth, audio
devices, displays, power profile, do not disturb, night light), the launcher, notifications and
the session menu. The Settings app (`SUPER + o`) changes the look and the machine's settings.
Volume and brightness OSD and lock screen complete it, all of
them reading the same `theme.json` as everything else, live, so a preset switch repaints the shell
without restarting it. The Settings app resolves nothing itself: the CLI
writes a catalogue of every resolved preset to `~/.local/state/othala/themes.json`, which is what
makes selecting a preset a repaint rather than a subprocess, and applying one runs the same
`othala preset use` a terminal would. It is a shell *backend*: `othala shell use <name>` unlinks
the old one, links the new one and rewrites the single generated file that tells Hyprland which
shell is running — nothing in the `hyprland` module, `presets/` or the emitters changes. Hyprland drives it over
Quickshell's IPC (`qs ipc show -c astral` lists what it can call). No `caelestia-cli`, no
caelestia IPC, no vendored QML.

Static checks run before a commit rather than after a push: `uv tool install pre-commit &&
pre-commit install` wires them into git, and `.ci/check.sh` runs the lot by hand. They cover
shellcheck, shfmt, and zsh and Lua syntax, plus five rules this repository lives by: no
colour literal in a tracked config, schemes and presets that agree with the wallpaper manifest,
every emitter rendering every preset, every application in exactly one of the three file
categories, and no dead link in the documentation. `.gitlab-ci.yml` runs the same entry point in
a clean Arch container — a second opinion, not the gate.

## Quick start

On a freshly installed Arch system:

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/futharkd/othala/cli/-/raw/master/install.sh | sh
```

That installs `git`, downloads the latest release, checks it against the release's checksum, and
puts the binary at `~/.local/bin/othala`. Then `othala bootstrap` (the installer
offers to start it) builds paru, clones this repository and the shell repository to
`~/.local/share/othala/{config,shell}`, and installs this machine's hardware support and the
root-owned files under `system/`. Then `othala setup` asks which modules the machine uses and
installs them, with the wallpapers, links, plugins, the theme, the shell backend, user services,
and `chsh` last. All of them refuse to run as root and are safe to re-run. On Fedora, skip
`othala bootstrap` (it is Arch only) and run `othala setup`; only the `tools` modules run there.
Getting a machine to that point is documented in
[`docs/00-arch-install.md`](docs/00-arch-install.md); what bootstrap and setup do with it, step by step, are
in [`docs/01-bootstrap.md`](docs/01-bootstrap.md).

## Documentation

[`SPECS.md`](SPECS.md) is the data contract: layout, presets, packages, machine data. The CLI is
documented in `othala/cli` (`docs/cli.md`), the shell in `othala/shell` (`docs/astral.md`).
[`docs/`](docs/) is how to use it:

| | |
|---|---|
| [00-arch-install.md](docs/00-arch-install.md) | Arch from the ISO to first boot: GRUB, btrfs subvolumes, snapper |
| [01-bootstrap.md](docs/01-bootstrap.md) | What the installer, bootstrap and setup do, and how to do it by hand |
| [02-stow.md](docs/02-stow.md) | The link layer: a module's `home/`, its three file categories and its traps |
| [10-themes.md](docs/10-themes.md) | The preset schema, the role vocabulary, adding a preset or an emitter |
| [11-settings.md](docs/11-settings.md) | The in-shell Settings app, and where a click lands |
| [12-shell-backends.md](docs/12-shell-backends.md) | Shell profile anatomy, switching, writing a new one |
| [20-hyprland.md](docs/20-hyprland.md) · [21-shell-env.md](docs/21-shell-env.md) · [22-neovim.md](docs/22-neovim.md) · [23-browser.md](docs/23-browser.md) · [24-agents.md](docs/24-agents.md) · [25-pi.md](docs/25-pi.md) | Per-component guides |
| [90-maintenance.md](docs/90-maintenance.md) · [91-troubleshooting.md](docs/91-troubleshooting.md) | Keeping a machine current, and fixing it when it is not |
| [99-migration.md](docs/99-migration.md) | chezmoi, fish and Sway mapping tables |

## Predecessor

This replaces `codeberg.org/brewcoua/dotfiles` (chezmoi, Fedora, Sway, fish). The migration
tables live in [`docs/99-migration.md`](docs/99-migration.md).
