# Bootstrap

What the one-line installer does, what it needs, and how to recover when it stops halfway.

> **Status.** `install.sh` and `othala bootstrap` are specified (SPECS.md §10) and not written.
> No roadmap phase claims them. Everything below describes the contract they must meet; the
> "By hand" section at the end is what works today, and it is the same sequence.

## The one line

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/brewcoua/othala/-/raw/master/install.sh | sh
```

`install.sh` is deliberately thin. It gets a checkout onto the machine and hands over:

1. refuse on a non-Arch system, and refuse to run as root;
2. `pacman -S --needed git base-devel jq stow`;
3. install paru if no AUR helper is present;
4. clone to `~/cwd/othala`, or `git pull` if a checkout is already there;
5. `exec bin/othala bootstrap`.

It must be safe to re-run and must work from a local checkout (`./install.sh`), which is the
form used when testing a change to it. Piped to `sh`, `$0` is `sh` rather than a path — the
predecessor repository's `~/.local/share/chezmoi/install.sh` already solves that and is the
reference implementation.

## What `othala bootstrap` does

Composition only: every step is a command that exists on its own, so any of them can be re-run
in isolation afterwards.

| Step | Command underneath | Notes |
|---|---|---|
| Packages | `othala sync pkg` | `packages/*.json`, pacman then AUR |
| Assets | `othala assets fetch` | Every wallpaper, checksummed. The only network step after the clone |
| Links | `othala link` | Every stow package, conflicts backed up first ([`02-stow.md`](02-stow.md)) |
| Catalogue | `othala look index` | Resolves every look; builds thumbnails |
| Look | `othala look use <local.toml `look`>` | Renders fragments, fires reload hooks |
| Shell | `othala shell use astral` | Stows the backend, writes `hypr-shell.lua`, starts it |
| Services | `systemctl --user enable …` | foot server socket, pipewire, gpg-agent |
| Login shell | `chsh -s /bin/zsh` | Last, so a failure never leaves an unusable shell |

The order matters in three places. Assets come before looks, because a look that matches its
colours to a wallpaper cannot resolve without the image. Links come before the look, because
the fragments a look writes are only read through configs that are already symlinked. `chsh`
comes last, for the reason in the table.

## Environment

| Variable | Effect |
|---|---|
| `OTHALA_ROOT` | Where the checkout lives and is cloned to. Defaults to `~/cwd/othala` |
| `XDG_CONFIG_HOME` `XDG_STATE_HOME` `XDG_DATA_HOME` `XDG_CACHE_HOME` | Respected everywhere; othala never hard-codes `~/.config` |
| `DRY_RUN=1` | Equivalent to passing `--dry-run`; every mutating command honours it |
| `OTHALA_OS_ID` | Overrides `/etc/os-release` detection. For testing the non-Arch refusal |

## Re-running

Bootstrap is idempotent by construction: each step is, and nothing depends on a step having run
for the first time. Re-running after a `git pull` is the normal way to bring a machine up to
date — see [`90-maintenance.md`](90-maintenance.md).

Nothing in bootstrap is destructive except the conflict pre-pass in `othala link`, and that
moves files to `~/.local/state/othala/backup/<timestamp>/` rather than deleting them.

## Recovery

Every step is a standalone command, so a bootstrap that stops halfway is resumed by running the
rest by hand. `othala doctor` reports which ones have not taken effect.

| Symptom | Where it stopped | Fix |
|---|---|---|
| `error: required command missing: jq` | Step 2 of `install.sh` | `sudo pacman -S jq stow git` |
| Packages installed, nothing linked | Before `othala link` | `bin/othala link` |
| Links present, everything unstyled | Before `othala look use` | `bin/othala look use nocturne` |
| A look fails on a missing wallpaper | Assets step skipped or interrupted | `bin/othala assets fetch` |
| Hyprland starts with no bar | Shell step skipped | `bin/othala shell use astral` |
| Shell is still bash after logout | `chsh` step | `chsh -s /bin/zsh`, then log out |

A checksum mismatch during `assets fetch` is a hard stop, not something to retry past: the file
at the other end is not the file the manifest describes, and which of the two is wrong is a
decision for a person ([`10-looks.md`](10-looks.md)).

## By hand, today

```sh
sudo pacman -S --needed git base-devel jq stow
mkdir -p ~/cwd && git clone https://gitlab.com/brewcoua/othala.git ~/cwd/othala
cd ~/cwd/othala

sudo pacman -S --needed - < <(jq -r '.pacman[]' packages/base.json packages/desktop.json)
paru -S --needed ttf-rubik-vf      # the repository's only AUR package

bin/othala link                    # symlink every stow package into $HOME
bin/othala assets fetch            # wallpapers, verified against assets/wallpapers.json
bin/othala shell use astral        # install and start the desktop shell
bin/othala look use nocturne       # render every fragment, fire every reload hook
bin/othala doctor                  # confirm the result

chsh -s /bin/zsh
```

`bin/othala link` includes the `othala` package itself, which puts `othala` and `oth` on `PATH`
at `~/.local/bin`, so the `bin/` prefix is only needed for this first run.
