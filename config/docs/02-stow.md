# The symlink layer

othala keeps no copy of a config file. Each module's `home/` holds the real files and
`othala link` links them into `$HOME`, so editing `~/.config/foot/foot.ini` edits the working tree and `git diff`
shows it. The layout is GNU stow's, and `othala link` does what
`stow --no-folding --restow` did before the CLI linked natively, so a machine stow linked needs
nothing redone.

## Module layout

A module is a directory `modules/<layer>/<name>/` holding a `module.json` and a `README.md`, and
optionally a `home/`, a `merge/`, `for/<peer>/home/` conditional overlays, and `options/<opt>/home/`
option trees ([SPECS.md](../SPECS.md) §2). The `home/` directory is the module's
*package*: its contents mirror `$HOME` exactly. A `for/<peer>/home/` directory mirrors `$HOME` the same way,
and is linked only while both `<name>` and `<peer>` are enabled (and unlinked when either is disabled).
An `options/<opt>/home/` directory is linked only while `<name>` and its `<opt>` option are enabled. The CLI names no module, so a new directory with
a `module.json` is a new module.

```
modules/tools/foot/home/.config/foot/foot.ini        →   ~/.config/foot/foot.ini
modules/tools/zsh/home/.zshenv                       →   ~/.zshenv
modules/tools/zsh/home/.config/zsh/.zshrc            →   ~/.config/zsh/.zshrc
```

Modules with a `home/` today: `zsh`, `nvim`, `foot`, `tmux`,
`git`, `gpg` ([`25-gpg.md`](25-gpg.md)), `starship`, `bat`, `librewolf`, `task`, `btop`, `paseo` (the daemon's user unit and the desktop entry; [`24-agents.md`](24-agents.md)), `searxng` ([`26-searxng.md`](26-searxng.md)) and `wireplumber` (a Bluetooth headset keeps its playback codec
while its microphone is muted; the reason is in `50-othala-bluetooth.conf`). `plasma` links the `othala-update.desktop` launcher and three files that make KWallet the secrets service ([`20-plasma.md`](20-plasma.md)). The others (`base`,
`greeter`, `snapper`, `hardware`, `theme`, `yazi`, `documents`, `research`) have nothing to link, `tud` links only its conditional `for/git/home/` overlay ([`27-tud.md`](27-tud.md)), `netbird` links `NB_DAEMON_ADDR` via `home/` and `for/zsh/home/` plus `options/gui/home/` when its `gui` option is enabled ([`28-netbird.md`](28-netbird.md)), and `agents`, `claude`, `codex`, `pi`, `vibe`, `antigravity` and `opencode` link from the agents repository's clone instead.
The CLI itself is not one: `install.sh` puts the binary at `~/.local/bin/othala`
([`01-bootstrap.md`](01-bootstrap.md)).

`othala link` and `othala unlink` act on the *enabled* modules, which are `[modules] enabled` in
`~/.config/othala/local.toml`; while that key is absent, every module the platform runs.
`othala module list` shows which are enabled.

## The rules

**Never fold.** Stow's default "tree folding" replaces a missing target directory with a single
symlink, so `~/.config/foot` becomes a link *into the repository*. Anything written there
afterwards lands in the working tree and turns up as an
untracked file. `othala link` creates real directories and links individual files, each link
relative, as stow wrote them.

**Never adopt.** Stow's `--adopt` resolves a conflict by moving your existing file into the
repository, overwriting tracked content with whatever happened to be on the machine, silently.
`othala link` has no such mode: a conflict is backed up (below). Do not run stow by hand with
it either.

**Re-linking changes nothing; `unlink` removes exactly what is ours.** A link already in place
is skipped, which is what makes `othala link` idempotent. `othala unlink` removes the links that
point into a module's `home/` and nothing else, which is what makes a backend swap leave no orphans.

Stow's default ignore list still applies: `.git` and the other version-control names, editor
backups (`*~`, `#*#`, `.#*`) anywhere, and `README*`, `LICENSE*` and `COPYING` at a `home/`'s
top level are never linked.

## Linked config

Every module's `home/` is hand-written and linked; othala never rewrites a linked file. The
application's own config carries its fonts and colours, so it looks right before any othala command
runs. Programs that rewrite their own settings files get a `merge/` instead of a link
([SPECS.md](../SPECS.md) §2.2).

Files under `system/` are not stow's business. They live outside `$HOME`, are owned by root, and
`othala system` copies rather than links them — a root daemon must not read its configuration
out of a directory the user can write (SPECS.md §2.4). Today that is the greeter's config and
the other root-owned files listed there.

Two entries are worth knowing individually:

- **`librewolf`** links `~/.librewolf/chrome.css`. A profile directory is named
  `<random>.<profile>`, so nothing inside it has a path a `home/` could target; a profile's own
  `userChrome.css` may `@import` the stylesheet.
- **`btop`** links only `themes/othala-default.theme`, never `btop.conf`, because btop rewrites
  its entire `btop.conf` when it exits. A symlinked one would write every setting changed in its
  menu back into the repository.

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
for that — `~/.config/zsh/conf.d/99-local.zsh`,
`~/.config/othala/local.toml` — none of which othala tracks or writes over.

## Commands

```sh
othala link                  # every enabled module, backing up what is in the way
othala link foot tmux        # only these
othala link --dry-run        # says what it would do, touches nothing
othala diff                  # the same, for links and merges
othala unlink foot           # names are required
othala unlink --all          # every enabled module
```

`unlink` leaves state alone. It removes symlinks.

## Adding a module

1. Create `modules/<layer>/<name>/module.json` with a `label`, a `description`, the `requires`
   and an `install` recipe for its packages.
2. Write `modules/<layer>/<name>/README.md`: the `description` again, and links to the docs that
   cover the module.
3. Create `modules/<layer>/<name>/home/` mirroring the target path from `$HOME` down. For a
   program that rewrites its own config, use `merge/` instead.
4. Put the application's fonts and colours in that config.
5. `othala module add <name>`, which enables, installs and links it, and starts its `service`.
   The modules in its `requires` that are not enabled yet go first, each in its own transaction.

## Removing one

Use `othala module rm <name> --dry-run` to see which modules are affected. Then run
`othala module rm <name>` to disable and unlink the named module and its enabled dependents.
Packages stay installed. If you are deleting the module from the checkout, update the dependents'
`requires` lists before deleting `modules/<layer>/<name>/`.
