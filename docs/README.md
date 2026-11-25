# othala documentation

How to install a machine, how the theme engine works, and what to do when something breaks. The
data contract these describe is specified in [`../SPECS.md`](../SPECS.md); these are the guides for
using it. The CLI is documented in `othala/cli` (`docs/cli.md`, `docs/contract.md`) and the shell in
`othala/shell` (`docs/astral.md`).

Start at [00-arch-install.md](00-arch-install.md) for a new machine, or
[91-troubleshooting.md](91-troubleshooting.md) when something is already wrong.

## Setting up a machine

| Document | Covers |
|---|---|
| [00-arch-install.md](00-arch-install.md) | Installing Arch from the ISO through to first boot, ending at the single `curl … \| sh` line |
| [01-bootstrap.md](01-bootstrap.md) | What that script, `othala bootstrap` and `othala setup` do, environment variables, re-running, recovery |
| [02-stow.md](02-stow.md) | The link layer: a module's `home/`, the three file categories, conflicts and backups, adding and removing a module |

The greeter — greetd and tuigreet, the one thing othala installs outside `$HOME` — is covered in
[01-bootstrap.md](01-bootstrap.md), and its failure modes in
[91-troubleshooting.md](91-troubleshooting.md).

## Themes and the shell

| Document | Covers |
|---|---|
| [10-themes.md](10-themes.md) | Theme schema, role vocabulary, adding a preset, scheme or emitter, colours from the wallpaper, several monitors |
| [11-settings.md](11-settings.md) | Using the Settings app for the look, and how one click reaches every application |
| [12-shell-backends.md](12-shell-backends.md) | Shell profile anatomy, switching, writing a new one |

## Per-component

| Document | Covers |
|---|---|
| [20-hyprland.md](20-hyprland.md) | Keybind map, monitor configuration, window rules |
| [20-plasma.md](20-plasma.md) | What the plasma module sets, the binds, floating and tiling, re-applying the layout, a merged key that reverts |
| [21-shell-env.md](21-shell-env.md) | zsh layout, starship, foot, tmux, the toolbelt |
| [22-neovim.md](22-neovim.md) | Structure, plugin set, LSP servers, keymaps |
| [23-browser.md](23-browser.md) | LibreWolf preferences and their rationale, extensions, theming |
| [24-agents.md](24-agents.md) | Claude Code: the release, its rules, skills and subagents, permissions |
| [25-pi.md](25-pi.md) | Pi: the offline install, merged settings, providers, the theme |
| [26-searxng.md](26-searxng.md) | The local SearXNG behind Pi's web search: socket activation, engines, checking and stopping it |

## Operations

| Document | Covers |
|---|---|
| [90-maintenance.md](90-maintenance.md) | Updating a machine, `doctor`, assets, plugins, the static checks |
| [91-troubleshooting.md](91-troubleshooting.md) | Failure modes with symptoms and recovery |
| [99-migration.md](99-migration.md) | chezmoi to othala, fish to zsh, Sway to Hyprland mapping tables |
