# Troubleshooting

Failure modes that have actually happened, or that the design makes possible, each with the symptom
first. Most of them are one command away from fixed; the value here is knowing *which* command,
because several of these symptoms look nothing like their cause.

Start with:

```sh
othala doctor
```

It checks dependencies, links, fragments, assets, the shell backend and the root-owned files, exits
non-zero on a real problem, and its warnings are things that are not yet wrong. If it is clean and
something is still broken, the symptom is below.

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

Two causes account for nearly all of it. **`uwsm` or `hyprland` is not installed** — the command in
`/etc/greetd/config.toml` is `uwsm start -- hyprland.desktop`, and either half missing fails the
same way; `othala sync pkg desktop` installs both. **The session entry moved**: the command names
`hyprland.desktop`, the plain entry, deliberately. Pointing it at `hyprland-uwsm.desktop` — which
Hyprland also ships — asks uwsm to start uwsm, and the session dies immediately.

To get in while fixing it, `Ctrl+Alt+F2` reaches a getty; greetd only takes tty1.

### The greeter is fine but does not follow the look

That is correct, and not fixable by design. greetd runs as root before any user session exists, so
it has no access to `~/.local/state/othala/look.json`, nothing to include a fragment from, and no
process to reload when a look changes. `system/etc/greetd/config.toml` is hand-written and contains
no colour at all ([SPECS.md](../SPECS.md) §2.4). tuigreet's own flags — `--time`, `--asterisks`,
`--remember` — are the whole of its appearance, and they live in that file.

### `/etc/greetd/config.toml.pacnew` appeared after an update

Expected. othala owns a file the `greetd` package also ships, so pacman writes its new default
beside yours instead of over it. Compare, take anything worth taking **into the repository** rather
than into `/etc`, and copy it out again:

```sh
pacdiff                          # or: diff /etc/greetd/config.toml{,.pacnew}
$EDITOR ~/cwd/othala/system/etc/greetd/config.toml
othala system
```

Editing `/etc/greetd/config.toml` directly works until the next `othala system`, which backs the
edit up to `~/.local/state/othala/backup/<timestamp>/` and replaces it with the repository's copy.
Nothing is lost, but the change does not survive, which is the point of tracking it.

## Linking

### A terminal will not start after `othala link`

`foot` exits immediately, or reports a missing file.

`foot.ini` ends with `include=~/.local/state/othala/generated/foot.ini`, and **an absent include is
a hard error in foot** — not a warning, not a fallback. Linking configs does not generate
fragments, so `othala link` on a fresh machine leaves every hybrid config pointing at a file that
does not exist yet.

```sh
othala look use nocturne
```

`othala link` is always expected to be followed by applying a look. The same applies to tmux,
starship, Hyprland and Neovim — they degrade more gracefully, but they are equally unconfigured.

### `othala link` says a path is occupied

A pre-existing, non-symlink file is in the way. `othala link` handles this itself: it moves the
file to `~/.local/state/othala/backup/<timestamp>/` and then links cleanly. If it reported the
conflict instead of resolving it, the path is something else — a symlink pointing somewhere other
than the repository, usually left by another dotfile manager.

Inspect and remove it by hand:

```sh
ls -l ~/.config/foot/foot.ini
rm ~/.config/foot/foot.ini
othala link foot
```

**Never fix this with `stow --adopt`.** `--adopt` resolves a conflict by moving your existing file
*into the repository*, overwriting the tracked version with whatever was on disk. It is silent, it
is a commit away from permanent, and it is the exact opposite of what a conflict should do. othala
never passes it.

### A whole directory became a symlink into the repository

`~/.config/hypr` is a link to `~/cwd/othala/stow/hypr/.config/hypr`, and files written by
applications are landing inside the checkout — `git status` shows files you never created.

This is stow **folding**: when the target directory does not exist, stow links the directory
instead of its contents. othala always passes `--no-folding` for this reason, so this can only
happen if stow was run by hand without it.

```sh
rm ~/.config/hypr          # the link, not the directory it points at — check with ls -l first
git -C ~/cwd/othala status # rescue anything that was written into the repo
othala link hypr
```

Verify with `ls -l ~/.config/` that the entry is a real directory afterwards.

### Files under `stow/` have changes I did not make

Every tracked config in `$HOME` is a symlink into the checkout, so anything that *appends* to a
config file edits tracked content. The usual culprits are vendor installers: `rustup`, `bun`,
`deno`, `nvm`, and every `curl … | sh` that helpfully adds a line to your shell rc.

```sh
git -C ~/cwd/othala diff -- stow    # see what was added
git -C ~/cwd/othala checkout -- stow # discard it
```

Anything worth keeping goes in `~/.config/zsh/conf.d/99-local.zsh`, which is untracked and exists
for this. `ZDOTDIR` points zsh at `~/.config/zsh`, so most installers now write a stray `~/.zshrc`
that zsh never reads — `othala doctor` warns about it, and deleting it is correct.

### `oth` does not work

`bin/oth` is a symlink to `bin/othala`. If it broke, `othala doctor` reports it as a problem. Fix:

```sh
ln -sf othala ~/cwd/othala/bin/oth
```

## Looks

### A look switch changed nothing visible

Check what is actually applied:

```sh
othala look show
```

If the state is right and the screen is wrong, a reload hook did not fire. Emitters are
individually runnable, and running one by hand shows the error the switch swallowed:

```sh
emit/hypr.sh output    # the paths it owns, one per line
emit/hypr.sh emit      # write them from the current state
emit/hypr.sh reload    # fire the reload hook on its own
```

If the state is *also* wrong, an override is winning. `othala look set` writes into `local.toml`
and those overrides outlive the look they were set under, which is the intended behaviour and the
most common surprise:

```sh
othala look unset --all
othala look use <name>
```

### One application kept its old colours

Expected for some, by design. The per-application table in [11-switcher.md](11-switcher.md) says
where each one lands; the ones that are not immediate:

| Application | When the look arrives |
|---|---|
| LibreWolf | next browser start — `userChrome.css` is parsed once per window and cannot be reloaded |
| foot | next window — existing windows keep the colours they opened with |
| starship | next prompt |
| btop, bat | next start |
| Qt applications | next start |

If it is *not* in that table and it did not change, the emitter failed. Run it by hand as above.

### `matugen` is not installed

Looks with `match_wallpaper` cannot resolve their colours. `othala doctor` warns when any look
needs it and it is absent. It is in `extra`, and in `packages/desktop.json`:

```sh
sudo pacman -S matugen
```

Looks that name a curated scheme are unaffected.

### A look switch fails on LibreWolf

`emit/librewolf.sh` writes one `userChrome.css` per profile in `~/.librewolf/profiles.ini`.
`profiles.ini` outlives the directories it names, so a profile deleted by hand leaves an entry
pointing at nothing. The emitter skips profiles that do not exist on disk, which is the fix for
this class of failure — if it still fails, the profile exists but `chrome/` is not writable.

A machine where LibreWolf has never run has no `profiles.ini` at all, and the emitter writes
nothing. That is silence, not an error: the first launch creates the profile, then

```sh
othala look reapply
```

fills it in.

### btop lost its colours after I closed it

btop **rewrites `btop.conf` on exit**, from its in-memory state. This is why btop is in the
*generated* category rather than being stowed: a tracked, symlinked `btop.conf` would be
overwritten by btop itself, turning a normal quit into an edit of the repository.

```sh
othala look reapply
```

If it keeps happening, something is stowing a btop package that should not exist —
`.ci/check-categories.sh` fails the commit that would introduce it.

### A font renders as boxes or the wrong family

The look names a font the machine does not have. `othala doctor` warns per family, with the package
to install:

```sh
othala assets verify   # every family in assets/fonts.json, via fc-list
fc-list | grep -i rubik
```

Bootstrap installs the union of every look's fonts precisely so no look can render with fallback
glyphs. A missing one means the package list and the font manifest have drifted apart.

### A wallpaper is missing or corrupt

```sh
othala assets verify   # hashes everything against assets/wallpapers.json
othala assets fetch    # downloads what is missing
```

**A checksum mismatch is a hard failure, and `fetch` will not overwrite the file.** The two
explanations need different fixes — a corrupt download, or a manifest entry whose upstream file has
changed — and silently re-downloading hides both. Delete the file deliberately, then fetch. If the
fresh download also mismatches, the manifest entry is wrong, not the file.

### Neovim is in default colours

Either the generated Lua file is absent, or a plugin overwrote the highlights.

```vim
:OthalaLook
```

If it warns that there is no generated look, run `othala look reapply`. If it works, the look was
applied after Neovim started and nothing told Neovim — the reload hook uses `--remote-expr`, which
only reaches instances listening on a socket.

A single window in default colours while others are fine means a plugin set highlights lazily and
won the race. `lua/look.lua` re-applies on the `ColorScheme` event for exactly this, so report it as
a bug in the config rather than working around it.

## Hyprland

### Keybinds do nothing after installing a shell backend

`hyprland.lua` defines the `othala` command table, then loads `hypr-shell.lua`, then `conf.d/`. The
order is load-bearing: **`hl.bind` captures the command at registration time**, so a backend's
fragment must be in place before `conf.d/40-binds.lua` runs. A bind registered against an empty
string stays bound to nothing.

```sh
othala shell use astral   # rewrites the fragment
hyprctl reload
```

Some keys have no default and are bound only when a backend fills them in — there is no standalone
session menu or notification centre — so `Super+Escape` doing nothing without a shell is correct.

### Hyprland starts with no bar, launcher or notifications

`hypr-shell.lua` is missing. `othala doctor` reports it as a problem.

```sh
othala shell use astral
```

`hyprland.lua` wraps the require in `pcall`, so an absent fragment is a no-op rather than a failed
session — Hyprland comes up bare instead of not at all. That is deliberate: a broken shell must
never cost you the ability to open a terminal and fix it.

### The look does not reach Hyprland

`hypr-look.lua` is loaded **last**, after `conf.d/` and after `local.lua`, so it wins. If colours
are stock, the file is missing:

```sh
othala look reapply
hyprctl reload
```

### Monitors are wrong after a reset

Monitor layout lives in `~/.config/hypr/local.lua`, which is **untracked** — a monitor arrangement
is true of a desk, not of a repository, so othala never writes it. Recreate it with `hl.monitor()`
calls; [20-hyprland.md](20-hyprland.md) has examples.

### A Lua error in one config file

Each `require()` runs in its own scope, so a mistake in one `conf.d` file does not take the session
down with it. Check the log:

```sh
hyprctl monitors                                          # is Hyprland even responding
grep -i error "$XDG_RUNTIME_DIR/hypr/$HYPRLAND_INSTANCE_SIGNATURE/hyprland.log"
```

## Shell backend

### Notifications go nowhere

Two notification daemons are running. They cannot both own the D-Bus name, the loser never receives
anything, and neither reports the problem. `othala doctor` treats this as an error:

```sh
pkill mako
systemctl --user disable --now mako.service
```

A backend declares what it replaces in `profile.json`; `doctor` checks each of those names against
the process list.

### The bar is gone but Hyprland is fine

```sh
othala shell restart
othala shell show     # what the backend declares
```

For `astral`, the quickest way to see a QML error is to stop the daemon and start it in the
foreground, where they land on the terminal:

```sh
qs kill -c astral
qs -c astral
```

`profile.json` starts it with `-d -n` (daemonised, no new instance), so errors normally go to
Quickshell's own log rather than anywhere you are looking.

QML is read at start, so an edit to a component needs a restart — a repaint driven by `look.json`
will not pick it up.

### The switcher opens empty

The catalogue has not been built, or every entry in it is marked broken:

```sh
othala look index
```

It writes the catalogue the switcher reads and regenerates thumbnails into
`~/.cache/othala/thumbs/`, keyed by wallpaper path, mtime and size. Entries whose wallpaper has no
local file are marked `broken` rather than omitted, so the switcher can say *why* a look is not
selectable instead of silently hiding it.

### Switching backends left something behind

It should not: `stow -D` removes exactly the links it created, which is the whole reason stow is the
symlink layer rather than a hand-rolled loop.

```sh
othala doctor          # reports links belonging to a backend that is not active
othala shell use <name>
```

If a *process* survived, the old backend's `stop` command in `profile.json` is wrong. Kill it by
hand and fix the profile.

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

`sudo` is a shell function that preserves `PATH`, because the default `secure_path` drops
`~/.local/bin`. A shell function is not visible to anything but an interactive zsh, so this works in
a terminal and fails in a script. In a script, use the full path.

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

### `qmllint` is skipped

It needs Qt 6's `qmllint`, from `qt6-declarative`. Without it the hook skips rather than failing, so
a QML error can reach a commit locally and fail in CI, where the container installs it.

```sh
sudo pacman -S qt6-declarative
```

### `.ci/render-looks.sh` fails

It renders every emitter against every look, and fails on a missing role, a fragment that does not
parse, or a wallpaper whose manifest entry has no local file. The output names the emitter and the
look. Reproduce one directly:

```sh
emit/<app>.sh emit /path/to/a/resolved/look.json
```

Every emitter takes an optional state file — `emit` and `reload` both accept one, defaulting to
`~/.local/state/othala/look.json`. That argument is how `render-looks.sh` renders a look without
applying it, and it is how you reproduce a CI failure locally without changing the look you are
looking at.

A missing role means a scheme is incomplete: every scheme must supply the full role vocabulary from
[10-looks.md](10-looks.md). This check exists so a broken emitter cannot reach a commit. CI skips
looks that derive their colours from a wallpaper, because the wallpaper collection is not tracked
and the container therefore has no image to derive them from.

## Last resort

Nothing in othala is stateful in a way that resists being rebuilt. In escalating order:

```sh
othala look reapply                       # regenerate every fragment
rm -rf ~/.local/state/othala/generated    # then reapply: proves every emitter runs
othala link                               # relink everything
othala shell use astral                   # reinstall the backend
```

If the checkout itself is suspect, `git status` then `git checkout -- .`, remembering that a dirty
`stow/` may be someone else's installer rather than your own work. And if a machine is beyond
saving, that is what [00-arch-install.md](00-arch-install.md) is for — the whole point of the
repository is that a reset costs an afternoon, not a weekend.
