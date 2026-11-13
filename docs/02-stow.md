# The symlink layer

othala keeps no copy of a config file. Each module's `home/` holds the real files and
`othala link` links them into `$HOME`, so editing `~/.config/foot/foot.ini` edits the working tree and `git diff`
shows it. The layout is GNU stow's, and `othala link` does what
`stow --no-folding --restow` did before the CLI linked natively, so a machine stow linked needs
nothing redone.

## Module layout

A module is a directory `modules/<layer>/<name>/` holding a `module.json` and a `README.md`, and
optionally a `home/` and an `emit/` ([SPECS.md](../SPECS.md) §2). The `home/` directory is the module's
*package*: its contents mirror `$HOME` exactly. The CLI names no module, so a new directory with
a `module.json` is a new module.

```
modules/tools/foot/home/.config/foot/foot.ini        →   ~/.config/foot/foot.ini
modules/tools/zsh/home/.zshenv                       →   ~/.zshenv
modules/tools/zsh/home/.config/zsh/.zshrc            →   ~/.config/zsh/.zshrc
```

Modules with a `home/` today: `hyprland` (the `hypr` application), `zsh`, `nvim`, `foot`, `tmux`,
`git`, `starship`, `bat`, `librewolf`, `task`, `mpv`, `opencode`, `claude` (Claude Code's settings and subagents; [`24-agents.md`](24-agents.md)), `pi` ([`25-pi.md`](25-pi.md)), `searxng` ([`26-searxng.md`](26-searxng.md)) and `wireplumber` (a Bluetooth headset keeps its playback codec
while its microphone is muted; the reason is in `50-othala-bluetooth.conf`). The others (`base`,
`greeter`, `snapper`, `hardware`, `shell`, `theme`, `yazi`, `btop`, `documents`) have nothing to link.
`agents-common` has no `home/` either: its links, what opencode and Claude Code share, point into its
`git` recipe's clone.
The CLI itself is not one: `install.sh` puts the binary at `~/.local/bin/othala`
([`01-bootstrap.md`](01-bootstrap.md)).

`othala link` and `othala unlink` act on the *enabled* modules, which are `[modules] enabled` in
`~/.config/othala/local.toml`; while that key is absent, every module the platform runs.
`othala module list` shows which are enabled.

Shell backends are not modules. They have their own stow directories under
`shells/<name>/stow/` in the shell repository, linked and unlinked by `othala shell use` rather
than by `othala link` ([`12-shell-backends.md`](12-shell-backends.md)).

## The four rules

**Never fold.** Stow's default "tree folding" replaces a missing target directory with a single
symlink, so `~/.config/hypr` becomes a link *into the repository*. Anything written there
afterwards — including a generated fragment — lands in the working tree and turns up as an
untracked file. `othala link` creates real directories and links individual files, each link
relative, as stow wrote them.

**Never adopt.** Stow's `--adopt` resolves a conflict by moving your existing file into the
repository, overwriting tracked content with whatever happened to be on the machine, silently.
`othala link` has no such mode: a conflict is backed up (below). Do not run stow by hand with
it either.

**Re-linking changes nothing; `unlink` removes exactly what is ours.** A link already in place
is skipped, which is what makes `othala link` idempotent. `othala unlink` removes the links that
point into a module's `home/` and nothing else, which is what makes a backend swap leave no orphans.

**Never link a generated file.** See the categories below.

Stow's default ignore list still applies: `.git` and the other version-control names, editor
backups (`*~`, `#*#`, `.#*`) anywhere, and `README*`, `LICENSE*` and `COPYING` at a `home/`'s
top level are never linked.

## Three categories

Every managed application is in exactly one. The category follows what the application's own
config format can do — not what would be tidy — and putting one in the wrong category either
breaks theme switching or clobbers a tracked file.

| Category | Meaning | Applications |
|---|---|---|
| **Stowed** | Hand-written, symlinked from a module's `home/`, never rewritten by othala | `git`, `zsh`, `opencode`, `searxng`, `wireplumber` |
| **Hybrid** | Hand-written and linked from a module's `home/`, includes a generated fragment by absolute path | `hypr`, `foot`, `tmux`, `starship`, `nvim`, `bat`, `librewolf`, `task`, `mpv`, `pi` |
| **Generated** | No include mechanism; the emitter writes the whole file into `~/.config/<app>/`, and no module has a `home/` for it | `hyprpaper`, `mako`, `gtk-3.0`, `gtk-4.0`, `qt5ct`, `qt6ct`, `fuzzel`, `hyprlock`, `btop` |

`.ci/check-categories.sh` reads that table out of SPECS.md §2.2 and holds the repository to it:
an application in two categories, a stowed or hybrid one with no module that has a `home/`, a
`home/` the table does not name, or a generated one that has a `home/` — which would mean an
emitter writing straight through a symlink into this repository.

Files under `system/` are in none of the three and are not stow's business. They live outside
`$HOME`, are owned by root, and `othala system` copies rather than links them — a root daemon
must not read its configuration out of a directory the user can write (SPECS.md §2.4). Today
that is the greeter's config and nothing else. Do not add them to the table; the check above
would fail, correctly, on a category with no module `home/`.

Hybrid includes always point at `~/.local/state/othala/generated/`, never at a path beside the
config. That is a second line of defence: even if `--no-folding` were dropped, a generated file
still could not land in the working tree.

Three entries are worth knowing individually:

- **`librewolf`** is hybrid with the inclusion running backwards. A profile directory is named
  `<random>.<profile>`, so nothing inside it has a path a `home/` could target. The *generated*
  `userChrome.css` is what lands in the profile, and it `@import`s the hand-written
  `~/.librewolf/chrome.css` that the module's `home/` does own.
- **`bat`** is hybrid by name rather than by path: the linked config says `--theme="othala"`,
  and the emitter writes a theme called `othala` into `$(bat --config-dir)/themes`.
- **`btop`** is generated and its module has no `home/`, because btop rewrites its entire `btop.conf` when
  it exits. A symlinked one would write every setting changed in its menu back into the
  repository. `color_theme = "othala"` is set once, by hand, and btop preserves it.

## Conflicts and backups

`othala link` plans every module before changing anything. Any target that already exists
and is not a symlink into this repository is moved to
`~/.local/state/othala/backup/<timestamp>/`, keeping its relative path:

```
~/.config/foot/foot.ini  →  ~/.local/state/othala/backup/20260923-131135/.config/foot/foot.ini
```

The whole run is one transaction: if a link cannot be made, the ones already made are removed
and the backups moved back, and `othala txn list` shows what happened. The backup directory is
never pruned automatically.

To restore something: copy it back out and re-run `othala link`, which backs it up again on the
next run. To keep a machine-local change permanently, put it in the file the component reserves
for that — `~/.config/zsh/conf.d/99-local.zsh`, `~/.config/hypr/local.lua`,
`~/.config/othala/local.toml` — none of which othala tracks or writes over.

## Commands

```sh
othala link                  # every enabled module, backing up what is in the way
othala link foot tmux        # only these
othala link --dry-run        # says what it would do, touches nothing
othala diff                  # the same, for links and the theme's generated files together
othala unlink foot           # names are required
othala unlink --all          # every enabled module
```

`unlink` leaves generated files and state alone. It removes symlinks, not the theme.

## Adding a module

1. Decide the category above. If the config format has no include directive, it is generated and
   gets no `home/`: write an emitter instead ([`10-themes.md`](10-themes.md)).
2. Create `modules/<layer>/<name>/module.json` with a `label`, a `description`, the `requires`
   (not `theme`, even with an emitter; add a `fallback` to the output if the app includes the generated file
   unconditionally, SPECS.md §3.5) and an `install` recipe for its packages.
3. Write `modules/<layer>/<name>/README.md`: the `description` again, and links to the docs that
   cover the module.
4. Create `modules/<layer>/<name>/home/` mirroring the target path from `$HOME` down.
5. Put **no colour, radius or font** in it. If it needs them, add the include line pointing at
   `~/.local/state/othala/generated/<app>.<ext>` and write the emitter.
6. Add the application to the SPECS.md §2.2 table, in its category. `.ci/check-categories.sh`
   fails until you do.
7. `othala module add <name>`, which enables, installs and links it, and starts its `service`.

## Removing one

`othala module rm <name>` unlinks it and disables it; its packages stay installed. Then delete
`modules/<layer>/<name>/` and remove its row from SPECS.md §2.2. The generated files it left in
`~/.config` are not removed by `unlink`; delete them by hand.
