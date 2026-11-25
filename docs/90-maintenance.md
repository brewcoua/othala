# Maintenance

Routine upkeep of a machine already provisioned by othala: keeping packages current, pulling the
repository forward, checking that nothing has drifted, and knowing which command fixes which
symptom. [91-troubleshooting.md](91-troubleshooting.md) covers the failures; this is the work you
do when nothing is broken.

## The short version

```sh
othala update
```

That is the whole loop, in one command:

```sh
othala self update        # the binary, from the latest release
othala repo pull          # the repository, fast-forward only
paru -Syu                 # every package, repositories and AUR in one transaction (dnf upgrade on Fedora)
othala sync pkg           # install anything the repository has started declaring
                          # then: npm update and git pull for the npm and git recipes
othala hardware           # this machine's CPU and GPU: packages, /etc drop-ins, session env
othala link               # link anything new, relink anything moved
othala theme reapply       # regenerate fragments against the current theme
othala system             # copy any changed root-owned file, enable any missing unit
othala doctor             # confirm the result
```

Most of those are idempotent no-ops when nothing changed, so the sequence is safe to run as a
habit, and `othala doctor` at the end is what tells you whether it was needed. Each step is also
still a command of its own, so a run that stops halfway is finished by hand.

Four things about `othala update` worth knowing:

- **The binary updates first, then hands over.** If a newer release exists, `othala update`
  installs it and `exec`s the new binary, which carries on from the next step
  (`OTHALA_UPDATE_RESUMED` stops it updating itself twice). Every later step therefore runs the
  code the release shipped. A binary pacman owns, or one the update cannot verify, is left alone
  with a warning and the update carries on with it.
- **The pull comes next, and is checked.** It is fast-forward only, so a dirty or diverged checkout
  stops with a hint instead of merging; with `[update] require_signed = true` in `local.toml` the
  new `HEAD` must also be a signed commit. After it, `othala.toml` must accept this binary: a
  checkout that needs a newer CLI says `run othala self update`.
- **The upgrade goes through the AUR helper when there is one**, because a helper covers the
  official repositories too. Running `pacman -Syu` and then `paru -Syu` would refresh the databases
  twice and leave the machine partially upgraded in between, which is the one state Arch says never
  to be in. With no helper installed it falls back to `pacman -Syu` and warns that AUR packages are
  not being upgraded.
- **There is no snapshot around it.** `snap-pac` already brackets the pacman transaction in a
  snapper pre/post pair, and every other step writes into `$HOME`, which is on `@home` and
  deliberately not snapshotted.

`othala update` does not touch the plugins or the shell backend: both move only when you decide
they should, which is what the next two sections are about.

## Updating the repository

Pull, then make the checkout's new state real:

```sh
othala repo pull
othala sync pkg        # a module gained a package
othala hardware        # modules/system/hardware/hardware.json changed, or the GPU did
othala link            # a new module, or a file that moved between modules
othala theme reapply    # an emitter or a scheme changed
othala shell restart   # a shell backend's QML or config changed
othala system          # a root-owned file under system/ changed
```

The six steps are separate because they answer different questions, and running the wrong one
wastes time rather than causing harm:

- **`othala sync pkg`** matters when a module's `install` recipe changed. It runs every recipe of the
  enabled modules: it installs the packages that are declared and missing, reinstalls a `release`
  recipe at the publisher's latest version (removing the one before it), and leaves an installed
  `npm` or `git` recipe alone, which `othala update` brings up to date in its own step after
  this one. It removes nothing — it cannot tell a package the repository used to declare from one
  installed by hand, so pruning would be guesswork with root privileges. `pacman -Qdtq` is the
  tool for that, by hand.
- **`othala link`** matters when the set of *files* changed — a package was added, a file was
  renamed, a config moved from one package to another. Links exist only for files that exist, so
  a file added upstream has no link until `link` runs again, and a link whose file moved away is
  removed by the same run. Running it when nothing changed costs a directory walk and nothing
  else; `othala diff` shows what it would do first.
- **`othala theme reapply`** matters when the *generated* content would change: an emitter was
  edited, a scheme's colours were adjusted, a role was added. It re-runs every emitter against the
  state already in `~/.local/state/othala/theme.json` and fires the reload hooks — it does not
  re-resolve the theme, so overrides set with `othala theme set` survive.
- **`othala hardware`** matters when `modules/system/hardware/hardware.json` changed, and after a GPU is
  swapped. It re-detects the CPU and GPU, installs the matching groups, rewrites
  `/etc/mkinitcpio.conf.d/00-othala-hardware.conf` and `/etc/default/grub.hardware` when
  detection says something different, and regenerates the initramfs or the boot menu only then.
  Kernel parameters of your own go in `/etc/default/grub.local`, which othala never writes
  ([SPECS.md](../SPECS.md) §2.4).
- **`othala shell restart`** matters when the shell backend's own files changed. QML is read at
  start, so a repaint driven by `theme.json` will not pick up new components.
- **`othala system`** matters when anything under `system/` changed — the greeter's config, the
  boot loader's, the snapshot policy, the `grub-mkconfig` pacman hook. These are the only files
  othala manages that are *not* symlinks, so a pull updates the checkout and nothing else; the copy
  is a separate, deliberate step because it writes to `/etc` as root
  ([SPECS.md](../SPECS.md) §2.4). It asks for a password and compares before copying, so running it
  when nothing changed costs one line of output. `othala update` includes it, which is why it is no
  longer something to remember. After a change to `/etc/default/grub` specifically, regenerate the
  menu — `sudo grub-mkconfig -o /boot/grub/grub.cfg` — because `grub.cfg` is generated and the
  pacman hook only fires on a kernel change.

Hand-written configs need nothing: they are symlinks, so a pull updates them in place. A zsh change
lands at the next prompt, an nvim change at the next launch, a Hyprland change after
`hyprctl reload`.

## Updating plugins

Two plugin sets are not managed by `pacman`, and both are deliberately manual:

**Neovim** — `:Lazy update` inside Neovim, then commit the lockfile:

```sh
git -C ~/.local/share/othala/config add modules/tools/nvim/home/.config/nvim/lazy-lock.json
git -C ~/.local/share/othala/config commit -m 'chore: update nvim plugins'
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
to work — and clones tpm and runs its installer. It is what `othala setup` calls, and the right command
after a pull that changed the lockfile.

Everything else — zsh completions and highlighting, starship, the CLI toolbelt, Hyprland, the
Quickshell runtime — is a system package and moves with `pacman -Syu`.

## Snapshots

Snapshots are not something you maintain. Two timers and a pacman hook create them, one timer
expires them, and nothing here needs a habit. This section is what to do on the day you need one.

**What exists without you asking.** `snap-pac` brackets every pacman transaction — `pacman`,
`paru`, `othala sync pkg`, all of them — in a snapper *pre* and *post* pair, and
`snapper-timeline.timer` takes one snapshot an hour. `snapper-cleanup.timer`, also hourly, is what
keeps the total bounded: it applies `NUMBER_LIMIT` to the pacman pairs and the timeline buckets to
the hourlies. All three are enabled by `othala system`, and `othala doctor` reports it when one is
not.

**Looking at them:**

```sh
snapper -c root list                  # every snapshot, with number, type, date, description
snapper -c root status 41..42         # which files changed between two snapshots
snapper -c root diff 41..42           # the actual content diff
snapper -c root diff 41..42 /etc/fstab   # one file
```

A pacman pair reads as two consecutive numbers with the same description — the package list of that
transaction, truncated to 72 characters by `desc_limit` in `/etc/snap-pac.ini`. `status 41..42` on
that pair is the complete list of what an upgrade touched, which no pacman log gives you.

`list` shows more snapshots than the GRUB menu does, and that is deliberate:
`GRUB_BTRFS_IGNORE_SNAPSHOT_TYPE=("post")` hides the *post* half of every pacman pair from the boot
menu. A post snapshot is the state *after* a transaction — the state you are trying to escape — so
it is useless to boot and halves the menu. It stays on disk, because `diff <pre>..<post>` needs it.

### Wrapping something that is not pacman

`snp` — an alias for `othala snapshot` — takes a pre snapshot, runs a command, and takes the post
snapshot:

```sh
snp make install              # a build that installs outside pacman's knowledge
snp nvim /etc/fstab           # an edit you want a diff of afterwards
snp ./some-vendor-installer.sh
```

Three things about it:

- **It exits with the command's status, not snapper's**, so it composes in a script, and a command
  that failed still gets its post snapshot — that pair is the diff worth reading.
- **Everything after the command name belongs to the command.** `snp make -n` passes `-n` to
  `make`; othala's own options have to come first, as `othala --dry-run snapshot make install`.
- **A command that changed nothing leaves no pair behind**, because the tracked snapper config sets
  `EMPTY_PRE_POST_CLEANUP="yes"`. So using it reflexively costs nothing.

Do not wrap `pacman` or `paru`: `snap-pac` already does, and wrapping produces a redundant second
pair around the first.

### Rolling back

Three cases, cheapest first.

**One file, or a few.** `undochange` reverses the change a pair made, in the live system, with no
reboot:

```sh
snapper -c root status 41..42                 # see what moved
sudo snapper -c root undochange 41..42 /etc/fstab   # one file
sudo snapper -c root undochange 41..42        # everything in the pair
```

This is the right tool for a configuration file an upgrade replaced. It is *not* a transaction —
it copies files back — so it can leave a half-downgraded package whose files no longer match its
database entry. For a bad package, `pacman -U /var/cache/pacman/pkg/<old-version>.pkg.tar.zst` is
better, and `@var_cache` is deliberately not snapshotted so that cache survives.

**A system that boots but is broken.** Reboot, and in the GRUB menu choose
**Arch Linux snapshots**. The submenu lists the snapshots, newest first, by date and description;
booting one gives you the whole system as it was, read-only, which is enough to confirm *which*
snapshot is the good one and to copy files out of it.

**A system that does not boot, or a snapshot you want to keep.** The swap has to happen with `/`
not in use, so do it from the Arch ISO:

```sh
cryptsetup open /dev/nvme0n1p2 cryptroot      # LUKS only
mount -o subvolid=5 /dev/mapper/cryptroot /mnt   # or /dev/nvme0n1p2 without LUKS
mv /mnt/@ /mnt/@broken
btrfs subvolume snapshot /mnt/@snapshots/42/snapshot /mnt/@
umount -R /mnt
reboot
```

`subvolid=5` mounts the *top level* of the volume, where the subvolumes themselves are visible as
directories — `@`, `@home`, `@snapshots` and the rest. Nothing else in the layout changes:
`/etc/fstab` still says `subvol=@`, the new `@` is a writable copy of the snapshot, and `@home` was
never touched because it is a separate subvolume and is not snapshotted. Once the machine is up and
you are sure, `sudo btrfs subvolume delete /mnt/@broken` from the ISO, or from the running system
after mounting `subvolid=5` again.

**`snapper rollback` does not work on this layout, and it is worth knowing why.** The command is
compiled into Arch's snapper, but it works by setting the btrfs *default subvolume* to the snapshot
— and `/etc/fstab` here names `subvol=@` explicitly, which overrides the default at mount time. It
also refuses to start unless the default subvolume already resolves to a snapshot, printing
`Cannot detect ambit since default subvolume is unknown. This can happen if the system was not set
up for rollback.` That is openSUSE's layout, not Arch's. The manual procedure above is the
equivalent, and it is what it would have done.

### What it costs

| Retained | Count | Disk |
|---|---|---|
| pacman pairs (`NUMBER_LIMIT="5-10"`) | 5–10 | ~1–3 GB |
| important pairs (`NUMBER_LIMIT_IMPORTANT="4-6"`, a separate pool) | 4–6 | shares the above |
| timeline (3 hourly + 7 daily + 3 weekly) | 13 | ~1–2 GB |

Roughly **3–5 GB** in total, against 5.75 GiB of installed packages — which is the ceiling on what a
single root snapshot can pin.

It is much cheaper than the count suggests, because **a snapshot costs nothing at creation**: it is
a new subvolume root sharing every extent with the live tree. Space accrues only for extents the
live tree later replaces or deletes, and the snapshots overlap heavily — a timeline snapshot pins
mostly the same `/usr` extents the pacman ones already pin. The weekly buckets are the expensive
ones: a month-old root pins `/usr` extents that a month of `-Syu` has since replaced, which on a
rolling release is most of them. That is the price of catching breakage noticed weeks late.

`/home`, `/var/log` and `/var/cache` are separate subvolumes and are **not** snapshotted, which is
what keeps the number honest. `/home` deliberately so: a snapshot pins deleted data, and data
protection belongs in backups, not here.

**If the disk fills, check `snapper-cleanup.timer` first.** It is the only thing applying any limit,
and a disabled or failing one is the single way this budget stops holding.

```sh
systemctl status snapper-cleanup.timer
snapper -c root list | wc -l
sudo btrfs filesystem usage /
```

`df` on btrfs reports free space badly — it cannot account for what snapshots pin — so
`btrfs filesystem usage` is the one to trust.

## Checking a machine: `othala doctor`

`othala doctor` verifies and changes nothing. It exits non-zero on a **problem** and zero on
**warnings**, the distinction being: a problem means something is wrong now, a warning means
something is not yet wrong. That split is what makes it usable from a script.

Results are grouped under one heading per check. On a colour terminal each line carries a green
`✓`, a yellow `!` or a red `✗`. Piped, redirected or with `NO_COLOR` set, the same lines read
`ok:`, `warn:` and `error:`, so `othala doctor 2>&1 | grep error:` lists the problems:

```text
links
  ok: git: linked
  warn: nvim: 12 file(s) not linked; run othala link nvim
boot
  error: /boot is a separate ext4 filesystem; it must be inside the btrfs volume, with the ESP at /efi (docs/00-arch-install.md §4)
error: 1 problem(s), 1 warning(s)
```

A check with nothing to report prints no heading.

What it checks, in order:

| Check | Problem | Warning |
|---|---|---|
| Dependencies | `git` missing | — |
| Repository | `OTHALA_ROOT` is not a checkout; `othala.toml` does not accept this binary; `~/.local/bin/othala` or `oth` is still a link into the checkout, left from the shell CLI | no `othala.toml`; the binary is not in `~/.local/bin`, or pacman owns it, so `self update` will not replace it |
| Platform | — | not Arch: package and service commands will not work; no `openat2` |
| Hardware | — | nothing detected; a hardware package missing; an `/etc` drop-in missing or stale; an initramfs older than the drop-in |
| Links | a link points at a missing file; a path is occupied by something othala does not own | files not linked yet |
| Installer damage | — | a stray `~/.zshrc`; uncommitted changes under `modules/` |
| Theme | the active theme no longer exists; a fragment is missing; the theme does not render | no theme applied; `matugen` absent |
| Assets | a wallpaper is not the size the manifest records | wallpapers not installed; a font the themes name is missing |
| Shell backend | recorded backend is gone; files not linked; `generated/hypr-shell.lua` missing; a replaced daemon is running alongside | no backend installed |
| System files | — | a file under `system/` is not installed or differs; one of the units is absent or not enabled |
| Boot | `/boot` is a separate filesystem; `grub.cfg` is missing or older than a kernel | `/` is not btrfs; `/.snapshots` missing or unreadable; snapshots piling up |
| State | a transaction did not finish | no `local.toml` yet |

Five of those deserve a note, because they catch things nothing else reports.

**Writes through a symlink.** Every tracked config in `$HOME` is a symlink into the checkout, so a
vendor installer that appends to a shell rc file — `rustup`, `bun`, `deno`, `nvm`, the usual
`curl … | sh` crowd — edits *tracked content*. `doctor` surfaces this twice: as a stray
`~/.zshrc` that zsh never reads (because `ZDOTDIR` points at `~/.config/zsh`), and as
`git status --porcelain -- modules` output listing changes you did not make. If `modules/` is dirty and
the diff is not yours, something wrote through a link. Move anything worth keeping into
`conf.d/99-local.zsh` and `git checkout` the rest.

**Wallpaper sizes, not checksums.** `doctor` is run often, and hashing a 113 MB collection costs
half a second every time. It compares file sizes and points at `othala assets verify` for the
thorough check. A size mismatch is reported as a problem precisely because it cannot be innocent.

**System drift is a warning, never a problem.** `doctor` never uses sudo — it is run often and
must not ask for a password — so it compares each file under `system/` only when it can read it,
and says so when it cannot. Most of them are world-readable; `/etc/snapper/configs/root` is not,
and is reported as unknown rather than guessed at. A unit that is not enabled is reported too, with
the consequence named: no greeter means the next boot lands on a TTY, no `snapper-cleanup.timer`
means snapshots accumulate unbounded. Both are inconvenient rather than broken, and `othala system`
fixes both.

**The boot check is mostly about `grub.cfg` being stale.** `grub.cfg` is generated, so a kernel
newer than it means the `95-grub-mkconfig` pacman hook did not run and the boot menu does not list
the kernel that is actually installed — which you discover at the next boot, not now. That is
reported as a problem, and `sudo grub-mkconfig -o /boot/grub/grub.cfg` fixes it. Everything else in
that check is a warning, because a machine that is not on btrfs, or has no snapper config yet, is
not broken — it simply has no snapshots. The one soft signal is the snapshot count: past about
sixty, `snapper-cleanup.timer` is not doing its job, and since it runs hourly that is not a
transient overshoot.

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
scripted use. It only ever touches the old `~/.local/share/othala/wallpapers/` and stale thumbnails, never
`~/.local/share/wallpapers/`, which System Settings shares with wallpapers of your own.

## Adding a machine

The repository is machine-agnostic; per-machine facts live in one untracked file.

1. Follow [00-arch-install.md](00-arch-install.md) to a booted system.
2. Bootstrap it and set it up with `othala setup` ([01-bootstrap.md](01-bootstrap.md)).
3. Write `~/.config/othala/local.toml` — hostname, profile (`laptop` / `desktop`), the active theme,
   any overrides, extra packages. It is gitignored; nothing in it is ever committed.
4. Write `~/.config/hypr/local.lua` for the monitor layout ([20-hyprland.md](20-hyprland.md)).
   Also untracked, for the same reason: a monitor arrangement is true of a desk, not of a
   repository.
5. `othala doctor`.

Nothing else is per-machine. If you find yourself wanting an `if hostname == …` in a tracked file,
that is a sign the value belongs in `local.toml` and the tracked file should read it.

## Changing the theme, permanently

`othala theme set` writes overrides into `local.toml` and applies them, so an override survives a
reboot and a scheme or wallpaper change:

```sh
othala theme set shape.radius 12 fonts.size 14
othala theme unset shape.radius
othala theme unset --all
```

This is the same mechanism the Settings app's Appearance page uses ([11-settings.md](11-settings.md)).
Choosing a shipped preset clears the overrides; otherwise they outlive a change of scheme or wallpaper, which is occasionally surprising —
`othala theme show` prints the resolved state, and `othala theme unset --all` returns to the preset as
its author wrote it.

To change a shipped preset *for everyone*, edit `presets/<name>/preset.json` or `schemes/<name>.json` in the
repository and run `othala theme reapply`. Commit it; that is the durable form.

## Housekeeping

**Backups.** `othala link` moves anything already occupying a target path into
`~/.local/state/othala/backup/<timestamp>/` rather than adopting or deleting it. Nothing ever
cleans that directory up — a backup that vanishes on a schedule is not a backup. Check it after a
first bootstrap, keep what matters, and delete the directories by hand.

**Generated files.** `~/.local/state/othala/generated/` is disposable: `othala theme reapply`
rebuilds all of it. Deleting it is a valid way to confirm every emitter still runs.

**Thumbnails.** `~/.cache/othala/thumbs/` is rebuilt by `othala theme index`, keyed by wallpaper
path, mtime and size, so a stale thumbnail regenerates itself. Deleting the cache costs one slow
opening of the Appearance page.

**Logs and transactions.** `bootstrap`, `setup` and `update` also write a plain log to
`~/.local/state/othala/logs/`, and keep the last 10. Transaction journals under
`~/.local/state/othala/txn/` keep the last 20. Both prune themselves.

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

The CLI's own gate runs from `cli/` with the toolchain `rust-toolchain.toml` pins, and the hooks
run the same commands:

```sh
cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked
cargo deny --locked check      # advisories, licences, sources
```

The heaviest check is `.ci/render-themes.sh`, which renders every emitter against every theme and
fails on a missing role, an unparseable fragment or a wallpaper with no local file. It is why a
broken emitter cannot reach a commit. In CI it skips themes that derive their colours from a
wallpaper, loudly: the collection is not tracked, so the container has no image to derive them
from.

Commit messages use conventional-commit prefixes: `feat:`, `fix:`, `docs:`, `chore:`, `refactor:`.

## Undoing a change: transactions

Every command that changes something runs as a transaction: it plans every change first, applies
them one by one, checks each, and reverts the ones already made if a later one fails. The last 20
are kept under `~/.local/state/othala/txn/`:

```sh
othala history                 # the recent transactions, newest first
othala txn show <id>           # what one changed, op by op
othala txn rollback <id>       # undo it
```

A rollback undoes files, links, backups, gsettings, units and the login shell. It does not undo
packages: a pacman transaction is covered by snap-pac's pre/post snapshot pair, whose numbers the
transaction logs, and rolling back is `snapper undochange` by hand. Reload hooks cannot be undone
and do not need to be.

A transaction a crash or a `kill -9` cut short stays *in progress*. The next mutating command
notices it and offers to roll it back, or, when it cannot ask, refuses to run and says
`run othala txn rollback <id>`; `othala doctor` reports it too. Only one mutating command runs at
a time: a second one waits on `~/.local/state/othala/othala.lock` for a few seconds and then gives
up, which is what keeps the Settings app and a `preset use` in a terminal from racing.

To see what a command would do without doing it, `othala diff` compares the links, the generated
files and the system files with what they would be, and `--dry-run` works on every mutating
command.

## Updating othala itself

`othala update` does this first, but it is also a command of its own:

```sh
othala self version            # what is installed
othala self update --check     # is there a newer release?
othala self update             # install it
othala self update --to 1.2.3  # install that release, older ones included
```

A release is accepted only if `SHA256SUMS` lists the binary with the right hash and the
downloaded binary runs and reports the expected version. Then it replaces `~/.local/bin/othala` in
one rename; a failure at any point leaves the old binary as it was. The checksum comes from the
same release as the binary, so it catches a corrupted or half-published download, not a tampered
one: the binary is trusted as far as the GitLab release is.

Releases are cut by tagging a signed commit `vX.Y.Z`. CI builds the binary and `SHA256SUMS` and
publishes them as the tag's release, which `install.sh` and `self update` take as soon as the
pipeline finishes.
