# othala

ᛟ Ancestral estate, inheritance, the homestead.

Dotfiles, configuration, scripts and documentation for every machine I run, plus a Hyprland
desktop whose entire look changes at runtime from inside the shell.

**Status: roadmap phase 1.** The CLI, the stow layer and the shell environment work; the look
engine, the Quickshell desktop and the bootstrap do not exist yet. [`SPECS.md`](SPECS.md) is
the contract; read it before adding a file.

Machines are named for runes (`thurisaz` is the laptop). othala is the estate they are
provisioned from.

## What it will do

- Take a bare Arch Linux install to a complete working environment with one command.
- Switch the whole desktop look, colours, wallpaper, geometry and fonts together, from a
  Quickshell switcher, with no restart and no download.
- Keep every component replaceable: the shell backend, the look, the terminal and the launcher
  are separate axes.

Built on Arch with Hyprland, Quickshell, zsh, starship and Neovim. Inspired by
[caelestia](https://github.com/caelestia-dots/shell), dependent on none of it.

## What works today

From a checkout:

```sh
bin/othala link           # symlink every stow package into $HOME
bin/othala doctor         # check the checkout, its dependencies and every link
bin/othala unlink othala  # remove one package's links again
```

`othala link` backs up anything already sitting at a target path to
`~/.local/state/othala/backup/<timestamp>/` before stow runs. Every command takes `--dry-run`.
Needs `stow`, `git` and `jq`.

Linkable today: `zsh` (with starship, no plugin manager), `tmux`, `git`, `nvim` (own Lua
config on lazy.nvim) and `othala` itself. `packages/base.json` and `packages/dev.json` list
what they need, all from the Arch repositories: no vendor install script ever runs, because
those append to rc files that are symlinks into this repository.

Colour is absent on purpose. Every one of those configs reads its palette from
`~/.local/state/othala/generated/`, which the look engine fills in phase 2; until then they
fall back to the terminal's own colours.

## Quick start

Once implemented, on a freshly installed Arch system:

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://codeberg.org/brewcoua/othala/raw/branch/master/install.sh | sh
```

Getting to that point is documented in [`docs/00-arch-install.md`](docs/00-arch-install.md).

## Documentation

- [`SPECS.md`](SPECS.md): architecture and the rules implementation must satisfy.
- [`docs/`](docs/): installation, theming, per-component guides, maintenance, troubleshooting.

## Predecessor

This replaces `codeberg.org/brewcoua/dotfiles` (chezmoi, Fedora, Sway, fish). The migration
tables live in [`docs/99-migration.md`](docs/99-migration.md).
