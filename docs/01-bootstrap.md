# Bootstrap

What the one-line installer and `othala bootstrap` do, what they need, and how to recover when
they stop halfway.

## The one line

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/futharkd/othala/cli/-/raw/master/install.sh | sh
```

`install.sh` is deliberately thin. It installs one file — the `othala` binary — and hands over:

1. refuse to run as root, on a non-Arch system, or without sudo;
2. `pacman -S --needed git`;
3. download the latest release: `othala-x86_64-linux-musl` and `SHA256SUMS`, over https only,
   redirects included;
4. check the binary against `SHA256SUMS`, then run its `self version`, which must name the same
   release;
5. install it as `~/.local/bin/othala`, with `oth` a link to it;
6. offer to run `othala bootstrap`, or say to.

It is POSIX `sh`, not bash: `/bin/sh` is what the pipe above runs. It is the one piece of othala
that runs unverified, which is why it stays short enough to read in full before trusting it.
The checksum comes from the same release as the binary, so it catches a corrupted or
half-published download, not a tampered one: the binary is trusted as far as the GitLab release
is.

Two details in it are not obvious:

- **stdin is the script.** `curl … | sh` leaves `sh` reading the script from stdin, so `sudo`
  and `pacman` have nothing to prompt on. Each is handed `/dev/tty` explicitly; reopening stdin
  for the whole script is not an option, because `sh` is still reading it. With no terminal at
  all (cron, CI), it does not offer to start bootstrap.
- **The swap is a rename.** The binary is copied beside its destination and renamed over it, so
  `~/.local/bin/othala` is always a whole binary — the old one or the new one. That is also what
  replaces the link a machine set up by the bash CLI still has there. A binary pacman owns is
  refused: update that one with pacman.

`OTHALA_VERSION=v1.2.3` installs that release instead of the latest.

## What `othala bootstrap` does

Composition only: every step is a command that exists on its own, so any of them can be re-run
in isolation afterwards. On a terminal it asks for the theme and the shell backend, shows the
steps it will run, and asks before starting; `--preset`, `--shell` and `--yes` answer for it.

| Step | Command underneath | Notes |
|---|---|---|
| `base` | `pacman -S --needed base-devel git` | What building from the AUR needs |
| `helper` | `makepkg -si` on `paru` | Skipped when a working AUR helper is installed. From source, not `paru-bin`: a binary package is linked against the libalpm that existed when it was built, so a pacman soname bump leaves it unable to run. `makepkg -s` pulls the `cargo` makedepend itself. A helper that is installed and will not run counts as absent, so this step is also the rebuild. A failed build warns and continues: the only AUR package is a font |
| `checkout` | `git clone`, or `othala repo pull` | Clones `OTHALA_REPO` over https into `OTHALA_ROOT`, and prints the `git remote set-url` line for pushing over ssh |
| Packages | `othala sync pkg` | The `install` recipes of the enabled modules plus `local.toml`'s extras, pacman then AUR. On a fresh machine every module is enabled |
| `hardware` | `othala hardware` | What this machine's CPU and GPU need: the matching groups of `modules/system/hardware/hardware.json`, the two generated `/etc` drop-ins, and the session's environment fragment. Asks for a password, like the system files step |
| Assets | `othala assets fetch` | Every wallpaper, checksummed. The only network step after the clone |
| Links | `othala link` | Every enabled module's `home/`, conflicts backed up first ([`02-stow.md`](02-stow.md)) |
| Plugins | `othala sync plugins` | Neovim's from `lazy-lock.json`, tmux's with tpm |
| Catalogue | `othala theme index` | Resolves every preset; builds thumbnails |
| Preset | `othala preset use <local.toml `preset`>` | Renders fragments, fires reload hooks |
| Shell | `othala shell use astral` | Clones the shell checkout, installs the packages in its `profile.json`, stows its configs, writes `generated/hypr-shell.lua`, starts it |
| System files | `othala system` | Copies `system/` into `/` with sudo — the greeter, the boot loader, the snapshot stack — and enables the units they configure |
| Services | `systemctl --user enable …` | foot server socket, pipewire, gpg-agent. A unit with no `[Install]` section reports `static` and is left alone: there is nothing to enable, and gpg launches its own agent through the socket it listens on |
| `defaults` | writes `~/.config/mimeapps.list` | Pictures open in astral's viewer, else `swayimg`; video in `mpv`. Only the `[Default Applications]` keys for those types are written; every other line is kept. Each value is a list, and xdg-open takes the first whose desktop file exists, so the same file works under either backend |
| Login shell | `chsh -s /bin/zsh` | Last, so a failure never leaves an unusable shell |

The step names in the first column are what `--from` and `--only` take; the rest are
`packages`, `hardware`, `assets`, `links`, `plugins`, `index`, `theme`, `shell`, `system`,
`services` and `login-shell`.

The order matters in seven places. The base packages and the checkout come first, because every
later step calls a program or reads the checkout. The hardware step comes straight after the
packages: it installs against the databases that step refreshed, and it regenerates the initramfs
and the boot menu, both of which are read at the next boot.
Assets come before themes, because a theme that matches its colours to a wallpaper cannot resolve
without the image. Links come before the plugins and the theme: lazy.nvim is only reachable
through a symlinked `~/.config/nvim`, and the fragments a theme writes are only read through
configs that are already symlinked. The system files come after the shell backend, because the
greeter they configure launches the session that backend has to be ready for; the rest of what
that step writes is read at the next boot rather than now, so it has no ordering constraint of its
own. `chsh` comes last, for the reason in the table.

Two of the steps decide something for themselves, and say so in the log:

- **the preset.** `--preset` or `OTHALA_PRESET` wins, then `local.toml`'s `preset` key, then a choice
  on a terminal. A machine with no `local.toml` and no terminal — an unattended first boot — has
  none of those, so bootstrap warns and applies `nocturne` rather than stopping.
- **the shell backend's packages.** `othala sync pkg` deliberately skips the backends' inline
  packages, because installing every backend's dependencies would defeat the point of having
  backends. `othala shell use` installs the one it is switching to, which is why `quickshell`
  arrives at the `shell` step and not with the other packages.

The backend's packages are also why the Shell step can prompt for a password long after the
Packages step finished. That is expected, not a bootstrap that lost its place — and the System
files step prompts for one too, for the same reason: it writes to `/etc`.

## The greeter

Without this step a freshly provisioned machine boots to a TTY and has no way to start a
Hyprland session, which is the one gap that makes everything else unreachable. othala's answer
is **greetd** running **tuigreet** on tty1.

`system/etc/greetd/config.toml` is tracked, and `othala system` copies it to
`/etc/greetd/config.toml` with sudo. Copied, not symlinked: greetd runs as root before any user
session exists, and a root daemon reading its command line out of a checkout the user can write
is a bad trade for the convenience of a link ([SPECS.md](../SPECS.md) §2.4). The same command
enables `greetd.service`; it does not start it, because starting it would take away the
terminal bootstrap is running in. The greeter appears at the next boot.

Four consequences worth knowing before the first reboot:

- **`greetd.service` takes tty1 over from the getty.** It declares
  `Conflicts=getty@tty1.service`, so there is nothing to disable by hand — and no second login
  prompt fighting for the terminal.
- **It is enabled through an alias, not a `WantedBy`.** Its whole `[Install]` section is
  `Alias=display-manager.service`, and `graphical.target` declares
  `Wants=display-manager.service`, so `systemctl enable greetd` works by making greetd *be* this
  machine's display manager. Enabling a second one therefore replaces the link rather than
  failing, and `systemctl is-enabled greetd.service` — which reports `enabled` on the strength of
  that alias alone — is how to tell which one won.
- **The session is started through uwsm.** The config's `--cmd 'uwsm start -- hyprland.desktop'`
  launches Hyprland under a systemd scope, which is what makes the user units this bootstrap
  enables reachable from inside the session. Point it at `hyprland.desktop`, never at the
  `hyprland-uwsm.desktop` entry Hyprland also ships: that entry *is* `uwsm start`, and starting
  it through uwsm is a loop. `--sessions /usr/share/wayland-sessions` replaces `--cmd` with a
  menu, if more than one session is ever installed.
- **othala owns a file the `greetd` package also ships.** pacman therefore writes
  `/etc/greetd/config.toml.pacnew` on a greetd upgrade rather than replacing the config.
  Check `pacdiff` after one; `othala system` will not notice a `.pacnew`, only a changed
  config. `/var/cache/tuigreet`, where `--remember` stores the last user, is created by the
  `greetd-tuigreet` package's own tmpfiles entry, so nothing here has to make it.

The greeter is the one screen that cannot follow the theme. It runs before any user session
exists, so it has no access to the resolved state and no way to be reloaded when a theme
changes — which is why its config is hand-written and contains no colour.

## The boot and snapshot stack

The same step installs the boot loader's configuration and the snapshot policy, and enables the
three units that make a snapshot appear in the boot menu and expire on its own:

| File | What it decides |
|---|---|
| `/etc/default/grub` | os-prober on, cryptodisk on, no recovery entry. `grub-mkconfig` reads only this file — there is no `grub.d/` drop-in directory on Arch — so it ends by sourcing `/etc/default/grub.hardware` (othala's, from the hardware step) and `/etc/default/grub.local` (yours, never written by othala). Append to `GRUB_CMDLINE_LINUX_DEFAULT` in either; an assignment drops `loglevel=3 quiet` |
| `/etc/default/grub-btrfs/config` | which snapshots reach the menu, and how their entries read |
| `/etc/snapper/configs/root` | how much history is kept: `NUMBER_LIMIT="5-10"` plus 3 hourly, 7 daily and 3 weekly |
| `/etc/conf.d/snapper` | which snapper configs the timers act on — `root`, and only `root` |
| `/etc/snap-pac.ini` | which packages make a pacman transaction important enough for its own retention pool |
| `/etc/pacman.d/hooks/95-grub-mkconfig.hook` | regenerate `grub.cfg` whenever a kernel changes, so a new kernel actually appears in the menu |

| Unit | Without it |
|---|---|
| `grub-btrfsd.service` | snapshots exist on disk and never appear in the boot menu |
| `snapper-timeline.timer` | only pacman transactions are snapshotted, and the hourly, daily and weekly buckets stay empty |
| `snapper-cleanup.timer` | nothing ever expires a snapshot, and the disk fills |

Two ordering facts, because both bite quietly:

- **`grub.cfg` is generated, so the tracked `/etc/default/grub` changes nothing until something
  regenerates it.** Run `sudo grub-mkconfig -o /boot/grub/grub.cfg` once after this step; the
  pacman hook takes over from the next kernel update onwards.
- **`snapper -c root create-config /` must already have run**, which
  [`00-arch-install.md`](00-arch-install.md) does in its section 12. This step *replaces* the
  configuration that generated; it does not create `/.snapshots`. On a machine where
  `snapper -c root list` fails, `pacman` will also refuse to do anything at all, because
  snap-pac's pre-transaction hook carries `AbortOnFail` — see
  [`91-troubleshooting.md`](91-troubleshooting.md).

## Environment

| Variable | Effect |
|---|---|
| `OTHALA_ROOT` | The config checkout. Defaults to `~/.local/share/othala/config` |
| `OTHALA_SHELL_ROOT` | The shell checkout. Defaults to `~/.local/share/othala/shell` |
| `XDG_CONFIG_HOME` `XDG_STATE_HOME` `XDG_DATA_HOME` `XDG_CACHE_HOME` | Respected everywhere; othala never hard-codes `~/.config` |
| `OTHALA_VERSION` | The release `install.sh` installs, as `vX.Y.Z`. Defaults to the latest |
| `OTHALA_RELEASES` | The GitLab project releases come from, for `install.sh` and `othala self update`. https only |
| `OTHALA_OS_ID` | Overrides `/etc/os-release` detection. For testing the non-Arch refusal |
| `OTHALA_REPO` `OTHALA_SHELL_REPO` | What bootstrap clones for the config and shell checkouts. Default to the https URLs, so no key is needed |
| `OTHALA_PRESET` | The preset bootstrap applies, over anything `local.toml` says. Same as `--preset` |
| `OTHALA_SHELL_BACKEND` | The backend bootstrap installs. Defaults to the active one, then `astral`. Same as `--shell` |
| `OTHALA_NO_INPUT=1` | Never prompt, as `--no-input`: take every default, and refuse what needs a confirmation |
| `OTHALA_COLOR` | `always`, `never` or `auto`, as `--color` |
| `OTHALA_LOG` | A log filter for `-v`-level detail, e.g. `debug` |
| `OTHALA_AUR_HELPER` | The helper `othala sync` calls. Defaults to paru, then yay |
| `OTHALA_HARDWARE` | What the hardware step should act on, as `amd-cpu,amd-gpu`, over what it detects. For testing, and for a machine othala reads wrongly |
| `OTHALA_NOCONFIRM=1` | Passes `--noconfirm` to pacman and the AUR helper. For an unattended run |

## Re-running

Bootstrap is idempotent by construction: each step is, and nothing depends on a step having run
for the first time. It records its progress in `~/.local/state/othala/bootstrap.json`, so running
it again after a failure resumes at the step that failed; once every step has finished, running it
again runs them all. `--from <step>` starts elsewhere and `--only <step>` runs one. Bringing a
machine up to date afterwards is `othala update` — see [`90-maintenance.md`](90-maintenance.md).

That file also names the othala that wrote it, and a different binary runs every step again
rather than resuming: a release can add a step, or change what one does, and resuming would skip
exactly those. Re-running the one line above installs the latest release, so an upgrade and a
full re-run come together. Nothing is reinstalled by it — each step finds its work already done
and says so.

Nothing in bootstrap is destructive except the backups `othala link` makes, and those move files
to `~/.local/state/othala/backup/<timestamp>/` rather than deleting them. Each step is a
transaction: one that fails undoes its own changes before bootstrap stops, except for package
installs, which snap-pac has snapshotted instead. A plain log of the run is kept under
`~/.local/state/othala/logs/`, and bootstrap names it when a step fails.

## Recovery

Run `othala bootstrap` again: it resumes at the step that failed. Every step is also a standalone
command, so the rest can be run by hand. `othala doctor` reports which ones have not taken
effect.

The symptoms below are quoted as plain output. On a colour terminal the `error:` and `warn:`
prefixes appear as a red `✗` (`x` in `install.sh`) and a yellow `!`. An error from the binary is
followed by a `hint:` line naming the command to run next.

| Symptom | Where it stopped | Fix |
|---|---|---|
| `error: othala bootstrap provisions Arch` | Before the first step | Nothing here is portable; see SPECS.md §1 |
| `warn: paru could not be installed` | The `helper` step | `sudo pacman -S --needed base-devel`, then `othala bootstrap --only helper` |
| `paru` exits with a libalpm error after an upgrade | Nothing: the binary outlived the pacman it was built against | `othala bootstrap --only helper` rebuilds it |
| No microcode, or a software-rendered desktop | The `hardware` step skipped | `othala hardware` |
| Packages installed, nothing linked | Before `othala link` | `othala link` |
| Links present, everything unstyled | Before `othala preset use` | `othala preset use nocturne` |
| A theme fails on a missing wallpaper | Assets step skipped or interrupted | `othala assets fetch` |
| Hyprland starts with no bar | Shell step skipped | `othala shell use astral` |
| Boot lands on a TTY, no login prompt | System files step skipped | `othala system`, then reboot |
| A new kernel is missing from the boot menu | System files step skipped, so the pacman hook is absent | `othala system`, then `sudo grub-mkconfig -o /boot/grub/grub.cfg` |
| `pacman` aborts before doing anything | snapper's `root` config is missing or broken | `snapper -c root list`; see [`91-troubleshooting.md`](91-troubleshooting.md) |
| `greetd` starts and drops straight back | The session command is wrong | `journalctl -u greetd -b`; see [`91-troubleshooting.md`](91-troubleshooting.md) |
| Neovim opens with no plugins | Plugins step skipped | `othala sync plugins` |
| `error: a transaction did not finish` | A command was killed mid-change | `othala txn rollback <id>`, then run it again ([`90-maintenance.md`](90-maintenance.md)) |
| Shell is still bash after logout | `chsh` step | `chsh -s /bin/zsh`, then log out |

A checksum mismatch during `assets fetch` is a hard stop, not something to retry past: the file
at the other end is not the file the manifest describes, and which of the two is wrong is a
decision for a person ([`10-themes.md`](10-themes.md)).

## By hand

Bootstrap is composition, so the same machine can be brought up one step at a time — which is
what to do when a step failed, or when only part of it is wanted:

```sh
othala bootstrap --only base       # base-devel and git
othala bootstrap --only helper     # paru
othala bootstrap --only checkout   # clone the repository
othala sync pkg                    # the enabled modules' packages, pacman then the AUR
othala hardware                    # this machine's CPU and GPU
othala assets fetch                # wallpapers, verified against assets/wallpapers.json
othala link                        # symlink the enabled modules' home/ into $HOME
othala sync plugins                # lazy.nvim from the lockfile, tmux plugins with tpm
othala theme index                  # the catalogue the Settings app reads, and its thumbnails
othala preset use nocturne           # render every fragment, fire every reload hook
othala shell use astral            # install and start the desktop shell
othala system                      # /etc/ files, and enable the system units
othala doctor                      # confirm the result

chsh -s /bin/zsh
```

Any of them takes `--dry-run` first, to see what it would do.

Two commands in that list ask for root: `othala system`, which is also the one to run again
after a `git pull` that touched `system/`, and `othala hardware`, which writes two drop-ins under
`/etc` and regenerates the initramfs and the boot menu when one of them changed. It compares before it copies, so running
it when nothing changed prints one line and does nothing.

The two commands bootstrap does *not* wrap are the user services and `chsh`, both of which it
runs itself. It enables the units rather than starting them — a socket only has to be listening,
and starting a user service from a TTY mid-bootstrap asks it to find a Wayland session that does
not exist yet — and it skips `chsh` when zsh is already the login shell, is not installed, or is
not listed in `/etc/shells`.
