# Stow, the symlink layer

othala keeps no copy of a config file. `stow/` holds the real files and GNU stow links them
into `$HOME`, so editing `~/.config/foot/foot.ini` edits the working tree and `git diff` shows
it.

## Package layout

`stow/` is the *stow directory*, and each top-level entry inside it is a *package*. A package's
contents mirror `$HOME` exactly:

```
stow/foot/.config/foot/foot.ini   →   ~/.config/foot/foot.ini
stow/zsh/.zshenv                  →   ~/.zshenv
stow/zsh/.config/zsh/.zshrc       →   ~/.config/zsh/.zshrc
```

Packages today: `othala` (the CLI, linked onto `PATH` at `~/.local/bin`), `hypr`, `zsh`,
`nvim`, `foot`, `tmux`, `git`, `starship`, `bat`, `librewolf`.

Shell backends have their own stow directories under `shells/<name>/stow/`, linked and unlinked
by `othala shell use` rather than by `othala link` ([`12-shell-backends.md`](12-shell-backends.md)).

## The invocation, and the four rules

```sh
stow --dir stow --target "$HOME" --no-folding --restow hypr zsh nvim
```

**Always `--no-folding`.** Stow's default "tree folding" replaces a missing target directory
with a single symlink, so `~/.config/hypr` becomes a link *into the repository*. Anything
written there afterwards — including a generated fragment — lands in the working tree and turns
up as an untracked file. `--no-folding` creates real directories and links individual files.

**Never `--adopt`.** It resolves a conflict by moving your existing file into the repository,
overwriting tracked content with whatever happened to be on the machine, silently. If stow ever
reports a conflict, the pre-pass below has a bug; `--adopt` is not the answer.

**`--restow` to re-apply, `-D` to remove.** `--restow` unlinks and relinks in one pass, which is
what makes `othala link` idempotent. `-D` is what makes a backend swap leave no orphans.

**Never stow a generated file.** See the categories below.

## Three categories

Every managed application is in exactly one. The category follows what the application's own
config format can do — not what would be tidy — and putting one in the wrong category either
breaks look switching or clobbers a tracked file.

| Category | Meaning | Applications |
|---|---|---|
| **Stowed** | Hand-written, symlinked, never rewritten by othala | `othala`, `git`, `zsh` |
| **Hybrid** | Hand-written and stowed, includes a generated fragment by absolute path | `hypr`, `foot`, `tmux`, `starship`, `nvim`, `bat`, `librewolf` |
| **Generated** | No include mechanism; the emitter writes the whole file into `~/.config/<app>/`, and stow owns no package | `hyprpaper`, `mako`, `gtk-3.0`, `gtk-4.0`, `qt5ct`, `qt6ct`, `fuzzel`, `hyprlock`, `btop` |

`.ci/check-categories.sh` reads that table out of SPECS.md §2.2 and holds the repository to it:
an application in two categories, a stowed or hybrid one with no package in `stow/`, a package
in `stow/` the table does not name, or a generated one that has a package — which would mean an
emitter writing straight through a symlink into this repository.

Files under `system/` are in none of the three and are not stow's business. They live outside
`$HOME`, are owned by root, and `othala system` copies rather than links them — a root daemon
must not read its configuration out of a directory the user can write (SPECS.md §2.4). Today
that is the greeter's config and nothing else. Do not add them to the table; the check above
would fail, correctly, on a category with no `stow/` package.

Hybrid includes always point at `~/.local/state/othala/generated/`, never at a path beside the
config. That is a second line of defence: even if `--no-folding` were dropped, a generated file
still could not land in the working tree.

Three entries are worth knowing individually:

- **`librewolf`** is hybrid with the inclusion running backwards. A profile directory is named
  `<random>.<profile>`, so nothing inside it has a path stow could target. The *generated*
  `userChrome.css` is what lands in the profile, and it `@import`s the hand-written
  `~/.librewolf/chrome.css` that stow does own.
- **`bat`** is hybrid by name rather than by path: the stowed config says `--theme="othala"`,
  and the emitter writes a theme called `othala` into `$(bat --config-dir)/themes`.
- **`btop`** is generated and owns no package, because btop rewrites its entire `btop.conf` when
  it exits. A symlinked one would write every setting changed in its menu back into the
  repository. `color_theme = "othala"` is set once, by hand, and btop preserves it.

## Conflicts and backups

`othala link` runs a conflict pre-pass before stow. Any target that already exists and is not a
symlink into this repository is moved to `~/.local/state/othala/backup/<timestamp>/`, keeping
its relative path:

```
~/.config/foot/foot.ini  →  ~/.local/state/othala/backup/20260923-131135/.config/foot/foot.ini
```

Stow then runs against a clean target. The backup directory is never pruned automatically.

To restore something: copy it back out and re-run `othala link`, which backs it up again on the
next run. To keep a machine-local change permanently, put it in the file the component reserves
for that — `~/.config/zsh/conf.d/99-local.zsh`, `~/.config/hypr/local.lua`,
`~/.config/othala/local.toml` — none of which othala tracks or writes over.

## Commands

```sh
othala link                  # every package, conflict pre-pass then --restow
othala link foot tmux        # only these
othala link --dry-run        # stow -n -v: says what it would do, touches nothing
othala unlink foot           # stow -D; names are required
othala unlink --all          # every package
```

`unlink` leaves generated files and state alone. It removes symlinks, not the look.

## Adding a package

1. Decide the category above. If the config format has no include directive, it is generated and
   gets no package — write an emitter instead ([`10-looks.md`](10-looks.md)).
2. Create `stow/<app>/` mirroring the target path from `$HOME` down.
3. Put **no colour, radius or font** in it. If it needs them, add the include line pointing at
   `~/.local/state/othala/generated/<app>.<ext>` and write the emitter.
4. Add the application to the SPECS.md §2.2 table, in its category. `.ci/check-categories.sh`
   fails until you do.
5. `othala link <app>`.

## Removing one

`othala unlink <app>`, delete `stow/<app>/`, remove its row from SPECS.md §2.2, and delete
`emit/<app>.sh` if it had one. The generated files it left in `~/.config` are not removed by
`unlink`; delete them by hand.
