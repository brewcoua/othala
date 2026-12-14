# Shell environment

zsh, starship, tmux and the toolbelt. No oh-my-zsh, and **no plugin manager at all**: the three
plugins used are Arch packages, sourced from `/usr/share`. Nothing to update, nothing to vendor.

## Layout

```
~/.zshenv                         every zsh: login or not, interactive or not
~/.config/zsh/.zshrc              interactive setup, then sources conf.d/*.zsh
~/.config/zsh/conf.d/
    20-gpg.zsh                    GPG agent, doubling as the ssh agent
    30-node.zsh                   fnm, if installed
    40-alias.zsh                  aliases, othala cd, and the sudo wrapper
    45-tools.zsh                  eza, bat, fzf, zoxide, yazi
    50-prompt.zsh                 starship
    60-plugins.zsh                autosuggestions, syntax highlighting
    99-local.zsh                  machine-local, untracked
```

`ZDOTDIR=~/.config/zsh` is set in `~/.zshenv`, which is the only file zsh reads from `$HOME`.
Everything else lives under `$XDG_CONFIG_HOME`.

The split matters: **`~/.zshenv` carries PATH and exported environment**, so non-interactive
shells — a script, a systemd unit, `ssh host command` — get them too. `conf.d/` is
interactive-only, and nothing in it may be needed by a script.

`60-plugins.zsh` sorts last because zsh-syntax-highlighting must be sourced after everything
else that binds widgets.

## PATH

`~/.zshenv` declares `typeset -U path`, so duplicates collapse, and prepends in precedence
order — the last one prepended wins. Every block is guarded on the directory existing, so a
machine without Deno, Bun, pnpm, flyctl, cargo, opam or the Android SDK simply skips it.

`~/bin`, `~/.local/bin` and `~/.local/share/scripts` come first. `~/.local/bin` is where
`install.sh` puts `othala` and `oth`.

## Install from the repositories, never from a vendor script

`curl | sh` installers — rustup, bun, deno, nvm and friends — append their own lines to whatever
rc file they find. Those files are symlinks into this repository, so an append edits tracked
content.

Three things keep that from happening, in order:

1. every tool in a module's `install` recipe comes from `pacman`, so the installers are never run;
2. `ZDOTDIR` means a naive append to `~/.zshrc` produces a stray file zsh does not read;
3. `othala doctor` reports both a stray `~/.zshrc` and any uncommitted change under `modules/`.

When a vendor installer is genuinely unavoidable, pass its opt-out (`rustup-init
--no-modify-path`, `fnm install --skip-shell`) and put the line it wanted into
`~/.config/zsh/conf.d/99-local.zsh`, which is machine-local and outside the repository.

`~/.zshenv` sources `~/.cargo/env` itself for exactly this reason: rustup then has nothing to
gain by editing a shell file.

## History and completion

History lives at `$XDG_STATE_HOME/zsh/history`, 50 000 lines, shared between sessions,
deduplicated, with a leading space keeping a command out of it. The completion dump is cached
under `$XDG_CACHE_HOME/zsh` so `compinit` does not rebuild it every start. Key bindings are
emacs — `bindkey -e` — regardless of `$EDITOR`.

## Aliases

These were fish abbreviations. zsh expands nothing inline, so the short form is what lands in
history.

| Alias | Runs |
|---|---|
| `g` | `git` |
| `gs` | `git s` |
| `gnp` | `git --no-pager` |
| `pnpx` | `pnpm exec` |
| `ls` `ll` `la` `lt` | `eza`, `eza -l --git`, `eza -la --git`, `eza --tree --level=2` |
| `cat` | `bat --paging=never` |

`othala cd` goes to the repository checkout, `$(othala root)`. It is a function in
`40-alias.zsh`, as is `oth` beside it, because a program cannot change the directory of the shell
that ran it; every other subcommand passes straight through to the binary.

`sudo` is a function rather than an alias, so that `sudo tool` finds a tool installed under
`$HOME` even though sudo's `secure_path` leaves `~/.local/bin` out. It only looks up the command's
own name in your `PATH`, only when `/usr/local/sbin`, `/usr/local/bin` and `/usr/bin` do not
already have it, and never when `sudo` is given options. Root never gets your `PATH`, so a program
dropped into `~/.local/bin` cannot shadow `pacman` and be run as root. With options, spell the
path out: `sudo -u alice ~/.local/bin/tool`.

## Toolbelt

Every block in `45-tools.zsh` is guarded on the command existing, so a machine missing one still
gets a working shell.

| Tool | Integration |
|---|---|
| `eza` | the `ls` family above |
| `bat` | `cat`, and the pager for `--help` output. Choose a palette with `BAT_THEME` |
| `fzf` | `source <(fzf --zsh)`, guarded on a terminal — its widgets warn when there is none, as in `zsh -ic …` from a script |
| `zoxide` | `eval "$(zoxide init zsh)"`, after fzf because interactive `zi` needs it |
| `yazi` | the `y` function: runs yazi, then `cd`s to wherever it exited |
| `ripgrep` `fd` `jq` `croc` `pass` | no shell integration; they are just on PATH |
| `task` | `taskrc` sets data under `~/.local/share/task`, ISO dates, Monday weeks and case-insensitive search. Taskwarrior draws with its built-in colours |

`y` is the only thing othala supplies for yazi. yazi itself runs on its defaults and is not a
managed package.

## GPG, and ssh through it

`20-gpg.zsh` exports `GPG_TTY`, pokes the agent with `gpg-connect-agent updatestartuptty`, and
points `SSH_AUTH_SOCK` at `gpgconf --list-dirs agent-ssh-socket`. The `gpg` module pairs that with
`~/.config/environment.d/20-gpg.conf` for Plasma and systemd user services, plus the hardened
`~/.gnupg/` and YubiKey configuration — see [`25-gpg.md`](25-gpg.md). Secrets live in `pass` backed
by GPG; othala stores none of them.

## starship

Replaces tide. Two lines, sparse, with a dotted connection to a right-hand side carrying the
language versions and a 12-hour clock. Finished prompts redraw in their short form, as tide did.

The linked `starship.toml` maps named styles to terminal colours in `[palettes.othala]`.
Starship loads it from `$XDG_CONFIG_HOME`, which defaults to `~/.config`. To keep a previous
palette, copy the complete `starship.toml` from `$XDG_STATE_HOME/othala/generated/` to a local
file and point `STARSHIP_CONFIG` there in `~/.zshenv`. For a shell that inherited the previous
generated path, run `unset STARSHIP_CONFIG` to switch to the default path.

## Terminal

foot is primary, including the `--server` plus systemd socket arrangement. `foot.ini` holds
the font, scrollback, key bindings and Daybreak's light palette. The dark palette, and which
of the two a new window starts on, come from `~/.local/state/othala/theme/foot.ini`, which the
`theme` module points at the Plasma colour scheme (see its README). To reuse an older palette,
copy the previous `foot.ini` fragment from `~/.local/state/othala/generated/` to
`~/.config/foot/appearance.ini` and create a personal config such as
`~/.config/foot/local.ini` with these lines:

```ini
include=~/.config/foot/foot.ini
include=~/.config/foot/appearance.ini
```

Run `foot --check-config --config ~/.config/foot/local.ini` to check it, then use
`foot --config ~/.config/foot/local.ini` for that palette.

Notable bindings: `Control+Shift+r` starts a search, `Control+Shift+y`/`o` launch and copy URLs
(`Control+Shift+u` is foot's own unicode input, so URL mode moves one key over), and the usual
`Control+Shift+c`/`v` for the clipboard.

## tmux

`C-a` prefix, vi mode keys, mouse on, 1-indexed windows that renumber, 50 000 lines of history,
`set-clipboard on` so a copy leaves the pane over OSC 52. `escape-time 10`, because escape read
as a meta prefix makes Neovim's mode switches lag.

| Bind | Action |
|---|---|
| `prefix \|` / `prefix -` | Split horizontally / vertically, in the current pane's directory |
| `prefix c` | New window, same directory |
| `prefix h/j/k/l` | Select the pane that way |
| `prefix H/J/K/L` | Resize by 5, repeatable |
| `prefix r` | Reload the configuration |
| `v` / `C-v` / `y` in copy mode | Begin selection, rectangle toggle, copy and cancel |

The status bar sits at the top and uses the terminal's palette. For custom colours, save
tmux style commands in `~/.config/tmux/appearance.conf` and reload with `prefix r`. An upgraded
home uses `~/.local/state/othala/generated/tmux.conf` when there is no app-local override.
An empty `appearance.conf` selects the shipped palette.

Plugins live at `~/.config/tmux/plugins` via tpm — `sensible`, `resurrect` and `continuum`, with
restore on and pane contents captured. tpm defaults to `~/.tmux/plugins`, so
`TMUX_PLUGIN_MANAGER_PATH` pins it beside the XDG config instead.

## Machine-local

`~/.config/zsh/conf.d/99-local.zsh` is sourced last and is not tracked. Anything that is true of
one machine and not the others goes there: a work proxy, a credential helper, a vendor
installer's line. If it turns out to be true of every machine, move it into a numbered file and
commit it.
