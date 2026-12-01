# Migration

From the previous setup — **Fedora + Sway + fish, managed by chezmoi** — to othala's
**Arch + Hyprland + zsh, managed by git and the othala CLI**. Four migrations happened at once, and this
document is the mapping table for each, plus what was dropped and why.

It is written for the person doing the migration once, and kept afterwards because "what was that
called before?" is a question that keeps coming back.

The old repository was `~/.local/share/chezmoi`, and it is worth keeping around read-only until
everything below has been checked off. Nothing in othala reads it.

## The four moves

| | Before | After |
|---|---|---|
| Distribution | Fedora | Arch Linux |
| Compositor | Sway | Hyprland |
| Shell | fish + tide + fisher | zsh + starship |
| Dotfile manager | chezmoi (templates, `apply`) | git + `othala` (a stow-style symlink layer over modules, themes, provisioning) |

They are independent in principle and were done together in practice, because each one's
replacement made the next easier: pacman made Hyprland current, Hyprland's Lua configuration made
the theme engine possible, and dropping templates made the shell's `conf.d` layout a straight port.

## chezmoi → othala

The largest conceptual change: **chezmoi rendered files, othala links them.**

chezmoi kept a source tree of templates and *rendered* them into `$HOME` on `chezmoi apply`. The
file in `$HOME` was a copy, so editing it was pointless — you edited the source and re-applied.
othala symlinks the tracked file into place, so the file in `$HOME` **is** the file in the
repository. Editing either is editing both, and there is no apply step for hand-written config.

That trade is deliberate, and it has one real cost, covered in
[90-maintenance.md](90-maintenance.md): anything that appends to a config file — every vendor
`curl … | sh` installer — now edits tracked content. `othala doctor` watches for it.

What replaced what:

| chezmoi | othala |
|---|---|
| `~/.local/share/chezmoi` | `~/.local/share/othala/config` — a plain git checkout, not a state store you drive through subcommands |
| `home/dot_config/foo` | `modules/<layer>/foo/home/.config/foo` — real filenames, no `dot_` or `private_` prefixes |
| `*.tmpl` with Go templates | hand-written file + generated fragment it includes ([02-stow.md](02-stow.md)) |
| `.chezmoidata/20-themes.yaml` | `presets/<name>/preset.json` + `schemes/<name>.json` |
| `.chezmoitemplates/theme_resolver.json.tmpl` | the theme engine in `cli/src/theme/`, resolving into `~/.local/state/othala/theme.json` |
| `.chezmoitemplates/common.tmpl` | the CLI's logging: the same `info:`/`warn:`/`error:` lines, coloured on a terminal |
| `.chezmoidata/10-packages.yaml` | each module's `install` recipe in `module.json` |
| `.chezmoi.yaml.tmpl` machine facts | `~/.config/othala/local.toml`, untracked |
| `run_once_*` scripts | `othala bootstrap` and `othala setup` steps ([01-bootstrap.md](01-bootstrap.md)) |
| `run_onchange_*` scripts | emitters (a module's `emit/<app>/`, templates) and `othala sync` |
| `chezmoi apply` | `othala link` for files, `othala preset use` for appearance |
| `chezmoi diff` | `git diff` in the checkout, plus `othala diff` |
| `chezmoi edit <file>` | just edit the file; it is a symlink |
| `chezmoi cd` | `cd ~/.local/share/othala/config` |


**The theme model survived almost intact.** chezmoi's palette → semantic roles → per-app mapping
was the best idea in the old repository, and othala keeps the indirection while widening the scope:
a theme now carries wallpaper, shape, layout and fonts as well as colours, and the resolver writes
one state file that both the shell and the CLI read. The role names were renamed along Material 3
lines specifically so matugen output drops in unchanged.

### Decommissioning chezmoi

Only once the new setup is running, on every machine:

```sh
chezmoi forget --all      # stop managing the files; it does not delete them
sudo dnf remove chezmoi   # or pacman -R, depending on where you are standing
```

Keep `~/.local/share/chezmoi` until you are sure nothing is left to salvage. It is also the only
copy of the old Fedora-specific scripts, should you ever want to read one again.

## fish → zsh

Abbreviations became aliases, universal variables became files, and the plugin manager went away.

| fish | zsh |
|---|---|
| `~/.config/fish/config.fish` | `~/.zshenv` (environment) + `~/.config/zsh/.zshrc` (interactive) |
| `conf.d/10-paths.fish` | `~/.zshenv` — PATH must apply to non-interactive shells too |
| `conf.d/20-gpg.fish` | `conf.d/20-gpg.zsh` |
| `conf.d/30-fnm.fish` | `conf.d/30-node.zsh` |
| `conf.d/40-abbr.fish` | `conf.d/40-alias.zsh` |
| `conf.d/45-tools.fish` | `conf.d/45-tools.zsh` |
| `conf.d/50-tide-init.fish` | `conf.d/50-prompt.zsh` — starship |
| `functions/sudo.fish` | a `sudo` function in `conf.d/40-alias.zsh` |
| fisher + `fish_plugins` | `conf.d/60-plugins.zsh`, sourcing pacman packages |
| `fish_variables` (binary, mutable) | nothing — every setting is a tracked file |
| tide | starship, configured by `~/.config/starship.toml` + a generated palette |

`ZDOTDIR=~/.config/zsh` is set in `~/.zshenv`, which is the only file zsh reads from `$HOME`. That
keeps the shell's configuration in one XDG directory, the way fish always did, and has the useful
side effect of making installer-written `~/.zshrc` files inert
([21-shell-env.md](21-shell-env.md)).

**Abbreviations do not exist in zsh.** fish's `abbr` expanded in place as you typed, which is
genuinely nicer; the four that were in use — `g`, `gs`, `gnp`, `pnpx` — became plain aliases. The
difference shows up when you want to edit the expansion before running it: you now cannot. It was
not worth a plugin.

Syntax differences that bite when porting a snippet:

| fish | zsh |
|---|---|
| `set -x VAR value` | `export VAR=value` |
| `set -U` (universal, persisted) | no equivalent; put it in a file |
| `$status` | `$?` |
| `and` / `or` / `not` | `&&` / `\|\|` / `!` |
| `if test -d $d` | `if [ -d "$d" ]` — and quote it, zsh does not split on spaces but `[` still cares |
| `string split`, `string match` | parameter expansion, `${var%%…}`, `[[ =~ ]]` |
| `function f; …; end` | `f() { … }` |
| `$PATH` is a real list | `path` is the array, `PATH` the colon-joined string; `typeset -U path` de-duplicates |

### Changing the login shell

`chsh` is the last step of bootstrap, deliberately: a broken shell configuration should not be able
to lock you out of a machine you are still provisioning.

```sh
chsh -s /bin/zsh
```

Log out and back in. Keep fish installed until the new shell has survived a few days of real use;
removing it is cleanup, not migration.

## Sway → Hyprland

Both are tiling Wayland compositors with an i3-shaped keymap, so most binds carried over unchanged.
What changed is the configuration *language* — Hyprland configures in Lua as of 0.56, which is why
`conf.d/` here holds `.lua` files rather than `.conf` fragments — and the loss of i3's explicit
container tree.

Binds that are **identical**: `Super+Shift+Return` terminal, `Super+Return` launcher, `Super+q`
close, `Super+Shift+c` reload, `Super+h/j/k/l` focus, `Super+Shift+h/j/k/l` move, `Super+1`…`0`
workspaces with Shift to move, `Super+Tab` / `Super+Shift+Tab` next and previous workspace,
`Super+f` fullscreen, `Super+Shift+space` float, `Super+e` toggle split, `Super+t` /
`Super+Shift+t` scratchpad, `Super+r` resize mode at 40 px a step, `Super+n` screenshot.

Binds that **moved or changed meaning**:

| Sway | Hyprland | Note |
|---|---|---|
| `$mod+w` tabbed, `$mod+Shift+w` stacking | `Super+w` toggle group | Hyprland has groups, not layout modes; `Super+[` / `Super+]` cycle within one |
| `$mod+b` / `$mod+v` split horizontal / vertical | — | the dwindle layout splits along the longer edge; `Super+e` toggles the direction |
| `$mod+a` focus parent | — | no container tree to walk up |
| `$mod+space` focus mode toggle | `Super+space` cycle next window | the nearest equivalent |
| `$mod+x` nwg-bar session menu | `Super+Shift+e` | the shell backend's session menu, or a direct exit without one |
| `$mod+Shift+e` swaynag exit prompt | `Super+Shift+e` | same key, and the confirmation now comes from the session menu |
| swaylock, bound in `$lock` | `Super+Escape` → hyprlock | |
| — | `Super+o` | new: the Settings app, ᛟ for othala |
| — | `Super+p`, `Super+c` | new: pseudotile, centre window |

Binds that were **dropped**, each replaced by something outside the compositor:

| Sway | Why |
|---|---|
| `$mod+i` rofimoji | rofi is gone; emoji through the launcher |
| `$mod+g` copyq | clipboard history belongs to the shell backend, not a bind |
| `$mod+p` kpmenu over `~/Sync/Pass/*.kdbx` | `pass` + GPG replaced KeePass; the key is now pseudotile |
| `$mod+Shift+s` sticky | a window rule, not a keystroke |

Configuration structure:

| Sway | othala |
|---|---|
| `~/.config/sway/config` + `config.d/*.conf` | `~/.config/hypr/hyprland.lua` + `conf.d/*.lua` |
| `config.d/45-input` | `conf.d/30-input.lua` |
| `config.d/50-rules-*` (one file per app) | `conf.d/50-rules.lua`, one table |
| `config.d/60-bindings-{media,volume,brightness,screenshot}` | folded into `conf.d/40-binds.lua` |
| `config.d/90-bar.conf` → waybar | `hypr-shell.lua`, generated by `othala shell use` |
| `config.d/97-laptop.conf` | `~/.config/hypr/local.lua`, untracked |
| `config.d/90-swayidle.conf` | hypridle |
| swaylock invocation with 9 colour flags | hyprlock, fully generated from the theme |

That last row is the migration in miniature. The old lock screen's colours were nine hard-coded hex
values inside a keybind; now they come from the active theme, and switching a theme restyles the lock
screen along with everything else.

The bar deserves a note: waybar was Sway's bar and is not used here. Plasma's panels replace it
(see the 2026-11-26 entry below).

## Fedora → Arch

Mostly mechanical. `dnf` became `pacman`, and a handful of things that needed workarounds on Fedora
stopped needing them.

| Fedora | Arch |
|---|---|
| `dnf install` | `pacman -S --needed` |
| COPR repositories | the AUR, via `paru` — and preferably not: prefer `core`/`extra` |
| Flatpak for the awkward applications | native packages; Flatpak provisioning was dropped entirely |
| RPM Fusion for codecs | `extra` |
| `~/.local/share/chezmoi` scripts installing Helium and Zen from tarballs, with systemd timers to update them | the AUR packages both; the scripts and timers are gone |
| LibreWolf from its own repository | `extra/librewolf`, a standard package |
| a GRUB entry per installed kernel, three kept (`dnf`'s `installonly_limit`) | pacman keeps one kernel per package, so this is `linux` + `linux-lts` plus a snapshot submenu ([90-maintenance.md](90-maintenance.md)) |

**Prefer the official repositories.** othala's package lists flag each AUR package with `"aur": true`, and
the AUR entries are meant to stay few — none at the time of writing. Verify before adding an
AUR entry: `https://archlinux.org/packages/search/json/?name=<pkg>`. An official package updates
with the system and cannot break a bootstrap because an AUR build stopped compiling.

## Everything dropped, in one list

With the reason, because "why did we stop using that?" is the other question that comes back:

- **chezmoi** — templates plus an apply step, replaced by symlinks plus a theme engine. Rendering
  every file to change a colour was solving the wrong problem.
- **fish, tide, fisher** — replaced by zsh and starship. fish is the nicer interactive shell; zsh
  being POSIX-adjacent means a snippet from the internet runs, and starship is one static binary
  instead of a plugin manager.
- **Sway, swaylock, swayidle, the nwg-\* tools** — replaced by Hyprland, hyprlock and hypridle.
- **waybar as the default bar** — replaced by `astral`.
- **rofi** (and rofimoji, and the rofi-driven password menu) — replaced by fuzzel, and by the
  backend's own launcher when one is installed.
- **KDE and GNOME default-setting scripts** — the old repository set default terminal, browser and
  desktop appearance through desktop-environment tooling. Those are XDG settings and GTK/Qt
  fragments now, written by emitters.
- **Flatpak provisioning** — everything needed is packaged natively.
- **Helium and Zen portable-upgrade scripts with systemd timers** — the AUR packages both browsers.
- **KeePass / kpmenu / `~/Sync/Pass/*.kdbx`** — replaced by `pass` backed by GPG. Secrets live
  outside the repository, and the repository commits none, ever.

## After the migration

Check the new machine end to end:

```sh
othala doctor
othala assets verify
```

Then read [90-maintenance.md](90-maintenance.md) for the upkeep loop, and keep the old chezmoi
checkout around for a month. Migrations are never quite finished the first time, and the thing you
will miss is always a two-line function you forgot was there.

## 2026-12-01: Presets and the theme engine to Plasma Global Themes

Othala no longer has an appearance engine. Plasma owns the desktop's look through four Global
Themes (Aurora, Daybreak, Ember, Nocturne), and each application's linked config carries its own
colours and fonts. This needs a CLI that reads config schema 9.

| Before | After |
|---|---|
| `othala preset use <name>` | System Settings → Global Theme; **Choose what to apply**: Colors alone keeps your panels, Desktop layout replaces them with Othala's ([20-plasma.md](20-plasma.md)) |
| `othala theme set`, `theme unset`, `theme wallpaper`, `theme reapply`, `theme index`, `theme check` | none; the desktop's wallpaper settings change the wallpaper |
| `othala scheme set`, `scheme copy`, `preset save`, `preset rm` | none |
| `othala emit <app>` and the per-application emitters (`emit/<app>/`, `emit` in `module.json`) | the application's own linked config under the module's `home/` |
| the `kde` emitter: `Othala.colors`, fonts and cursor merged into `kdeglobals` and `kcminputrc` | the Global Themes' colour schemes, installed by `othala setup --only themes` |
| `othala-update.desktop` and `othala-preset-<name>.desktop`, generated | `othala-update.desktop`, a static file linked from the `plasma` module; the preset launchers are removed |
| `othala display primary` re-applied wallpapers | it only sets the primary output |
| `othala diff` and `doctor`: generated files and theme drift | `diff` shows pending links and merges; `doctor` has no theme section, and keeps its assets section (wallpapers and fonts) |
| `othala setup --preset`, `OTHALA_PRESET`, the `preset` setup step | none; the `themes` step installs the Global Themes |
| config schema 8 | config schema 9 |

To upgrade:

1. Run `othala self update`. A schema 8 CLI refuses a schema 9 checkout and says so. Then run
   `othala repo pull`: a schema 9 CLI refuses a schema 8 checkout and says that.
2. Run `othala update`, or `othala link` and `othala setup --only themes`. The first `othala link`
   finds the old generated `~/.local/share/applications/othala-update.desktop` as a regular
   file, backs it up under `~/.local/state/othala/backup/<timestamp>/` and links the new one. The
   themes step installs the Global Themes and removes each old `othala-preset-<name>.desktop`
   whose content is still exactly what Othala generated, in one transaction, so
   `othala txn rollback` restores them.
3. Pick a theme in System Settings → Global Theme.

`othala history` and `othala txn show` still show a journal that holds `reload` entries; a
rollback or `othala heal` treats them as irreversible, with nothing to undo.

Left on disk as your data, and no longer read:

- `~/.local/state/othala/theme.json`, `themes.json` and `generated/*`; tmux and Neovim still read
  their old fragment as a fallback, and each module's README says what to do about the others
- the `preset` key and the `[overrides]` tables of `~/.config/othala/local.toml`
- `~/.config/othala/presets/` and `~/.config/othala/schemes/`
- `~/.cache/othala/thumbs/`

Delete them when you no longer want them.

## 2026-11-26: Hyprland and the shell to Plasma

Hyprland, the `astral` shell and its Settings app are gone. KDE Plasma is the only desktop. This
needs othala 0.21.0 or later (schema 8).

| Before | After |
|---|---|
| `modules/desktop/hyprland`, `~/.config/hypr` | the `plasma` module, with KDE's own config files merged by `othala link` ([20-plasma.md](20-plasma.md)) |
| `modules/desktop/shell`, `othala shell use`, `OTHALA_SHELL_ROOT` | none: the panels come from the `dev.othala.desktop` look-and-feel package, applied by `othala setup --only layout` |
| the Settings app | `othala preset use`, `othala theme set` and `othala scheme set`, and System Settings |
| `hypr`, `hyprpaper`, `hyprlock`, `mako`, `fuzzel`, `gtk` and `qt` emitters | the `kde` emitter, and kde-gtk-config for GTK |
| `~/.config/hypr/local.lua` for monitors | System Settings |
| `[input]` and `[idle]` in `local.toml` | System Settings; othala warns about the keys and ignores them |
| Rubik (AUR `ttf-rubik-vf`) as `fonts.ui` | Inter (`inter-font`, from `extra`) |
| `match_wallpaper` and matugen | removed: `aurora` keeps the `nocturne-dark` scheme |
| `wallpaper_mode = "stretch"` | removed: `duplicate` and `split` remain |
| the `uwsm start -- hyprland.desktop` greeter command | `startplasma-wayland` |

To clean a machine that ran the old setup, remove what nothing manages any more. `othala sync pkg`
never removes packages, so review the list before you run any `pacman -Rns`.

```sh
rm -rf ~/.config/hypr ~/.config/quickshell
rm -f ~/.config/othala/astral.json
rm -rf ~/.local/share/othala/shell
```

Run `othala doctor` afterwards. The state files the
shell wrote under `~/.local/state/othala/` (`astral.json`, `clipboard.json`, `capture.json`) are
unused and safe to delete.
