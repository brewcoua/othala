# othala documentation

How to install a machine, how Plasma's Global Themes are installed, and what to do when something breaks. The
data contract these describe is specified in [`../SPECS.md`](../SPECS.md); these are the guides for
using it. The CLI is documented in `othala/cli` (`docs/cli.md`).

Start at [00-arch-install.md](00-arch-install.md) for a new machine, or
[91-troubleshooting.md](91-troubleshooting.md) when something is already wrong.

## Setting up a machine

| Document | Covers |
|---|---|
| [00-arch-install.md](00-arch-install.md) | Installing Arch from the ISO through to first boot, ending at the single `curl … \| sh` line |
| [01-bootstrap.md](01-bootstrap.md) | What that script, `othala bootstrap` and `othala setup` do, environment variables, re-running, recovery |
| [02-stow.md](02-stow.md) | The link layer: a module's `home/`, conflicts and backups, adding and removing a module |

The greeter — greetd and tuigreet, the one thing othala installs outside `$HOME` — is covered in
[01-bootstrap.md](01-bootstrap.md), and its failure modes in
[91-troubleshooting.md](91-troubleshooting.md).

## Per-component

| Document | Covers |
|---|---|
| [20-plasma.md](20-plasma.md) | What the plasma module sets, the binds, floating and tiling, the Global Themes, a merged key that reverts |
| [21-shell-env.md](21-shell-env.md) | zsh layout, starship, foot, tmux, the toolbelt |
| [22-neovim.md](22-neovim.md) | Structure, plugin set, LSP servers, keymaps |
| [23-browser.md](23-browser.md) | LibreWolf preferences and their rationale, extensions, theming |
| [24-agents.md](24-agents.md) | The agent harnesses (Claude Code, Codex, Pi, Vibe, Antigravity), Paseo, the agents repository's links, compaction and auto modes |
| [25-gpg.md](25-gpg.md) | GnuPG and YubiKey: hardened config, SSH via `gpg-agent`, `pcscd`, touch notifications, backup swap and key rotation |
| [26-searxng.md](26-searxng.md) | The local SearXNG behind the agents' web search: socket activation, engines, checking and stopping it |
| [27-tud.md](27-tud.md) | TU Delft connectivity (`tud`: Mattermost, eduVPN, geteduroam, Git overlay) and academic tooling (`research`: Zotero, Okular, TeX Live) |
| [28-netbird.md](28-netbird.md) | NetBird mesh VPN: ML-KEM post-quantum protection, selectable options (`gui`, `ssh`, `pq-strict`, `block-inbound`), and `/etc/default/netbird` |

## Operations

| Document | Covers |
|---|---|
| [90-maintenance.md](90-maintenance.md) | Updating a machine, `doctor`, assets, plugins, the static checks |
| [91-troubleshooting.md](91-troubleshooting.md) | Failure modes with symptoms and recovery |
| [99-migration.md](99-migration.md) | chezmoi to othala, fish to zsh, Sway mapping tables, and the move to Plasma |
