# Bootstrap

What the one-line installer does, what it needs, and how to recover when it stops halfway.

## The one line

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/brewcoua/othala/-/raw/master/install.sh | sh
```

`install.sh` is deliberately thin. It gets a checkout onto the machine and hands over:

1. refuse on a non-Arch system, and refuse to run as root;
2. `pacman -S --needed git base-devel jq stow`;
3. install paru if no AUR helper is present;
4. clone to `~/.local/share/othala/repo`, or `git pull --ff-only` if a checkout is already there;
5. `exec bin/othala bootstrap`.

It is POSIX `sh`, not bash: `/bin/sh` is what the pipe above runs. It is the one piece of othala
that executes before the repository exists, which is why it stays short enough to read in full
before trusting it.

Three details in it are not obvious:

- **`$0` is `sh` when piped.** The script locates its own directory to decide whether it is being
  run from a checkout — `./install.sh` uses the tree it lives in rather than cloning over the top
  of it. Piped, there is no such directory, and that absence is the signal to clone. The
  predecessor repository's `~/.local/share/chezmoi/install.sh` solved this first.
- **stdin is the script.** `curl … | sh` leaves `sh` reading the script from stdin, so `pacman`,
  `sudo` and `makepkg` have nothing to prompt on. Each of them is handed `/dev/tty` explicitly;
  reopening stdin for the whole script is not an option, because `sh` is still reading it.
- **paru comes from `paru-bin`.** The source package builds a Rust toolchain first, which is a
  long way round on a machine that does not have one yet. If the build fails the installer warns
  and continues: the only AUR package in the repository is a font.

The clone uses **https**, so it works before any key exists on the machine. Pushing wants ssh,
and the installer prints the `git remote set-url` line for it.

## What `othala bootstrap` does

Composition only: every step is a command that exists on its own, so any of them can be re-run
in isolation afterwards.

| Step | Command underneath | Notes |
|---|---|---|
| Packages | `othala sync pkg` | `packages/*.json` plus `local.toml`'s extras, pacman then AUR |
| Assets | `othala assets fetch` | Every wallpaper, checksummed. The only network step after the clone |
| Links | `othala link` | Every stow package, conflicts backed up first ([`02-stow.md`](02-stow.md)) |
| Plugins | `othala sync plugins` | Neovim's from `lazy-lock.json`, tmux's with tpm |
| Catalogue | `othala look index` | Resolves every look; builds thumbnails |
| Look | `othala look use <local.toml `look`>` | Renders fragments, fires reload hooks |
| Shell | `othala shell use astral` | Installs `packages/shell-astral.json`, stows the backend, writes `hypr-shell.lua`, starts it |
| System files | `othala system` | Copies `system/` into `/` with sudo — the greeter, the boot loader, the snapshot stack — and enables the four units they configure |
| Services | `systemctl --user enable …` | foot server socket, pipewire, gpg-agent |
| Login shell | `chsh -s /bin/zsh` | Last, so a failure never leaves an unusable shell |

The order matters in six places. Packages come first, because every later step calls a program.
Assets come before looks, because a look that matches its colours to a wallpaper cannot resolve
without the image. Links come before the plugins and the look: lazy.nvim is only reachable
through a symlinked `~/.config/nvim`, and the fragments a look writes are only read through
configs that are already symlinked. The system files come after the shell backend, because the
greeter they configure launches the session that backend has to be ready for; the rest of what
that step writes is read at the next boot rather than now, so it has no ordering constraint of its
own. `chsh` comes last, for the reason in the table.

Two of the steps decide something for themselves, and say so in the log:

- **the look.** `OTHALA_LOOK` wins, then the active look, then `local.toml`'s `look` key. A
  machine with no `local.toml` — the normal first boot — has none of those, so bootstrap warns
  and applies `nocturne` rather than stopping.
- **the shell backend's packages.** `othala sync pkg` deliberately skips the backends' package
  sets, because installing every backend's dependencies would defeat the point of having
  backends. `othala shell use` installs the one it is switching to, which is why `quickshell`
  arrives at step 7 and not step 1.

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

The greeter is the one screen that cannot follow the look. It runs before any user session
exists, so it has no access to the resolved state and no way to be reloaded when a look
changes — which is why its config is hand-written and contains no colour.

## The boot and snapshot stack

The same step installs the boot loader's configuration and the snapshot policy, and enables the
three units that make a snapshot appear in the boot menu and expire on its own:

| File | What it decides |
|---|---|
| `/etc/default/grub` | os-prober on, cryptodisk on, no recovery entry. `grub-mkconfig` reads only this file — there is no `grub.d/` drop-in directory on Arch |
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
| `OTHALA_ROOT` | Where the checkout lives and is cloned to. Defaults to `~/.local/share/othala/repo`, beside the wallpapers othala downloads |
| `XDG_CONFIG_HOME` `XDG_STATE_HOME` `XDG_DATA_HOME` `XDG_CACHE_HOME` | Respected everywhere; othala never hard-codes `~/.config` |
| `DRY_RUN=1` | Equivalent to passing `--dry-run`; every mutating command honours it |
| `OTHALA_OS_ID` | Overrides `/etc/os-release` detection. For testing the non-Arch refusal |
| `OTHALA_REPO` | What `install.sh` clones. Defaults to the https URL, so no key is needed |
| `OTHALA_LOOK` | The look bootstrap applies, over anything `local.toml` says |
| `OTHALA_SHELL_BACKEND` | The backend bootstrap installs. Defaults to `astral` |
| `OTHALA_AUR_HELPER` | The helper `othala sync` calls. Defaults to paru, then yay |
| `OTHALA_NOCONFIRM=1` | Passes `--noconfirm` to pacman and the AUR helper. For an unattended run |

## Re-running

Bootstrap is idempotent by construction: each step is, and nothing depends on a step having run
for the first time. Re-running after a `git pull` is the normal way to bring a machine up to
date — see [`90-maintenance.md`](90-maintenance.md).

Nothing in bootstrap is destructive except the conflict pre-pass in `othala link`, and that
moves files to `~/.local/state/othala/backup/<timestamp>/` rather than deleting them.

## Recovery

Every step is a standalone command, so a bootstrap that stops halfway is resumed by running the
rest by hand. `othala doctor` reports which ones have not taken effect.

The symptoms below are quoted as plain output. On a colour terminal the `error:` and `warn:`
prefixes appear as a red `✗` (`x` in `install.sh`) and a yellow `!`.

| Symptom | Where it stopped | Fix |
|---|---|---|
| `error: required command missing: jq` | Step 2 of `install.sh` | `sudo pacman -S jq stow git` |
| `error: othala bootstrap provisions Arch` | Before step 1 | Nothing here is portable; see SPECS.md §1 |
| `warn: no AUR helper found` | The Packages step | `sudo pacman -S --needed base-devel`, then re-run `install.sh` |
| Packages installed, nothing linked | Before `othala link` | `bin/othala link` |
| Links present, everything unstyled | Before `othala look use` | `bin/othala look use nocturne` |
| A look fails on a missing wallpaper | Assets step skipped or interrupted | `bin/othala assets fetch` |
| Hyprland starts with no bar | Shell step skipped | `bin/othala shell use astral` |
| Boot lands on a TTY, no login prompt | System files step skipped | `bin/othala system`, then reboot |
| A new kernel is missing from the boot menu | System files step skipped, so the pacman hook is absent | `bin/othala system`, then `sudo grub-mkconfig -o /boot/grub/grub.cfg` |
| `pacman` aborts before doing anything | snapper's `root` config is missing or broken | `snapper -c root list`; see [`91-troubleshooting.md`](91-troubleshooting.md) |
| `greetd` starts and drops straight back | The session command is wrong | `journalctl -u greetd -b`; see [`91-troubleshooting.md`](91-troubleshooting.md) |
| Neovim opens with no plugins | Plugins step skipped | `bin/othala sync plugins` |
| Shell is still bash after logout | `chsh` step | `chsh -s /bin/zsh`, then log out |

A checksum mismatch during `assets fetch` is a hard stop, not something to retry past: the file
at the other end is not the file the manifest describes, and which of the two is wrong is a
decision for a person ([`10-looks.md`](10-looks.md)).

## By hand

Bootstrap is composition, so the same machine can be brought up one step at a time — which is
what to do when a step failed, or when only part of it is wanted:

```sh
sudo pacman -S --needed git base-devel jq stow
mkdir -p ~/.local/share/othala
git clone https://gitlab.com/brewcoua/othala.git ~/.local/share/othala/repo
cd ~/.local/share/othala/repo

bin/othala sync pkg                # packages/*.json, pacman then the AUR
bin/othala assets fetch            # wallpapers, verified against assets/wallpapers.json
bin/othala link                    # symlink every stow package into $HOME
bin/othala sync plugins            # lazy.nvim from the lockfile, tmux plugins with tpm
bin/othala look index              # the switcher's catalogue and its thumbnails
bin/othala look use nocturne       # render every fragment, fire every reload hook
bin/othala shell use astral        # install and start the desktop shell
bin/othala system                  # /etc/ files, and enable the four system units
bin/othala doctor                  # confirm the result

chsh -s /bin/zsh
```

`bin/othala link` includes the `othala` package itself, which puts `othala` and `oth` on `PATH`
at `~/.local/bin`, so the `bin/` prefix is only needed before that line.

The one command in that list that asks for root is `othala system`, and it is also the one to
run again after a `git pull` that touched `system/`. It compares before it copies, so running
it when nothing changed prints one line and does nothing.

The two commands bootstrap does *not* wrap are the user services and `chsh`, both of which it
runs itself. It enables the units rather than starting them — a socket only has to be listening,
and starting a user service from a TTY mid-bootstrap asks it to find a Wayland session that does
not exist yet — and it skips `chsh` when zsh is already the login shell, is not installed, or is
not listed in `/etc/shells`.
