# othala

ᛟ Ancestral estate, inheritance, the homestead.

Dotfiles, configuration, scripts and documentation for every machine I run, plus a Hyprland
desktop whose entire theme changes at runtime from inside the shell.

**Status: the roadmap is done, and so is bootstrap.** The CLI, the linker, the shell
environment, the theme engine, the Quickshell desktop, the switcher, the theme library, the second
shell backend and the documentation are all in place: `SUPER + o` opens the launcher on four
complete themes and the whole wallpaper collection, selecting one repaints the shell under the
cursor, and applying it repaints Hyprland, foot, tmux, Neovim, btop, bat and the prompt with it.
GTK, Qt and LibreWolf follow the same click, so application windows match the desktop around
them. One `curl … | sh` and `othala bootstrap` take a fresh Arch install to all of it. The CLI
is a single Rust binary (`cli/`) that updates itself. [`SPECS.md`](SPECS.md) is the
contract; read it before adding a file.

Machines are named for runes (`thurisaz` is the laptop). othala is the estate they are
provisioned from.

## What it will do

- Take a bare Arch Linux install to a complete working environment with one command.
- Switch the whole desktop theme, colours, wallpaper, geometry and fonts together, from a
  Quickshell switcher, with no restart and no download.
- Keep every component replaceable: the shell backend, the theme, the terminal and the launcher
  are separate axes.
- Keep a machine recoverable: every pacman transaction is bracketed by a btrfs snapshot, and
  every snapshot is an entry in the boot menu.

Built on Arch with Hyprland, Quickshell, zsh, starship and Neovim. Inspired by
[caelestia](https://github.com/caelestia-dots/shell), dependent on none of it.

## What works today

Once `install.sh` has put `othala` on `PATH`:

```sh
othala bootstrap            # provision this machine; run again, it resumes
othala sync pkg             # install what packages/*.json declares and is missing
othala hardware             # this machine's CPU and GPU: microcode, drivers, early KMS
othala link                 # symlink every package in stow/ into $HOME
othala diff                 # what link and the theme would change, changing nothing
othala theme list            # themes on this machine, marking the active one
othala theme use aurora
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
manager), `tmux`, `git`, `nvim` (own Lua config on lazy.nvim), `starship`, `bat`, `librewolf`
and `agents` (opencode and Claude Code).
`packages/{base,desktop,dev}.json` list what they need — 104 packages, two of them from the AUR —
and `othala sync pkg` installs the ones a machine is missing. No vendor install script ever runs,
because those append to rc files that are symlinks into this repository.

No tracked config holds a colour. `othala theme use <name>` resolves a theme into
`~/.local/state/othala/theme.json` and renders it into `~/.local/state/othala/generated/`, where
every config picks it up: Hyprland and tmux reload in place, a running Neovim repaints, foot
applies to the next window. Until a theme is applied, everything falls back to the terminal's own
colours.

Four themes ship — `nocturne` (navy, dark), `daybreak` (light), `aurora` (colours derived from
its wallpaper with matugen) and `ember` (charcoal and firelight) — chosen to cover both
variants, both colour sources, three bar edges and both densities, so nothing in the engine goes
untested. `assets/wallpapers.json` describes all 23 wallpapers by checksum;
`othala assets fetch` installs the ones a machine is missing and refuses anything whose hash
does not match. `othala wallpaper add <url>` grows the collection from a wallhaven page or any
image link, bringing wallhaven's tags; with the colours othala works out, those are what
`>wallpaper` searches. These are the only commands here that touch the network.

**astral** is the desktop shell: Quickshell and QML, in `shells/astral/`. A frame around the
screen whose widest side is the bar, with everything else sliding out of it: a dashboard
(calendar, media, system load) under the clock, a control centre (Wi-Fi, Bluetooth, audio
devices, displays, power profile, do not disturb, night light), the launcher, notifications and
the session menu. The launcher's `>` commands are the theme switcher. Volume and brightness OSD
and lock screen complete it, all of
them reading the same `theme.json` as everything else, live, so a theme switch repaints the shell
without restarting it. The switcher resolves nothing itself: the CLI
writes a catalogue of every resolved theme to `~/.local/state/othala/themes.json`, which is what
makes selecting a theme a repaint rather than a subprocess, and applying one runs the same
`othala theme use` a terminal would. It is a shell *backend*: `othala shell use <name>` unlinks
the old one, links the new one and rewrites the single generated file that tells Hyprland which
shell is running — nothing in `stow/hypr/`, `themes/` or `emit/` changes. Hyprland drives it over
Quickshell's IPC (`qs ipc show -c astral` lists what it can call). No `caelestia-cli`, no
caelestia IPC, no vendored QML.

**minimal** is the second backend, and the proof that the first one is replaceable: waybar,
fuzzel, mako and hyprlock, four separate programs instead of a shell. `othala shell use
minimal` unlinks astral and hands the same themes to waybar, which is repainted by an emitter
the backend ships itself — adding it needed no change to `stow/hypr/`, `themes/`, `schemes/` or
`emit/`. It has no switcher, so a theme changes from the terminal, which is the same path the
CLI already had to support over ssh.

Static checks run before a commit rather than after a push: `uv tool install pre-commit &&
pre-commit install` wires them into git, and `.ci/check.sh` runs the lot by hand. They cover
cargo fmt, clippy and the CLI's tests, shellcheck, shfmt, and zsh, Lua and QML syntax, plus five rules this repository lives by: no
colour literal in a tracked config, schemes and themes that agree with the wallpaper manifest,
every emitter rendering every theme, every application in exactly one of the three file
categories, and no dead link in the documentation. `.gitlab-ci.yml` runs the same entry point in
a clean Arch container — a second opinion, not the gate.

## Quick start

On a freshly installed Arch system:

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/brewcoua/othala/-/raw/master/install.sh | sh
```

That installs `git`, downloads the latest release, checks it against the release's checksum, and
puts the binary at `~/.local/bin/othala`. Then `othala bootstrap` (the installer
offers to start it) builds paru, clones to `~/.local/share/othala/repo`, and runs packages, this
machine's hardware, wallpapers, links, plugins, the theme, the shell backend, the root-owned files
under `system/`, user services, and `chsh` last. Both refuse to run as root or on anything that is not Arch, and
both are safe to re-run.
Getting a machine to that point is documented in
[`docs/00-arch-install.md`](docs/00-arch-install.md); what bootstrap does with it, step by step, is
in [`docs/01-bootstrap.md`](docs/01-bootstrap.md).

## Documentation

[`SPECS.md`](SPECS.md) is the architecture and the rules an implementation must satisfy.
[`docs/`](docs/) is how to use it:

| | |
|---|---|
| [00-arch-install.md](docs/00-arch-install.md) | Arch from the ISO to first boot: GRUB, btrfs subvolumes, snapper |
| [01-bootstrap.md](docs/01-bootstrap.md) | What the installer and bootstrap do, and how to do it by hand |
| [02-stow.md](docs/02-stow.md) | The symlink layer, its three file categories and its traps |
| [10-themes.md](docs/10-themes.md) | The theme schema, the role vocabulary, adding a theme or an emitter |
| [11-switcher.md](docs/11-switcher.md) | The in-shell switcher, and where a click lands |
| [12-shell-backends.md](docs/12-shell-backends.md) | Backend anatomy, switching, writing a new one |
| [20-hyprland.md](docs/20-hyprland.md) · [21-shell-env.md](docs/21-shell-env.md) · [22-neovim.md](docs/22-neovim.md) · [23-browser.md](docs/23-browser.md) · [24-agents.md](docs/24-agents.md) | Per-component guides |
| [90-maintenance.md](docs/90-maintenance.md) · [91-troubleshooting.md](docs/91-troubleshooting.md) | Keeping a machine current, and fixing it when it is not |
| [99-migration.md](docs/99-migration.md) | chezmoi, fish and Sway mapping tables |

## Predecessor

This replaces `codeberg.org/brewcoua/dotfiles` (chezmoi, Fedora, Sway, fish). The migration
tables live in [`docs/99-migration.md`](docs/99-migration.md).
