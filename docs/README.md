# othala documentation

How to install a machine, how the theme engine works, and what to do when something breaks. The
architecture these describe is specified in [`../SPECS.md`](../SPECS.md); these are the guides for
using it.

Start at [00-arch-install.md](00-arch-install.md) for a new machine, or
[91-troubleshooting.md](91-troubleshooting.md) when something is already wrong.

## Setting up a machine

| Document | Covers |
|---|---|
| [00-arch-install.md](00-arch-install.md) | Installing Arch from the ISO through to first boot, ending at the single `curl … \| sh` line |
| [01-bootstrap.md](01-bootstrap.md) | What that script does, environment variables, re-running, recovery |
| [02-stow.md](02-stow.md) | Package layout, the three file categories, conflicts and backups, adding and removing a package |

The greeter — greetd and tuigreet, the one thing othala installs outside `$HOME` — is covered in
[01-bootstrap.md](01-bootstrap.md), and its failure modes in
[91-troubleshooting.md](91-troubleshooting.md).

## Themes and the shell

| Document | Covers |
|---|---|
| [10-themes.md](10-themes.md) | Theme schema, role vocabulary, adding a theme, scheme or emitter, colours from the wallpaper, several monitors |
| [11-switcher.md](11-switcher.md) | Using the switcher, and how one click reaches every application |
| [12-shell-backends.md](12-shell-backends.md) | Backend anatomy, switching, writing a new one |

## Per-component

| Document | Covers |
|---|---|
| [20-hyprland.md](20-hyprland.md) | Keybind map, monitor configuration, window rules |
| [21-shell-env.md](21-shell-env.md) | zsh layout, starship, foot, tmux, the toolbelt |
| [22-neovim.md](22-neovim.md) | Structure, plugin set, LSP servers, keymaps |
| [23-browser.md](23-browser.md) | LibreWolf preferences and their rationale, extensions, theming |
| [24-agents.md](24-agents.md) | opencode and Claude Code: shared rules and skills, subagents, permissions |

## Operations

| Document | Covers |
|---|---|
| [90-maintenance.md](90-maintenance.md) | Updating a machine, `doctor`, assets, plugins, the static checks |
| [91-troubleshooting.md](91-troubleshooting.md) | Failure modes with symptoms and recovery |
| [99-migration.md](99-migration.md) | chezmoi to othala, fish to zsh, Sway to Hyprland mapping tables |

## Not written yet

`othala diff` is specified in [`../SPECS.md`](../SPECS.md) §7 and not implemented.
[90-maintenance.md](90-maintenance.md) says what it would report and which commands report it
today. Everything else in the command contract exists.
