# Troubleshooting

Failure modes that have actually happened, or that the design makes possible, each with the symptom
first. Most of them are one command away from fixed; the value here is knowing *which* command,
because several of these symptoms look nothing like their cause.

Start with:

```sh
othala doctor
```

It checks the binary and the checkout, links, fragments, assets, the root-owned files and the
boot and snapshot stack, exits non-zero on a real problem, and its warnings are things that are not
yet wrong. If it is clean and something is still broken, the symptom is below.

## Booting and snapshots

### Windows is missing from the boot menu

`os-prober` found nothing, or never ran. It has to run as root, with the other disk attached and
readable, and `grub.cfg` has to be regenerated afterwards:

```sh
sudo os-prober                                # should print the Windows loader
sudo grub-mkconfig -o /boot/grub/grub.cfg     # writes the entry
```

If `os-prober` prints nothing, the usual cause is **Windows Fast Startup**, which leaves the NTFS
partition dirty on shutdown. `os-prober` will not mount a dirty NTFS filesystem, so the partition is
invisible to it. Turn Fast Startup off in Windows (Control Panel → Power Options → *Choose what the
power buttons do* → uncheck *Turn on fast startup*), do a full shutdown from Windows, and run it
again. Hibernation does the same thing for the same reason.

Two other checks: `os-prober` must be installed at all (`pacman -S os-prober`), and
`GRUB_DISABLE_OS_PROBER=false` must be in `/etc/default/grub` — it is in the repository's copy, so
`othala system` puts it there, but a `.pacnew` merge can lose it.

Failing that, the entry can be written by hand into `/etc/grub.d/40_custom`, which
`grub-mkconfig` concatenates verbatim and which nothing overwrites.

### A new kernel is missing from the boot menu

`grub.cfg` is generated, and it is stale. `othala doctor` reports this as a problem, because you
would otherwise discover it at the next boot:

```sh
sudo grub-mkconfig -o /boot/grub/grub.cfg
```

The thing that should have done it automatically is
`system/etc/pacman.d/hooks/95-grub-mkconfig.hook`, which fires on install or removal of `linux` and
`linux-lts`. If it is missing from `/etc/pacman.d/hooks/`, run `othala system`. The hook is othala's
own file and is in no package's `backup=()`, so it never produces a `.pacnew` and never needs
merging.

### A kernel parameter I added to /etc/default/grub is gone

That file is tracked, and `othala system` replaces it with the repository's copy — backing up
what was there to `~/.local/state/othala/backup/<timestamp>/` first, so the line is not lost,
only unused. Machine-specific parameters belong in `/etc/default/grub.local`, which othala never
writes and `/etc/default/grub` sources last. Append, never assign:

```sh
# /etc/default/grub.local
GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT amd_pstate=active"
```

Then `sudo grub-mkconfig -o /boot/grub/grub.cfg`. `/etc/default/grub.hardware` is sourced the
same way, but it is othala's: `othala hardware` rewrites it from detection, so an edit there is
overwritten rather than backed up.

### The desktop is slow, or there is no hardware video decoding

The hardware step has probably not run. It installs the microcode and the GPU's drivers from
`modules/system/hardware/hardware.json`:

```sh
othala hardware          # or: othala bootstrap --only hardware
othala doctor            # the hardware section says what it found and what is missing
```

`OTHALA_HARDWARE=amd-cpu,amd-gpu othala hardware` forces the answer on a machine othala reads
wrongly.

### The touchpad is missing after boot

The boot log shows `irq N: nobody cared` (often printed during the LUKS prompt as
"Disabling IRQ #N"), then `i2c_hid_acpi ... probe failed with error -110`. The touchpad raised
an interrupt while the passphrase prompt waited (a touch is the likely trigger), and the initramfs had no
driver to service it, so the kernel disabled the I2C controller's IRQ. It happens on some boots
and not others. `othala hardware` detects an I2C-HID touchpad and puts `i2c_hid_acpi` and the GPIO
driver in the initramfs; check that it did and that the initramfs was rebuilt:

```sh
grep i2c_hid_acpi /etc/mkinitcpio.conf.d/00-othala-hardware.conf
lsinitcpio /boot/initramfs-linux-lts.img | grep i2c-hid
```

To get the touchpad back without rebooting, rebind the I2C controller:

```sh
echo 0000:00:15.0 | sudo tee /sys/bus/pci/drivers/intel-lpss/unbind
echo 0000:00:15.0 | sudo tee /sys/bus/pci/drivers/intel-lpss/bind
```

`0000:00:15.0` is the PCI device that holds the touchpad's controller (`i2c_designware.0` here);
`ls -d /sys/bus/pci/devices/*/i2c_designware.*` finds it on another machine.

### doctor says the initramfs is older than the drop-in

`othala hardware` writes `/etc/mkinitcpio.conf.d/00-othala-hardware.conf` and regenerates the
initramfs in the same run, so this means the regeneration failed or was interrupted. It is the
same class of failure as a stale `grub.cfg`: the file on disk is right and nothing has read it.

```sh
sudo mkinitcpio -P
```

### The snapshots submenu is missing, or its entries will not boot

The submenu is generated by `grub-btrfs`, which needs three things: the package installed,
`grub-btrfsd.service` enabled — it watches `/.snapshots` with inotify and regenerates the submenu
when a snapshot appears — and `grub.cfg` regenerated at least once with both present.

```sh
systemctl status grub-btrfsd.service
sudo grub-mkconfig -o /boot/grub/grub.cfg     # the submenu is written into grub.cfg
```

If `grub-mkconfig` prints `Detecting snapshots ...` and then stops without an error, leaving
`/boot/grub/grub.cfg.new` behind and `grub.cfg` unchanged, check
`GRUB_BTRFS_ENABLE_CRYPTODISK` in `/etc/default/grub-btrfs/config`. Set to `"true"`, it makes
`41_snapshots-btrfs` look for a `cryptdevice=UUID=<luks uuid>:cryptdev...` in
`GRUB_CMDLINE_LINUX_DEFAULT`, finds none on this layout, and exits under `set -e`. The repository's
copy sets `"false"`; `othala system` installs it. To find any other silent failure in that script,
trace it:

```sh
sudo bash -x /etc/grub.d/41_snapshots-btrfs 2>&1 >/dev/null | tail -30   # last line is the failing command
```

If entries are missing rather than broken, check `GRUB_BTRFS_LIMIT` (the repository sets `30`) and
remember that `GRUB_BTRFS_IGNORE_SNAPSHOT_TYPE=("post")` hides the *post* half of every pacman pair
on purpose — see [90-maintenance.md](90-maintenance.md).

### `pacman` aborts before doing anything

```
error: command failed to execute correctly
```

with nothing installed and no transaction run. `snap-pac`'s pre-transaction hook carries
`AbortOnFail`, so a snapper that cannot take a snapshot takes `pacman` down with it. That is
deliberate — it would rather stop than upgrade you without a rollback point — but it means a broken
snapper config blocks every package operation, including the one that would fix it.

Find out what snapper is unhappy about:

```sh
sudo snapper -c root list          # the error is usually here, in full
findmnt /.snapshots               # must be the @snapshots subvolume, mounted
```

The usual causes: `/.snapshots` is not mounted, `/etc/snapper/configs/root` does not exist because
`snapper -c root create-config /` was never run ([00-arch-install.md](00-arch-install.md) §12), or
the config names a subvolume that no longer matches `/etc/fstab`.

To get `pacman` working again before any of that is fixed, either skip snap-pac for one
transaction:

```sh
sudo SNAP_PAC_SKIP=y pacman -Syu
```

or, if the hook itself is the problem, move it aside — remembering to put it back:

```sh
sudo mv /etc/pacman.d/hooks/05-snap-pac-pre.hook /root/
```

### Snapshots are eating the disk

`snapper-cleanup.timer` is the only thing that applies any limit, and it is the first thing to
check. It runs hourly, so a count that keeps climbing means it is disabled or failing:

```sh
systemctl status snapper-cleanup.timer
sudo snapper -c root list | wc -l              # a healthy machine is around thirty
sudo btrfs filesystem usage /
sudo systemctl start snapper-cleanup.service   # apply the limits now
```

Enable it with `othala system`, which enables the units it manages. `othala doctor` reports a
count over sixty for the same reason.

Two things about the numbers. `df` cannot account for what snapshots pin, so it reports btrfs free
space badly — trust `btrfs filesystem usage`. And deleting a snapshot frees space asynchronously:
btrfs cleans the unreferenced extents in the background, so `usage` catches up over the following
minutes, not immediately.

If the retention policy itself is wrong for the machine rather than broken, it is tracked —
`system/etc/snapper/configs/root`, then `othala system`. Deleting individual snapshots by hand is
`sudo snapper -c root delete 41-48`.

### I need to roll back

[90-maintenance.md](90-maintenance.md) has the three cases: `snapper undochange` for a file, the
**Arch Linux snapshots** submenu for a system that still boots, and a manual subvolume swap from the
Arch ISO for one that does not. Note that `snapper rollback` is not the answer on this layout, and
that section explains why.

## Logging in

### The machine boots to a text login prompt, not the greeter

`greetd` is not enabled, or was never installed. The whole greeter — package, configuration and
unit — arrives with one command:

```sh
othala system                  # copies system/etc/greetd/config.toml, enables greetd.service
systemctl status greetd
```

If `othala system` warns that greetd is not installed, the Packages step never ran or the machine
predates `greetd` being declared:

```sh
othala sync pkg desktop
othala system
```

`othala doctor` reports both cases as warnings rather than problems, because a TTY is still a way
in — which is exactly why it is worth checking rather than noticing at the next reboot.

### The greeter appears, accepts the password, and returns to the greeter

The session command failed. greetd logs the reason to the journal:

```sh
journalctl -u greetd -b --no-pager
```

The usual cause is **Plasma not installed**: the command in `/etc/greetd/config.toml` is
`startplasma-wayland`, from `plasma-workspace`; `othala sync pkg plasma` installs it. A greetd
file older than the checkout's is the other: `othala system` installs the current one.

To get in while fixing it, `Ctrl+Alt+F2` reaches a getty; greetd only takes tty1.

### The greeter is fine but does not follow the Global Theme

That is correct, and not fixable by design. greetd runs as root before any user session exists, so
it starts before Plasma, so no Global Theme reaches it. `system/etc/greetd/config.toml` is hand-written and contains
no colour at all ([SPECS.md](../SPECS.md) §2.4). tuigreet's own flags — `--time`, `--asterisks`,
`--remember` — are the whole of its appearance, and they live in that file.

### A `.pacnew` appeared for a file othala tracks

Expected. Five of the files under `system/` are also shipped by their package and listed in its
`backup=()` array, so pacman writes its new default beside yours instead of over it:
`/etc/greetd/config.toml`, `/etc/default/grub`, `/etc/default/grub-btrfs/config`,
`/etc/conf.d/snapper` and `/etc/snap-pac.ini`. Compare, take anything worth taking **into the
repository** rather than into `/etc`, and copy it out again:

```sh
pacdiff                          # or: diff /etc/default/grub{,.pacnew}
$EDITOR ~/.local/share/othala/config/system/etc/default/grub
othala system
sudo grub-mkconfig -o /boot/grub/grub.cfg   # only for /etc/default/grub
```

Editing `/etc/greetd/config.toml` directly works until the next `othala system`, which backs the
edit up to `~/.local/state/othala/backup/<timestamp>/` and replaces it with the repository's copy.
Nothing is lost, but the change does not survive, which is the point of tracking it.

## Linking


## Fonts and wallpapers

### A font renders as boxes or the wrong family

The configuration names a font the machine does not have. `othala doctor` warns per family, with the package
to install:

```sh
othala assets verify   # every family in assets/fonts.json, via fc-list
fc-list | grep -i inter
```

The `theme` module (labelled "Fonts") installs the fonts the configuration names, so nothing renders
with fallback glyphs. A missing one means the package list and the font manifest have drifted apart.

### A wallpaper is missing or corrupt

```sh
othala assets verify   # hashes everything against assets/wallpapers.json
othala assets fetch    # downloads what is missing
```

**A checksum mismatch is a hard failure, and `fetch` will not overwrite the file.** The two
explanations need different fixes — a corrupt download, or a manifest entry whose upstream file has
changed — and silently re-downloading hides both. Delete the file deliberately, then fetch. If the
fresh download also mismatches, the manifest entry is wrong, not the file.

## Plasma

### The panels are not othala's layout

Setup installs the layout but never applies it. In **System Settings → Global Theme**, choose an
Othala theme, open **Choose what to apply** and tick **Desktop layout**
([20-plasma.md](20-plasma.md)). This replaces the current panels, including any widget added by
hand. If no Othala theme is listed, run `othala setup --only themes` first.

### A setting I changed in System Settings went back

A key that a fragment under `modules/desktop/plasma/merge/.config/` also sets returns to the
fragment's value at the next `othala link`. [20-plasma.md](20-plasma.md) explains how to keep
your value.

### A bind does nothing

Edits to `kglobalshortcutsrc` apply at the next login. Log out and back in after a `link` that
changed it.

## Shell environment

### PATH is missing an entry, or has it twice

`~/.zshenv` carries PATH and environment; `conf.d/` is interactive-only. A PATH entry that is
missing in a script but present in a terminal is in the wrong file. Duplicates should be impossible
— `typeset -U path` de-duplicates — so a repeated entry means something appended to `PATH` as a
string rather than to the `path` array.

```sh
print -l $path
```

### `ssh` asks for a password when the key is in GPG

The GPG agent is the SSH agent, via `SSH_AUTH_SOCK` from `gpgconf`. If the socket is stale:

```sh
gpgconf --kill gpg-agent
gpg-connect-agent /bye
echo $SSH_AUTH_SOCK
```

A `SSH_AUTH_SOCK` that points at something other than a `gpg-agent` socket means another agent
started first — usually a desktop keyring.

### `sudo something` cannot find `something`

`sudo` is a shell function that looks the command up in your `PATH`, because the default
`secure_path` drops `~/.local/bin` ([`21-shell-env.md`](21-shell-env.md)). Two cases miss it:

- **Options before the command**, as in `sudo -u alice tool`. The function passes those through
  untouched rather than guess which argument is the command. Spell the path out.
- **Scripts.** A shell function is not visible to anything but an interactive zsh, so this works in
  a terminal and fails in a script. In a script, use the full path.

The command itself is the only thing looked up. Whatever it runs in turn resolves against root's
`secure_path`, so a tool under `$HOME` that calls another tool under `$HOME` still needs the full
path for the second one.

### A user unit reports `static` instead of `enabled`

Nothing is wrong. A unit with no `[Install]` section cannot be enabled, and
`systemctl --user enable` on one is an error rather than a step, so the services step leaves it
alone. `gpg-agent.socket` is the usual one: gpg launches its own agent through the socket it
listens on, so nothing has to enable it.

```sh
systemctl --user cat gpg-agent.socket    # no [Install] section: static, and fine
```

## The othala CLI

### `another othala is still running`

Mutating commands take `~/.local/state/othala/othala.lock`, and a second one waits a few seconds
before giving up. Usually another othala command is still running, and trying again is
enough. If nothing is running, the lock is released already — it is a `flock`, so a crashed process
cannot leave it held.

### `paru` fails to start after an upgrade

A helper built against an older libalpm cannot run once pacman bumps that soname, which is why
othala builds paru from source and treats a helper that will not run as one that is not there:

```sh
othala bootstrap --only helper
```

`othala sync pkg` skips the AUR packages meanwhile and says so, rather than failing.

### A transaction did not finish

```text
error: transaction 20260925-104233-3f1a did not finish, so its changes may be half made
```

A power loss or a `kill -9` stopped a command halfway, and its journal says so. Mutating commands
refuse to run until it is dealt with, because the files it touched are in an unknown mix of old
and new:

```sh
othala txn show <id>        # what it changed, op by op
othala txn rollback <id>    # put back what it had changed
```

Rolling back is safe to repeat, and resumes where an interrupted rollback stopped. Packages are the
exception: they are not undone, and the journal names the snapper pair that covers them.

### `the checkout needs othala >=X.Y.Z`

The checkout's `othala.toml` says which CLI it was written for. After a `git pull` by hand, the
checkout can be ahead of the binary: `othala self update`. The reverse, a binary too new for the
checkout's schema, is `othala repo pull`. `othala update` does both, in that order.

### `othala self update` refuses a release

Every refusal is on purpose, and none of them changes the installed binary:

- **`SHA256SUMS` lists no …** — the release is published but its pipeline has not finished
  uploading. Wait, or pin the version you have.
- **does not match `SHA256SUMS`**, or the downloaded binary fails its self-test — a corrupt or
  half-published download. Try again; it is never installed.
- **belongs to a package** — pacman owns `~/.local/bin/othala`; update it with pacman.
- **is older than the installed one** — pass `--to X.Y.Z` to downgrade deliberately.

### `othala update` stopped halfway

Each step is a command of its own, and the error names the one to run. Every step is a commit
point: the ones before it stay applied, and the failed one has reverted itself. Fix the cause, run
the named command, then `othala update` again — every step that has nothing to do is a no-op. The
full log is in `~/.local/state/othala/logs/`.

## Static checks

### `shellcheck: command not found`

`shellcheck` and `shfmt` live inside pre-commit's own hook environments, not on `$PATH`. Run the
gate, not the binaries:

```sh
.ci/check.sh              # every hook, every file
.ci/check.sh shellcheck   # one hook
```

Otherwise you are checking with a different version than the gate uses, and a clean run locally can
still fail CI.

### `pre-commit: command not found`

`.ci/check.sh` falls back to `uvx pre-commit`, so it works without an install. git's own hooks
cannot, so install it properly once per machine:

```sh
uv tool install pre-commit
pre-commit install
```

## Last resort

Nothing in othala is stateful in a way that resists being rebuilt. In escalating order:

```sh
othala link                               # relink everything
othala setup --only themes                # reinstall the Global Themes
```

If the checkout itself is suspect, `git status` then `git checkout -- .`, remembering that a dirty
`modules/` may be someone else's installer rather than your own work. And if a machine is beyond
saving, that is what [00-arch-install.md](00-arch-install.md) is for — the whole point of the
repository is that a reset costs an afternoon, not a weekend.
