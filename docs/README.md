# othala documentation

Planned document set. Files marked *not written* do not exist yet; the architecture they will
describe is specified in [`../SPECS.md`](../SPECS.md).

## Setting up a machine

| Document | Covers | State |
|---|---|---|
| `00-arch-install.md` | Installing Arch from the ISO through to first boot, ending at the single `curl … \| sh` line | not written |
| `01-bootstrap.md` | What that script does, environment variables, re-running, recovery | not written |
| `02-stow.md` | Package layout, the three file categories, conflicts and backups, adding and removing a package | not written |

## Looks and the shell

| Document | Covers | State |
|---|---|---|
| `10-looks.md` | Look schema, role vocabulary, adding a look, scheme or emitter, wallpaper mode | not written |
| `11-switcher.md` | Using the switcher, and how one click reaches every application | not written |
| `12-shell-backends.md` | Backend anatomy, switching, writing a new one | not written |

## Per-component

| Document | Covers | State |
|---|---|---|
| `20-hyprland.md` | Keybind map, monitor configuration, window rules | not written |
| `21-shell-env.md` | zsh layout, starship, the toolbelt | not written |
| `22-neovim.md` | Structure, plugin set, LSP servers, keymaps | not written |
| `23-browser.md` | librewolf preferences and their rationale, extensions, theming | not written |

## Operations

| Document | Covers | State |
|---|---|---|
| `90-maintenance.md` | `sync`, `doctor`, `diff`, updating a machine | not written |
| `91-troubleshooting.md` | Failure modes with symptoms and recovery | not written |
| `99-migration.md` | chezmoi to othala, fish to zsh, Sway to Hyprland mapping tables | not written |
