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
| `bat` | `cat`, and the pager for `--help` output. Themed by the theme ([`10-themes.md`](10-themes.md)) |
| `fzf` | `source <(fzf --zsh)`, guarded on a terminal — its widgets warn when there is none, as in `zsh -ic …` from a script |
| `zoxide` | `eval "$(zoxide init zsh)"`, after fzf because interactive `zi` needs it |
| `yazi` | the `y` function: runs yazi, then `cd`s to wherever it exited |
| `ripgrep` `fd` `jq` `croc` `pass` | no shell integration; they are just on PATH |
| `task` | no shell integration. the `task` module's `home/` holds its `taskrc`: data under `~/.local/share/task`, ISO dates, Monday weeks, case-insensitive search, and the theme's `dark-16` or `light-16` colours |

`y` is the only thing othala supplies for yazi. yazi itself runs on its defaults and is not a
managed package.

## GPG, and ssh through it

`20-gpg.zsh` exports `GPG_TTY`, pokes the agent with `gpg-connect-agent updatestartuptty`, and
points `SSH_AUTH_SOCK` at `gpgconf --list-dirs agent-ssh-socket`. That is the whole of it: the
agent holds the keys, `pass` holds the secrets, and othala stores none of either. A GPG key
added to `~/.gnupg/sshcontrol` is then an ssh key with no second agent involved.

## starship

Replaces tide. Two lines, sparse, with a dotted connection to a right-hand side carrying the
language versions and a 12-hour clock. Finished prompts redraw in their short form, as tide did.

Style strings name **roles**, never colours. The linked `starship.toml` ends with a fallback
`[palettes.othala]` mapping each role to a terminal colour, so the prompt is themed by the
terminal's own palette before any theme is applied. From the `# othala:palette` marker down is
what the emitter replaces: the `starship` emitter copies everything above the marker into
`~/.local/state/othala/generated/starship.toml` and appends the active theme's palette, and
`50-prompt.zsh` points `STARSHIP_CONFIG` at that file when it exists.

starship has no include mechanism, which is why the whole config is regenerated rather than a
fragment. Edit the linked file, not the generated one.

## Terminal

foot is primary, including the `--server` plus systemd socket arrangement. `foot.ini` carries
behaviour only — scrollback, key bindings, cursor, mouse — and `include=`s the generated
fragment for font and colours. foot only accepts `include=` in the top-level section, so it sits
above the first header.

An absent include file is a hard error in foot, which is why `othala link` is expected to be
followed by `othala preset use`. foot rereads on `SIGUSR1`, but colour changes only reach windows
opened afterwards, so othala fires no reload hook for it.

Notable bindings: `Control+Shift+r` starts a search, `Control+Shift+y`/`o` launch and copy URLs
(`Control+Shift+u` is foot's own unicode input, so URL mode moves one key over), and the usual
`Control+Shift+c`/`v` for the clipboard.

ghostty is a documented drop-in: only the generated fragment differs.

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

Status bar at the top, `#S` on the left. Colour arrives from the fragment sourced at the end of
the file, and the `tmux` emitter reloads it with `tmux source-file` on every running server — so a
theme switch repaints tmux immediately.

Plugins live at `~/.config/tmux/plugins` via tpm — `sensible`, `resurrect` and `continuum`, with
restore on and pane contents captured. tpm defaults to `~/.tmux/plugins`, so
`TMUX_PLUGIN_MANAGER_PATH` pins it beside the XDG config instead.

## Machine-local

`~/.config/zsh/conf.d/99-local.zsh` is sourced last and is not tracked. Anything that is true of
one machine and not the others goes there: a work proxy, a credential helper, a vendor
installer's line. If it turns out to be true of every machine, move it into a numbered file and
commit it.
