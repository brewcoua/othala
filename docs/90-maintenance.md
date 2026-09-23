# Maintenance

Routine upkeep of a machine already provisioned by othala: keeping packages current, pulling the
repository forward, checking that nothing has drifted, and knowing which command fixes which
symptom. [91-troubleshooting.md](91-troubleshooting.md) covers the failures; this is the work you
do when nothing is broken.

## The short version

```sh
sudo pacman -Syu          # system packages
paru -Sua                 # AUR packages, if any are installed
git -C ~/cwd/othala pull  # the repository
othala sync pkg           # install anything the repository has started declaring
othala link               # link anything new, relink anything moved
othala look reapply       # regenerate fragments against the current look
othala doctor             # confirm the result
```

Five of those seven commands are idempotent no-ops when nothing changed, so the sequence is safe
to run as a habit. `othala doctor` is the one that tells you whether it was needed — including
whether `othala system`, which is not in the loop because the files under `system/` change about
once a year, has fallen behind.

## Updating the repository

Pull, then make the checkout's new state real:

```sh
git -C ~/cwd/othala pull
othala sync pkg        # a package set gained an entry
othala link            # a new stow package, or a file that moved between packages
othala look reapply    # an emitter or a scheme changed
othala shell restart   # a shell backend's QML or config changed
othala system          # a root-owned file under system/ changed
```

The five steps are separate because they answer different questions, and running the wrong one
wastes time rather than causing harm:

- **`othala sync pkg`** matters when `packages/*.json` changed. It installs what is declared and
  missing and removes nothing — it cannot tell a package the repository used to declare from one
  installed by hand, so pruning would be guesswork with root privileges. `pacman -Qdtq` is the
  tool for that, by hand.
- **`othala link`** matters when the set of *files* changed — a package was added, a file was
  renamed, a config moved from one package to another. stow only creates links for files that
  exist, so a file added upstream has no link until `link` runs again. `--restow` means running it
  when nothing changed costs a directory walk and nothing else.
- **`othala look reapply`** matters when the *generated* content would change: an emitter was
  edited, a scheme's colours were adjusted, a role was added. It re-runs every emitter against the
  state already in `~/.local/state/othala/look.json` and fires the reload hooks — it does not
  re-resolve the look, so overrides set with `othala look set` survive.
- **`othala shell restart`** matters when the shell backend's own files changed. QML is read at
  start, so a repaint driven by `look.json` will not pick up new components.
- **`othala system`** matters when anything under `system/` changed — today, the greeter's
  configuration. These are the only files othala manages that are *not* symlinks, so a pull
  updates the checkout and nothing else; the copy is a separate, deliberate step because it
  writes to `/etc` as root ([SPECS.md](../SPECS.md) §2.4). It asks for a password and compares
  before copying, so running it when nothing changed costs one line of output.

Hand-written configs need nothing: they are symlinks, so a pull updates them in place. A zsh change
lands at the next prompt, an nvim change at the next launch, a Hyprland change after
`hyprctl reload`.

## Updating plugins

Two plugin sets are not managed by `pacman`, and both are deliberately manual:

**Neovim** — `:Lazy update` inside Neovim, then commit the lockfile:

```sh
git -C ~/cwd/othala add stow/nvim/.config/nvim/lazy-lock.json
git -C ~/cwd/othala commit -m 'chore: update nvim plugins'
```

lazy.nvim's update checker is disabled ([22-neovim.md](22-neovim.md)), so plugins move only when
you decide they should. Committing `lazy-lock.json` is what makes a reset reproduce the plugin set
that was last known to work; skipping the commit means the next machine gets whatever is current.

**tmux** — `prefix + I` fetches new plugins, `prefix + U` updates them. tpm itself is cloned into
`~/.config/tmux/plugins/tpm`, which `tmux.conf` pins with `TMUX_PLUGIN_MANAGER_PATH` instead of
tpm's own `~/.tmux` default. None of it is tracked, so there is no lockfile to commit and a fresh
machine installs whatever is current.

`othala sync plugins` does both sides non-interactively: it restores Neovim's plugins from the
committed `lazy-lock.json` — restore, not update, so a machine reproduces the set that was known
to work — and clones tpm and runs its installer. It is what bootstrap calls, and the right command
after a pull that changed the lockfile.

Everything else — zsh completions and highlighting, starship, the CLI toolbelt, Hyprland, the
Quickshell runtime — is a system package and moves with `pacman -Syu`.

## Checking a machine: `othala doctor`

`othala doctor` verifies and changes nothing. It exits non-zero on a **problem** and zero on
**warnings**, the distinction being: a problem means something is wrong now, a warning means
something is not yet wrong. That split is what makes it usable from a script.

What it checks, in order:

| Check | Problem | Warning |
|---|---|---|
| Dependencies | `git`, `stow` or `jq` missing | — |
| Repository | `OTHALA_ROOT` is not a checkout; `bin/oth` does not resolve to `bin/othala` | — |
| Platform | — | not Arch: package and service commands will not work |
| Links | a link points at a missing file; a path is occupied by something othala does not own | files not linked yet |
| Installer damage | — | a stray `~/.zshrc`; uncommitted changes under `stow/` |
| Look | the active look no longer exists; a fragment is missing | no look applied; `matugen` or `imagemagick` absent |
| Assets | a wallpaper is not the size the manifest records | wallpapers not installed; a font the looks name is missing |
| Shell backend | recorded backend is gone; files not linked; `shell.conf` missing; a replaced daemon is running alongside | no backend installed |
| System files | — | a file under `system/` is not installed or differs; `greetd.service` absent or not enabled |
| State | — | no `local.toml` yet |

Three of those deserve a note, because they catch things nothing else reports.

**Writes through a symlink.** Every tracked config in `$HOME` is a symlink into the checkout, so a
vendor installer that appends to a shell rc file — `rustup`, `bun`, `deno`, `nvm`, the usual
`curl … | sh` crowd — edits *tracked content*. `doctor` surfaces this twice: as a stray
`~/.zshrc` that zsh never reads (because `ZDOTDIR` points at `~/.config/zsh`), and as
`git status --porcelain -- stow` output listing changes you did not make. If `stow/` is dirty and
the diff is not yours, something wrote through a link. Move anything worth keeping into
`conf.d/99-local.zsh` and `git checkout` the rest.

**Wallpaper sizes, not checksums.** `doctor` is run often, and hashing a 113 MB collection costs
half a second every time. It compares file sizes and points at `othala assets verify` for the
thorough check. A size mismatch is reported as a problem precisely because it cannot be innocent.

**System drift is a warning, never a problem.** `doctor` never uses sudo — it is run often and
must not ask for a password — so it compares `/etc/greetd/config.toml` only when it can read it
and says so when it cannot. A greeter that is not enabled is reported too: it means the next
boot lands on a TTY, which is inconvenient rather than broken, and `othala system` fixes it.

**A replaced daemon still running.** If the active backend declares it replaces `mako` and `mako`
is running, that is a problem, not a warning: two notification daemons cannot both own the D-Bus
name, the loser simply never receives anything, and the symptom is notifications silently going
nowhere. Neither daemon reports it.

## Checking the assets

```sh
othala assets verify          # checksums every wallpaper, checks every font renders
othala assets fetch           # downloads what is missing, verifies as it goes
othala assets prune           # deletes local wallpapers the manifest does not describe
```

`verify` is the slow, complete counterpart to `doctor`'s size check: it hashes every file against
`assets/wallpapers.json` and runs `fc-list` for every family in `assets/fonts.json`. Run it after
copying the collection between machines, or when a wallpaper looks wrong.

**A checksum mismatch is a hard failure, not a repair job.** `fetch` will not overwrite a file
whose hash disagrees with the manifest, because the two explanations — a corrupt download, or a
manifest entry pointing at something that has since changed upstream — need different fixes, and
silently re-downloading hides both. Delete the file deliberately, then `fetch`.

`prune` deletes, so it asks first and lists what it intends to remove; `--yes` skips the prompt for
scripted use. It only ever touches files under `~/.local/share/othala/wallpapers/` that no manifest
entry claims.

## Adding a machine

The repository is machine-agnostic; per-machine facts live in one untracked file.

1. Follow [00-arch-install.md](00-arch-install.md) to a booted system.
2. Bootstrap it ([01-bootstrap.md](01-bootstrap.md)).
3. Write `~/.config/othala/local.toml` — hostname, profile (`laptop` / `desktop`), the active look,
   any overrides, extra packages. It is gitignored; nothing in it is ever committed.
4. Write `~/.config/hypr/local.lua` for the monitor layout ([20-hyprland.md](20-hyprland.md)).
   Also untracked, for the same reason: a monitor arrangement is true of a desk, not of a
   repository.
5. `othala doctor`.

Nothing else is per-machine. If you find yourself wanting an `if hostname == …` in a tracked file,
that is a sign the value belongs in `local.toml` and the tracked file should read it.

## Changing the look, permanently

`othala look set` writes overrides into `local.toml` and applies them, so a tweak survives a
reboot and a look switch:

```sh
othala look set shape.radius 12 layout.bar bottom
othala look unset shape.radius
othala look unset --all
```

This is the same mechanism the switcher's **Tweaks** pane uses ([11-switcher.md](11-switcher.md)).
Overrides outlive the look they were set under, which is deliberate and occasionally surprising —
`othala look show` prints the resolved state, and `othala look unset --all` returns to the look as
its author wrote it.

To change a look *for everyone*, edit `looks/<name>/look.json` or `schemes/<name>.json` in the
repository and run `othala look reapply`. Commit it; that is the durable form.

## Housekeeping

**Backups.** `othala link` moves anything already occupying a target path into
`~/.local/state/othala/backup/<timestamp>/` rather than adopting or deleting it. Nothing ever
cleans that directory up — a backup that vanishes on a schedule is not a backup. Check it after a
first bootstrap, keep what matters, and delete the directories by hand.

**Generated files.** `~/.local/state/othala/generated/` is disposable: `othala look reapply`
rebuilds all of it. Deleting it is a valid way to confirm every emitter still runs.

**Thumbnails.** `~/.cache/othala/thumbs/` is rebuilt by `othala look index`, keyed by wallpaper
path, mtime and size, so a stale thumbnail regenerates itself. Deleting the cache costs one slow
switcher opening.

## Before committing

```sh
.ci/check.sh
```

This runs every static check over every file. The checks live in `.pre-commit-config.yaml` so that
the hooks git runs and the command you run by hand cannot disagree, and the GitLab pipeline runs
the same entry point in a clean Arch container — a second opinion, not the thing that decides
whether the work is good.

Install the git hook once per checkout so this is automatic:

```sh
uv tool install pre-commit
pre-commit install
```

`shellcheck` and `shfmt` live inside pre-commit's own environments, not on `$PATH`. Run
`.ci/check.sh` rather than the binaries directly, or you will be checking with a different version
than the gate uses. A single hook can be run on its own: `.ci/check.sh shellcheck`.

The heaviest check is `.ci/render-looks.sh`, which renders every emitter against every look and
fails on a missing role, an unparseable fragment or a wallpaper with no local file. It is why a
broken emitter cannot reach a commit. In CI it skips looks that derive their colours from a
wallpaper, loudly: the collection is not tracked, so the container has no image to derive them
from.

Commit messages use conventional-commit prefixes: `feat:`, `fix:`, `docs:`, `chore:`, `refactor:`.

## Not implemented yet

`othala diff` is specified in [SPECS.md](../SPECS.md) §7 and is **not written**. `bin/othala`
reports it as planned rather than pretending. Everything it would report is already available,
just not in one place:

```sh
othala doctor                        # links, fragments, assets, backend
git -C ~/cwd/othala status --short   # anything written through a symlink
othala look show                     # the resolved look, overrides included
othala link --dry-run                # what linking would change
```

`--dry-run` works on every mutating command, and is the honest way to ask any of them what they
would do.
