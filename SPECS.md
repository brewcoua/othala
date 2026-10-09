# othala specification

`othala` (ᛟ: ancestral estate, inheritance, the homestead) is the single source of truth for
dotfiles, configuration, scripts and documentation across every machine its owner runs. Machines
are named for runes (`thurisaz` is the laptop); othala is the estate they are provisioned from.

**Status: implemented.** The CLI, the linker, the shell environment, the theme engine and its
emitters, astral and its switcher, the theme library, the minimal backend, the documentation, the
static checks and `install.sh` all exist and work: `install.sh` puts one binary on a
fresh Arch install, and `othala bootstrap` takes it from there to a desktop whose entire theme
changes from inside the shell. The CLI is a Rust program in `cli/`; it replaced the bash one it
started as, keeping its behaviour and its contracts (§7). §13 tracks what is done. Read this
document before adding a file to this repository.

Target platform is **Arch Linux with Hyprland**. The previous generation of this setup
(chezmoi, Fedora, Sway, fish, at `codeberg.org/brewcoua/dotfiles`) is the migration source and
is referenced throughout; it is not a supported target.

## 1. Purpose and principles

othala exists to do two things well:

1. take a bare Arch install to a complete, personal working environment with one command;
2. let the entire desktop theme change at runtime, from inside the shell, with no flicker and no
   provisioning step.

Nine rules follow from that. They are enforceable, and a change that breaks one is a bug.

**Standalone.** No upstream rice framework. [caelestia](https://github.com/caelestia-dots/shell)
is the aesthetic reference and nothing more: no `caelestia-cli`, no caelestia IPC, no vendored
QML. Every dependency must be replaceable without touching an unrelated component.

**Modular.** Components swap independently. The shell backend, the theme, the terminal and the
launcher are separate axes.

**Shape is hand-written and stowed; appearance is generated and included.** No tracked config
file contains a hex colour, a corner radius, or a font name. See §2 and §3.

**One resolved theme state, two front-ends.** See §3 and §4.

**Idempotent.** Every command is safe to re-run. Re-running with nothing drifted changes
nothing and exits zero.

**Declarative data, dumb templates.** Behaviour lives in JSON under `themes/`, `schemes/`,
`assets/` and `packages/`, and what each application is told lives in a template under `emit/`.
The CLI only applies them: no theme, package or application is named in its code.

**Everything preinstalled.** Bootstrap installs every theme, scheme, wallpaper and font. A theme
switch never downloads, installs, or waits.

**Bootstrappable.** One `curl … | sh` on a bare Arch install, then `othala bootstrap`, with no
toolchain prerequisite beyond what `pacman` provides. The binary is prebuilt by CI; nothing
compiles on the machine being set up.

**No secrets.** The repository commits none, ever. Secrets live in `pass` backed by GPG.

Non-goals: this is not Nix, not a framework for other people, not multi-distro, and not a
secret store.

## 2. Repository layout and the link layer

```
othala/
├── SPECS.md  README.md  install.sh
├── othala.toml              # which CLI versions this checkout needs (§7.2)
├── cli/                     # the othala CLI: one Rust crate, one static binary
│   ├── Cargo.toml  Cargo.lock  deny.toml  clippy.toml  rust-toolchain.toml
│   ├── src/                 # sys/ is the only module that touches the OS
│   └── tests/
├── stow/                    # the packages; one per top-level entry
│   ├── hypr/.config/hypr/…
│   ├── zsh/{.zshenv,.config/zsh/…}
│   ├── nvim/.config/nvim/…
│   └── foot/ tmux/ git/ starship/ bat/ librewolf/
├── themes/<name>/theme.json   # the switchable unit
├── schemes/<name>.json      # colour schemes, shared between themes
├── emit/<app>/              # one emitter per app: emit.toml plus its *.j2 templates
├── assets/
│   ├── wallpapers.json
│   └── fonts.json
├── shells/                  # pluggable shell backends
│   ├── astral/
│   │   ├── profile.json     # what it is, what it needs, how to start it
│   │   └── stow/astral/.config/quickshell/astral/
│   │       └── {shell.qml,services/,components/,modules/}
│   └── minimal/
│       ├── profile.json
│       ├── emit/waybar/     # emitters only this backend needs (§6.2)
│       └── stow/waybar/.config/waybar/modules.jsonc
├── system/                  # root-owned files, copied with sudo, never linked
│   └── etc/
│       ├── greetd/config.toml
│       ├── default/grub
│       ├── default/grub-btrfs/config
│       ├── snapper/configs/root
│       ├── conf.d/snapper
│       ├── snap-pac.ini
│       └── pacman.d/hooks/95-grub-mkconfig.hook
├── packages/*.json
├── docs/
├── .pre-commit-config.yaml  # the static checks, and the hooks that run them
└── .ci/                     # check.sh plus one script per repository-specific check
```

The CLI's output is coloured only when stderr is a terminal, `NO_COLOR` is unset and `TERM` is
not `dumb`; `OTHALA_COLOR=always|never` (or `--color`) overrides that, as do `CLICOLOR_FORCE` and
`FORCE_COLOR`. Everywhere else every line starts with the plain `info:`, `warn:` or `error:`
prefix, which scripts and the theme switcher parse (§7.1). The scripts under `.ci/` share the same
prefixes through `.ci/lib.sh`.

The CLI is not in the checkout's `PATH` and is not linked from it. `install.sh` puts the released
binary at `~/.local/bin/othala`, with `oth` a link to it, and `othala self update` replaces it
from the next release (§10). The checkout is data the binary reads, found at `OTHALA_ROOT`.

### 2.1 How linking works

`othala link` is a native linker with the semantics of
`stow --dir stow --target "$HOME" --no-folding --restow`, which is what the bash CLI ran, so a
tree stow linked is already in the state it plans. Every directory in `stow/` is a package, and
no package is named in the CLI. Four constraints apply, each because the alternative causes a
specific failure.

**Never fold.** Stow's default "tree folding" replaces a missing target directory with a single
symlink, so `~/.config/hypr` becomes a link into the repository. Anything written into that
directory afterwards, including a generated fragment, lands inside the working tree and shows up
as an untracked file. The linker creates real directories and links individual files, with a
relative link computed from the link's own directory, exactly as stow wrote them. Stow's default
ignore list is honoured and nothing else: version-control names and editor backups anywhere,
`README*`, `LICENSE*` and `COPYING` at a package's top level.

**Never adopt.** Stow's `--adopt` resolves a conflict by moving the user's existing file into
the repository, silently overwriting tracked content with whatever was on the machine. The
linker has no such mode; a conflict is backed up instead (§2.3).

**Re-linking is a no-op; `unlink` removes.** A link already in place is skipped, which is what
makes `othala link` idempotent, and `othala unlink <package>` removes exactly the links that
point into that package, which is what makes a shell backend swap clean (§6). A link counts as
ours only when it resolves into the checkout, and a symlinked parent directory is never followed
out of `$HOME`.

**Never link a generated file.** See §2.2.

### 2.2 Three categories of config file

Every managed application falls into exactly one category. Placing an application in the wrong
one either breaks theme switching or clobbers a tracked file, so the classification is part of
the contract.

| Category | Meaning | Applications |
|---|---|---|
| **Stowed** | Hand-written, symlinked, never rewritten by othala | `git`, `zsh`, `agents` |
| **Hybrid** | Hand-written and stowed, includes a generated fragment by absolute path | `hypr`, `foot`, `tmux`, `starship`, `nvim`, `bat`, `librewolf`, `task`, `mpv` |
| **Generated** | Config format has no include mechanism; the emitter writes the whole file into `~/.config/<app>/` and stow owns no package for it | `hyprpaper`, `mako`, `gtk-3.0`, `gtk-4.0`, `qt5ct`, `qt6ct`, `fuzzel`, `hyprlock`, `btop` |

Several entries have moved since this table was first written, all for the same reason — the
category follows what the application's own configuration can do, not what would be tidy.
`.ci/check-categories.sh` holds the repository to the table: it fails when an application
appears twice, when a stowed or hybrid one has no package in `stow/`, when a package in `stow/`
is not named here, or when a generated one has a package — which would mean an emitter writing
straight through a symlink into this repository.

`librewolf` is hybrid with the inclusion running backwards. A LibreWolf profile directory is
named `<random>.<profile>`, so nothing inside it has a path stow could target: the generated
`userChrome.css` is what lands in the profile, and it `@import`s the hand-written
`~/.librewolf/chrome.css` that stow does own. Shape stays tracked and appearance stays
generated, which is what §1's rule asks for; only the direction differs.

Kvantum was listed as generated and is not managed at all. A Kvantum theme is a palette *and*
an SVG sheet, so generating one from a theme would mean vendoring SVGs to recolour — the kind of
dependency this repository exists without (§1). qt5ct and qt6ct with the Fusion style give full
palette control and carry no asset, which is what `emit/qt/` writes.

`btop` and `bat` both find their theme by name in a directory of their own rather than by a
path in a config file, so their emitters write into `~/.config/btop/themes/othala.theme` and
`~/.config/bat/themes/othala.tmTheme`. That difference in mechanism is not what separates them.
`bat` is hybrid: its configuration is hand-written, stowed, and says `--theme="othala"` — an
include by name. `btop` is generated and owns no stow package at all, because btop rewrites its
entire configuration file when it exits: a symlinked `btop.conf` would write every setting
changed in its menu back into this repository. `color_theme = "othala"` is set once, by hand,
and btop preserves it across its own rewrites.

`yazi` was listed as stowed and is not managed. It runs on its defaults; the only thing othala
supplies is the `y` shell function that changes directory on exit (§8).

Root-owned files are outside this classification too, for a different reason: they are not in
`$HOME` and are not symlinks at all (§2.4).

Shell backends are outside this classification. Their configuration lives in
`shells/<name>/stow/` and their appearance comes from the resolved state directly (§4.3), so
neither `stow/` nor the table above owns them. A backend that drives a program rather than
drawing its own surfaces is the exception: `minimal` runs waybar, whose stylesheet is generated
and whose `config.jsonc` is generated around a stowed `modules.jsonc`, by an emitter the
backend ships itself (§6.2). The categories still hold; the files simply live under
`shells/minimal/` instead of `stow/` and `emit/`.

A backend may take over an application listed above. `astral` is its own notification daemon,
its own launcher and its own lock screen, so `mako`, `fuzzel` and `hyprlock` must not run
alongside it. Their emitters still render — they are the fallback when no backend is installed,
and `othala shell use minimal` will want them — but the backend names what it replaces in
`profile.json`, and `othala doctor` reports any of them found running. Two notification daemons
is the case worth naming: neither can detect the other, the second to ask for the D-Bus name
simply never receives anything, and the only symptom is notifications going somewhere nobody
is looking.

Hybrid includes always point at `~/.local/state/othala/generated/`, never at a path beside the
config. That is a second line of defence: even if `--no-folding` were dropped, a generated file
could not land in the repository.

Before adding an emitter for a new application, confirm which category it belongs to by
checking whether its config format supports an include directive. `foot` has `include=`,
Hyprland configures in Lua as of 0.56 and includes with `require`, tmux has `source-file`,
starship has no include at all: its config ends with an `# othala:palette` marker, and the
emitter copies everything above that marker into the state directory followed by the active
theme's palette. `mako` and `hyprpaper` have neither an include nor a marker trick, which is why
they are fully generated.

### 2.3 Conflicts and backups

`othala link` plans every package before it changes anything. Any target path that already
exists and is not a symlink into this repository is moved to
`~/.local/state/othala/backup/<timestamp>/`, preserving its relative path, with a rename rather
than a copy. Each link is written under a temporary name and renamed into place, so a path is
never missing in between. The whole run is one transaction (§7.3): if a step fails, the links
already made are removed and the backups moved back.

Recovery: the backup directory is never pruned automatically. To restore, copy the file back
and re-run `othala link`, which will back it up again on the next run.

### 2.4 Root-owned files

Everything above lives in `$HOME` and is a symlink into the checkout. `system/` is the one
exception, and `othala system` is the command that installs it — `othala hardware` writes two
generated files under `/etc` as well, at the end of this section:

```
system/etc/greetd/config.toml                   →  /etc/greetd/config.toml
system/etc/default/grub                         →  /etc/default/grub
system/etc/default/grub-btrfs/config            →  /etc/default/grub-btrfs/config
system/etc/snapper/configs/root                 →  /etc/snapper/configs/root
system/etc/conf.d/snapper                       →  /etc/conf.d/snapper
system/etc/snap-pac.ini                         →  /etc/snap-pac.ini
system/etc/pacman.d/hooks/95-grub-mkconfig.hook →  /etc/pacman.d/hooks/95-grub-mkconfig.hook
```

The tree mirrors `/`, so a file's destination is its path with `system/` removed. Files are
**copied with sudo, never symlinked**. A root process must not take its configuration — and in
greetd's and GRUB's case its command line — from a directory the invoking user can write: a
symlink there would turn "edit a file in your own checkout" into "run anything you like as
root, before anyone has logged in or after the next reboot". The copy costs one command after a
`git pull`; the link would cost the boundary between the user and root.

`othala system` compares before it copies, so re-running it is a no-op. A destination that
exists and differs is moved to `~/.local/state/othala/backup/<timestamp>/` first, exactly as
the link pre-pass does (§2.3), because a file already there is either the package's own default
or an edit made on this machine, and neither should vanish. Files land `0644 root:root`. There
is no per-file mode table: none of these holds a secret, and adding the machinery before a file
needs it would be machinery for nothing.

Five of the seven are in their package's `backup=()` array — `/etc/greetd/config.toml`,
`/etc/default/grub`, `/etc/default/grub-btrfs/config`, `/etc/conf.d/snapper` and
`/etc/snap-pac.ini` — so pacman writes a `.pacnew` beside them on upgrade instead of replacing
them. That is the intended behaviour and the reason to check `pacdiff` after upgrading any of
those packages, not a conflict to resolve. The other two are not any package's file:
`/etc/snapper/configs/root` is generated once by `snapper -c root create-config /` and then
owned by this repository, and the pacman hook is othala's own invention.

The greeter is also the one screen that cannot follow the theme. It runs before any user
session exists, so it has no access to the resolved state, no fragments to include, and no way
to be reloaded when a theme changes — which is why `system/etc/greetd/config.toml` is
hand-written, contains no colour, and is not a category in §2.2.

Nothing in `system/` is a §2.2 category, and that is deliberate rather than an omission.
`.ci/check-categories.sh` cross-checks every row of that table against a package in `stow/`, so
a category for the boot stack would fail the check, correctly: these files are not stowed, do
not live in `$HOME`, and are not generated from a theme. They are a fourth kind, and this section
is the whole specification of it.

Two files under `/etc` are **generated** rather than tracked, because what they say depends on
the machine rather than on the repository, and `othala hardware` owns both (§9):

```
/etc/mkinitcpio.conf.d/00-othala-hardware.conf   MODULES+=(…): the GPU's early-KMS module
/etc/default/grub.hardware                       the kernel parameters that GPU needs
```

They are installed by the same op as the tracked files — `sudo install`, 0644 root:root, the
previous file backed up — from content staged under the cache, and they are **drop-ins rather
than edits**: `mkinitcpio` reads `/etc/mkinitcpio.conf.d/*.conf` after `mkinitcpio.conf` (since
mkinitcpio 38), and `/etc/default/grub` sources `/etc/default/grub.hardware` and then
`/etc/default/grub.local` as shell, which is the only drop-in mechanism grub-mkconfig has. Both
drop-ins **append** to `GRUB_CMDLINE_LINUX_DEFAULT` rather than assigning it.

`grub.local` is the machine's own and othala never writes it. That is what makes the tracked
`/etc/default/grub` safe to replace on every `othala system`: a `cryptdevice=`, a `resume=` or a
CPU parameter lives in `grub.local` and survives, where before it was wiped. It is the same
contract as `~/.config/hypr/local.lua` (§8).

A changed drop-in is followed by what reads it — `mkinitcpio -P`, `grub-mkconfig -o
/boot/grub/grub.cfg` — in the same transaction, and by nothing when it has not changed: an
initramfs and a `grub.cfg` are generated, so a drop-in nothing has re-read changes nothing at the
next boot. `othala doctor` reports an initramfs older than the drop-in for that reason.

`othala system` additionally enables the **system** units those files configure, and the daemons
the desktop's control centre drives. They have to be system units — every one of them either
starts a session, runs when no session exists, or is a system bus service:

| Unit | Why othala enables it |
|---|---|
| `greetd.service` | what starts a session at all, so it cannot be left to a user instance that only exists once a session has started |
| `grub-btrfsd.service` | watches `/.snapshots` and regenerates the snapshot submenu. Without it a snapshot exists on disk but never appears in the boot menu — the half of the feature you only find missing when you need it |
| `snapper-timeline.timer` | creates the hourly snapshots the daily and weekly buckets in `/etc/snapper/configs/root` are filled from. snapper has no "create daily" setting; the buckets are retention, not creation |
| `snapper-cleanup.timer` | the only thing that applies `NUMBER_LIMIT` and the timeline buckets. snap-pac creates a pair per pacman transaction and nothing else ever deletes one, so without this timer the whole retention config is decorative and the disk fills |
| `NetworkManager.service` | brings networks up, and is what astral's network panel talks to through `nmcli` |
| `bluetooth.service` | BlueZ, which astral's Bluetooth panel drives over D-Bus |
| `power-profiles-daemon.service` | the power profiles astral's control centre switches between |
| `systemd-timesyncd.service` | keeps the clock on time over NTP, which is what `timedatectl set-ntp true` enables. A clock left to drift fails package signatures and TLS once it is far enough off, and a dual boot with Windows moves it by hours |

Units are **enabled, not started**. Starting greetd mid-bootstrap would take away the terminal
bootstrap is running in, and the rest have nothing to do until the next boot anyway — that boot's
job. Enabling greetd takes tty1 over from the getty, because `greetd.service` declares
`Conflicts=getty@tty1.service`, so nothing has to be disabled by hand.

Enabling greetd works through an alias rather than a `WantedBy`: `greetd.service`'s `[Install]`
section is the single line `Alias=display-manager.service`, and `graphical.target` declares
`Wants=display-manager.service`. `othala system` therefore tests `systemctl is-enabled`, which
reports `enabled` on the strength of that alias, rather than looking for a `.wants` link that
will never exist.

Nothing is installed under `/etc/systemd/system/`, so `othala system` needs no `daemon-reload`.
Worth recording because the reverse was nearly built: an earlier draft overrode
`snapper-timeline.timer` to `OnCalendar=daily`, which would have made `TIMELINE_LIMIT_HOURLY`
unfillable — a bucket can only hold a snapshot taken in that hour.

### 2.5 Snapshots

`othala snapshot <command…>` brackets a command with a snapper `pre`/`post` pair, both created
with `--cleanup-algorithm number` so `snapper-cleanup.timer` can expire them under
`NUMBER_LIMIT`. It is an adaptation of the widely circulated `snp` script, and exists as an
othala command rather than a second script so that it inherits the logging, `--dry-run`, the
usage text and doctor instead of growing its own conventions.

Three rules define it:

- **The command's exit status is the command's.** A failed command still gets its post snapshot,
  because that pair is exactly the diff worth reading, and then `othala snapshot` exits with the
  status the command produced. The script it is adapted from swallows it.
- **The command is run, not evaluated.** `"$@"` directly, never `eval "$*"`, so quoting and
  arguments containing spaces survive.
- **Everything after `snapshot` belongs to the command.** `othala snapshot make -n` passes `-n`
  to make. othala's own options therefore have to come first: `othala --dry-run snapshot make
  install`. This is the one place where §7's "options may trail" does not hold, and it cannot be
  otherwise.

`EMPTY_PRE_POST_CLEANUP="yes"` in the tracked snapper config means a command that changed nothing
leaves no pair behind, which is what makes the `snp` alias cheap enough to use reflexively.

`pacman` is the one thing not worth wrapping: snap-pac already snapshots every pacman
transaction, the AUR helpers included, so wrapping `-Syu` would only create a redundant second
pair. That is also why `othala update` has no snapshot around it.

`othala update` is the maintenance loop of `docs/90-maintenance.md` as one command, and is
composition only — every step is a command that exists on its own: `self update`, `repo pull`,
the system upgrade, `sync pkg`, `hardware`, `link`, `theme reapply`, `system`, then `doctor`, whose
status is the command's. The order matters in four places:

- the binary updates first and then execs the new one, guarded by `OTHALA_UPDATE_RESUMED` so it
  cannot loop, so every later step runs the code the release shipped;
- the pull comes next, because everything after it acts on what it brought, and the checkout's
  `othala.toml` is checked against the binary right after it (§7.2);
- the upgrade comes before `sync pkg`, so a newly declared package installs against current
  databases rather than a stale `-Sy`, and `hardware` comes after it for the same reason;
- `link` comes before the theme, because fragments are only read through configs that are
  already linked.

## 3. The theme model

A **theme** is a complete visual identity: colours, wallpaper, geometry, and fonts together.
Switching one is meant to read as a different rice, not a recolour.

### 3.1 Theme schema

```jsonc
// themes/nocturne/theme.json
{
  "name": "Nocturne",
  "scheme": "nocturne-dark",        // schemes/nocturne-dark.json; carries the light/dark variant
  "match_wallpaper": false,         // true derives the accent roles from the wallpaper (§3.3)
  "wallpaper": "wallhaven-ml9g38",  // id in assets/wallpapers.json
  "shape": {
    "radius": 16,                   // px, corner rounding
    "gap": 8,                       // px, window and widget gaps
    "border": 2,                    // px, border width
    "blur": true,
    "opacity": 0.92
  },
  "layout": {
    "bar": "top",                   // top | bottom | left | right; astral is always left
    "density": "comfortable",       // compact | comfortable
    "dock": false,
    // "spacer" expands to fill; everything after one is pushed to the far end
    "bar_modules": ["logo", "workspaces", "activeWindow",
                    "tray", "clock", "status", "power"],
    "bar_screens": "all"            // all | primary; optional, all when absent
  },
  "fonts": {
    "ui": "Rubik",
    "mono": "JetBrainsMono Nerd Font Mono",
    "size": 13
  }
}
```

`bar_modules` is a flat list, read left to right on a horizontal bar and top to bottom on a
vertical one. astral ignores `bar` and always draws a vertical bar on the left, where labels
give way to icons; `bar` is for the other backends. The entry `spacer`
expands to fill the space left over, which is how one list produces a left group, a centre
group and a right group without a second schema; a bar with no spacer is simply left-aligned.
`activeWindow` fills the space left over too, with its title centred in it. `bar_screens`
`primary` draws the bar on the primary monitor only (§5.1: the one `othala display primary`
set, else the one at 0,0, else the first Hyprland lists); the others keep a plain frame. The other names
are `logo` (the way into the launcher), `workspaces` (with a symbol per window),
`activeWindow`, `mpris` (a note: a click opens a small player, a middle click plays or pauses), `tray`, `audio`, `battery`, `theme` (the active theme, and the way
into the switcher), `notifications`, `clock` (the time; a click opens the dashboard), `status` (a bell
lit by the most urgent notification the centre has not shown yet, which opens the centre; an icon for each setting left on (keep awake, a power profile other
than balanced, night light, airplane mode, game mode, a VPN, a muted microphone); then network, Bluetooth, volume and battery icons, each opening only its own
page of the control centre beside the bar) and `power` (the control centre, whose foot holds the session actions; the
session key opens it with the keyboard on them). A backend warns on a
name it does not implement and carries on, so a theme is never unusable because a bar module is
missing.

`shape` and `fonts` are not decoration for the shell alone. They reach Hyprland (rounding,
gaps, blur, border width), GTK and Qt (font, corner radius), and the terminal (font family and
size). An emitter that ignores them produces a theme that only half applies.

### 3.2 Colour schemes and the role vocabulary

`schemes/<name>.json` carries a `variant` (`dark` or `light`), a raw `palette` and a `roles`
map, where a role references a palette key rather than repeating a hex value. A role may also
carry a literal `#rrggbb`, for the one-off colour that belongs to no palette entry. This indirection is inherited from
`home/.chezmoidata/20-themes.yaml` in the previous repository and is kept because it makes a
scheme editable in one place.

The role vocabulary is fixed. Every scheme defines all of it, and every emitter may rely on all
of it. Names follow Material 3 so that matugen output maps in without translation.

| Role | Use |
|---|---|
| `base` | Deepest background, behind everything |
| `surface` | Panel and widget background |
| `surface_alt` | Raised or alternate surface |
| `overlay` | Popups, tooltips, modal scrims |
| `on_surface` | Primary text on `surface` |
| `on_surface_dim` | Secondary text, disabled states |
| `primary` | Main accent: focus, selection, active workspace |
| `on_primary` | Text on `primary` |
| `secondary` | Secondary accent |
| `on_secondary` | Text on `secondary` |
| `tertiary` | Third accent, sparing use |
| `accent` | Highlight distinct from `primary` |
| `success` `warning` `error` | Status |
| `on_error` | Text on `error` |
| `border` | Inactive border |
| `border_active` | Focused border |
| `ansi0`–`ansi15` | Terminal palette |

A scheme missing a role fails CI (§12) rather than falling back silently. A silent fallback
produces an unreadable widget somewhere nobody looks.

### 3.3 Two colour sources, one output

Every theme names a curated scheme. `"match_wallpaper": true` additionally runs
[matugen](https://github.com/InioX/matugen) over the theme's wallpaper and overlays the result
onto that scheme. Emitters never learn which was used, and no emitter branches on it. The
switcher exposes this as the per-theme "match colours to wallpaper" toggle.

It is an overlay rather than a replacement because matugen does not produce the whole
vocabulary. It supplies the fifteen Material 3 roles (`base` through `border_active`, minus
`success` and `warning`); the scheme underneath keeps `success`, `warning` and `ansi0`-`ansi15`.
Terminal colours in particular must not come from matugen: its `base16` block is derived from
the same tonal palettes as everything else, and renders as sixteen near-greys, which would
leave red and green indistinguishable in a terminal.

Material 3 offers three accent hues where othala's vocabulary has four, so `accent` follows the
tertiary tone. `matugen --prefer saturation` is passed because matugen refuses to choose
between candidate source colours when it has no terminal to ask.

### 3.4 Resolution

```
themes/<name>/theme.json
  → [overrides] from ~/.config/othala/local.toml, merged over the theme
    → schemes/<scheme>.json, optionally overlaid with matugen(wallpaper)
      → [overrides.colors] from local.toml
        → ~/.local/state/othala/theme.json      (canonical resolved state)
```

Overrides are merged into the theme *before* the scheme is read, so `[overrides] scheme = …`
picks a different scheme and `[overrides.shape] radius = 4` reshapes every theme on this
machine. `[overrides.colors]` is applied afterwards, since it overrides the scheme's output
rather than the theme's input.

`theme.json` in the state directory is the only thing downstream consumers read:

```jsonc
{
  "theme": "nocturne", "name": "Nocturne",
  "scheme": "nocturne-dark", "variant": "dark", "match_wallpaper": false,
  "wallpaper": { "id": "wallhaven-og3p6m", "path": "/…/wallhaven-og3p6m.jpg", "override": false,
                 "mode": "duplicate", "screens": {} },
  "colors": { "base": "#0e1119", … , "ansi15": "#eef1fa" },   // every role, resolved to hex
  "shape": { … }, "layout": { … }, "fonts": { … },
  "applied_at": "2026-09-23T13:11:35Z"
}
```

`wallpaper.override` records that the path came from `othala theme wallpaper <file>` rather than
from the theme, so `othala theme reapply` keeps it instead of snapping back. `wallpaper.mode` and
`wallpaper.screens` say what each monitor shows (§5.1); `path` stays the one picture colours are
matched to.

Resolution fails loudly. A scheme missing a role, a role naming a palette key that does not
exist, a resolved colour that is not `#rrggbb`, a wallpaper id absent from the manifest, or a
theme missing `shape`, `fonts` or `layout` each abort before anything is written.

### 3.5 Emitters

`emit/<app>/` holds one emitter: an `emit.toml` naming the files it writes and how the running
application is told, and the minijinja templates those files are rendered from, with the
resolved state as their context. Required emitters:

| Emitter | Output | Reload |
|---|---|---|
| `hypr` | `generated/hypr-theme.lua` | `hyprctl reload` |
| `hyprpaper` | `~/.config/hypr/hyprpaper.conf` | `hyprctl hyprpaper wallpaper` |
| `foot` | `generated/foot.ini` | none: applies to new windows; running windows keep their colours |
| `tmux` | `generated/tmux.conf` | `tmux source-file` on every server |
| `starship` | `generated/starship.toml` (whole config; `STARSHIP_CONFIG` points at it) | none: applies to the next prompt |
| `nvim` | `generated/theme.lua` | `nvim --server … --remote-expr` to each listening instance |
| `gtk3` `gtk4` | `~/.config/gtk-{3,4}.0/settings.ini` and `gtk.css` | `gsettings set` poke, which the portal broadcasts to running applications |
| `qt` | `~/.config/qt{5,6}ct/qt{5,6}ct.conf` and `colors/othala.conf` | none: Qt offers no way to push a palette into a running process; restart |
| `mako` | `~/.config/mako/config` | `makoctl reload` |
| `fuzzel` | `~/.config/fuzzel/fuzzel.ini` | none: read at launch |
| `hyprlock` | `~/.config/hypr/hyprlock.conf` | none: read at launch |
| `btop` | `~/.config/btop/themes/othala.theme` | none: read once at startup, so a running instance keeps the colours it started with |
| `bat` | `~/.config/bat/themes/othala.tmTheme` | `bat cache --build`, which compiles the theme into the cache bat actually reads |
| `librewolf` | `<profile>/chrome/userChrome.css`, one per profile in `profiles.ini` | none: parsed when a window opens; restart |
| `task` | `generated/taskrc`: Taskwarrior's `dark-16` or `light-16` theme, so its colours come from the terminal palette | none: read on every run |
| `mpv` | `generated/mpv.conf`: the OSD font and colours, and uosc's | none: read at start |

A shell backend may ship emitters of its own, in `shells/<name>/emit/<app>/`, and othala runs them
only while that backend is installed. `minimal` ships one: `waybar`, writing
`~/.config/waybar/config.jsonc` and `style.css`, reloaded with `SIGUSR2`. Nothing else here
uses waybar, and `emit/` is meant to hold what every machine needs whatever shell it runs, so
putting it there would make the global set depend on one backend's choices. This is also what
lets a backend be added without editing `emit/`, which §6.2 requires.

There is deliberately no emitter for hardware either. `generated/hypr-hardware.lua` changes when
the machine's GPU does, not when the theme does, and emitters run on every theme switch; it is
written by `othala hardware`, as `hypr-shell.lua` is by `othala shell use` (§2.4, §9).

There is deliberately no emitter for the shell. A backend reads
`~/.local/state/othala/theme.json` itself, so a fragment rendered for it would be a second copy
of the file it is already watching, stale between the two writes (§4.3).

Applications that cannot live-reload are listed as such deliberately. Do not claim a theme
switch is instant for them; document the restart.

An emitter may own several files, one `[[output]]` each. It may also own none: the `librewolf`
emitter writes one file per profile (`each = "librewolf-profile"`), and has nothing to write until
LibreWolf has created a profile, which on a fresh machine is not a failure.

Two omissions are deliberate and must not be quietly filled in. Qt fonts: qt5ct and qt6ct
serialise them as `@Variant(...)` `QDataStream` blobs, which cannot be written by hand in any
way that survives a Qt version bump, so Qt applications use the fontconfig default rather than
the theme's UI font. GTK 4 corner radius: libadwaita hard-codes its radii and exposes no
colour-like override, so there is nothing to write that would not be a guess at a selector.
GTK 3 does take the radius, through its `decoration` rule.

The spec is data, and a typo in it is an error rather than a default:

```toml
[[input]]                                  # optional: a repository file the templates read
name = "base"
path = "stow/starship/.config/starship.toml"
until = "# othala:palette"                 # only the lines before this one

[[output]]
path = "{{ paths.generated }}/foot.ini"    # itself a template; must be absolute
template = "foot.ini.j2"
each = "librewolf-profile"                 # optional: one output per profile
vars = { tool = "qt5ct" }                  # optional: extra template values

[[reload]]
hook = "tmux"                              # a built-in hook, never a command
```

Templates see the resolved state (§3.4) as it is, plus `c` (the colours), `alpha`,
`icon_theme`, `gtk_prefer_dark`, `color_scheme`, `paths` (`generated`, `config_home`, `home`)
and `input`; the `hex` filter drops a colour's `#`, and `header(prefix)` writes the "generated by
othala" banner. Undefined values are errors, so a missing role fails the render instead of
writing an empty string, and templates can neither read files nor run anything. An output may
not land in the checkout or `/etc`.

Reloads are built into the CLI, never a command from the spec: `hyprctl-reload`, `hyprpaper`,
`tmux`, `nvim`, `gsettings`, `bat-cache`, `makoctl`, and `signal` with a `process` and a
`signal`. A reload hook must succeed when the application is not running: a theme switch cannot
fail because nothing was listening. Every output of every emitter is rendered before anything is
written, and then all of them are written in one transaction, so a template that fails leaves
every file as it was. `othala emit <app>` renders one emitter on its own.

### 3.6 The library

Four themes ship, chosen to span the axes the schema exposes rather than to be four variations on
one idea. A fifth should earn its place the same way: by being the first theme to demonstrate
something.

| Theme | Scheme | Colours from | Shape | Bar |
|---|---|---|---|---|
| `nocturne` | `nocturne-dark` | the scheme | radius 14, gap 8, border 2, blurred | top, comfortable |
| `daybreak` | `daybreak-light` | the scheme | radius 10, gap 10, border 1, opaque | top, compact |
| `aurora` | `nocturne-dark` | **the wallpaper** (matugen) | radius 25, gap 10, no border, blurred | left, comfortable |
| `ember` | `ember-dark` | the scheme | radius 4, gap 4, border 1, blurred | bottom, compact |

`aurora` is the flagship: astral's frame at its fullest, a vertical bar on the left and wide
rounding, so it is the theme the shell is designed against first.

Between them they cover both variants, both colour sources (§3.3), three bar edges, both
densities, radii from nearly square to fully rounded, and two UI typefaces — so a change to the
engine that breaks one of those paths breaks a theme somebody would notice, and
`.ci/render-themes.sh` renders every one of them on every commit.

`aurora` is the one that reaches for matugen (`extra/matugen`), which makes it the theme that
fails first when matugen is missing. That is deliberate: the other three are unaffected, and the switcher lists
it as broken rather than refusing to open (§4.6).

### 3.7 Checklists

**Add a scheme.** Create `schemes/<name>.json` with the full palette and every role. Run
`othala theme reapply`. Run the CI role check locally.

**Add a theme.** Create `themes/<name>/theme.json`. Reference an existing scheme, and set
`match_wallpaper` if its colours should follow the wallpaper. Reference a wallpaper id that
exists in `assets/wallpapers.json`, and add the theme to that entry's `themes`. Every font it
names must be in `assets/fonts.json`. Run `othala theme use <name>`.

**Add an application.** Decide its category (§2.2). If hybrid, add the include line to the
stowed config and a package under `stow/`. Write `emit/<app>/emit.toml` with its outputs and, if
the application can be told, a built-in reload hook, and the templates it names; a reload the CLI
does not have yet is a change to `cli/src/emit/`. Check the result with `othala emit <app>`. Add
it to the emitter table above and to `docs/10-themes.md`.

## 4. The switcher

The switcher is the shell's launcher, not a CLI chore. It is the primary way a theme changes,
and the seamlessness of that switch is the point of the project.

### 4.1 Surfaces

Commands in the launcher, typed after `>`. `>` alone lists them, and the rest of the line
filters what a command offers:

- **`>theme`**: a row per theme with its wallpaper thumbnail, its name, the scheme it resolves
  to and a row of swatches. Themes the engine could not resolve are listed after them with the
  reason it gave, rather than quietly dropped.
- **`>wallpaper`**: a strip of every wallpaper installed on this machine, independent of themes,
  searched by id, tag and colour name (§4.6), the selected one showing its main colours. Up
  opens them as a grid, five across; Down past its last row goes back to the strip. The six
  whose colourful swatches sit closest in hue to the applied scheme's primary and secondary
  colours, and whose lightness is nearest its ground, carry a palette badge and, while nothing
  is typed, lead; every other wallpaper follows by the same measure, filtered or not, and the
  ones the CLI found no colours in come last. For a theme that matches its wallpaper the scheme is
  redone on apply, so there the badge means close to the colours now on screen.
  Picking one is `othala theme wallpaper`: the active theme stays active, and a first entry puts
  its own wallpaper back. The mode (§5.1) is `>tweak`'s. Under one per screen a pick changes the
  screen the launcher is on (`--screen`), and the check marks that screen's picture.
- **`>scheme`**: a swatch list. A theme names its own scheme in the repository, so choosing one
  here is an override: it writes `scheme` into `[overrides]` and pins every theme to it until
  it is dropped again. A first row says so and drops it, because a setting that silently
  outlives the theme it was chosen for is the kind of thing one spends an evening hunting.
  Under a theme that matches its wallpaper, matugen redoes every colour but the terminal's on
  apply, so the schemes get no preview; a row says so, and Enter on it sets `match_wallpaper`
  to false, after which they preview and apply in full.
- **`>tweak`** (or `>tweaks`): a panel rather than a list, one row per setting with its value
  as a stepper, a switch or a row of chips, grouped: shape (radius, gap, border width, blur,
  opacity), type and layout (density, font size), colours (from the wallpaper or the scheme),
  and the wallpaper mode with the stretch options (§5.1), which show only while the mode, as
  applied or as drafted, is across the screens. A row overridden now carries an undo button.
  Each setting is an `[overrides…]` key in `~/.config/othala/local.toml`, so a tweak survives a
  theme switch until it is reset. "Reset these tweaks" drops the panel's own keys only; an
  override set elsewhere, such as a scheme pinned with `>scheme`, stays.
- **`>preset`**: the presets (§9), previewed like themes, each row with its wallpaper thumbnail,
  name, theme and swatches. Enter is `othala preset use`, Delete is `othala preset rm`. A valid
  name typed after the command adds a first row that saves the look as it is now under that
  name (`othala preset save`), or replaces the preset of that name.
- **`>index`** rebuilds the catalogue (§4.6). The launcher also carries `>calc` (qalc, Enter
  copies the result) and the session actions `>lock`, `>sleep`, `>logout`, `>reboot` and
  `>shutdown`.

Bound to `SUPER + o`, which opens the launcher on `>theme `, and reachable from the bar's `theme`
module.

### 4.2 Interaction

The selected row, under the keyboard or the pointer, assigns its resolved catalogue entry to
`Theme.preview`, and every colour, radius, gap and font in the shell is a binding over the
preview when there is one and the applied state otherwise. So the whole shell repaints as the
selection moves, having written nothing. A selected scheme previews the
colour swap alone, and a theme that derives its colours from its wallpaper gets no scheme
preview rather than a wrong one: what a scheme means for a theme is the engine's decision, not
the shell's.

Hyprland follows a theme preview too, without a reload: the shell pipes the previewed state to
`othala emit hypr --stdout --stdin` and runs the result with `hyprctl eval`, so window gaps,
borders, rounding and opacity change with the selection. Dropping the preview evaluates the
applied `generated/hypr-theme.lua` again.

The wallpaper follows a preview as well, from `>theme` and from `>wallpaper`. hyprpaper is not
asked: setting a wallpaper there takes the keyboard from the launcher, and decodes a full image
per keypress. The shell draws the previewed picture on the bottom layer instead, above
hyprpaper's and under every window, and fades it out once the preview is dropped or the apply
has caught up. A `>wallpaper` preview keeps the applied colours; for a theme that matches its
wallpaper, the new ones are matugen's to work out on apply. Under one per screen only the
launcher's screen previews the pick. Under across the screens the picture is drawn over the
screens' bounding box, without the bezels or panel sizes the applied pieces account for.

`>tweak` edits a draft instead of moving a selection. Up and Down choose a setting; Left and
Right step its value (a number off the panel's grid, such as a radius of 25, steps onto it);
Delete marks it to go back to the theme's own. The draft previews as it grows, as a patch of the
applied `theme.json`. Colours, the stretch options and a reset wait for Enter, since their
result is the engine's to work out; their rows say so. Enter applies the whole draft at once:
`othala theme unset` for the resets, then one `othala theme set` with every other pair.

Enter or a click commits, and the launcher stays open for the next try. The preview outlives
the apply: an apply takes a moment, and falling back to the old theme for the length of it is
the flicker the switcher exists to avoid. It follows the selection again once the CLI exits,
by which time `theme.json` has caught up. `Esc` closes and clears the preview, which is the
same thing as reverting; it drops a `>tweak` draft too.

### 4.3 Apply path

The shell resolves nothing and writes nothing. A click spawns the CLI, and the CLI's own write
of `theme.json` is what repaints the shell.

```
click
 └─ spawn `othala theme use <name>`   (or theme wallpaper / theme set / theme unset)
      ├─ resolve: theme → scheme → overrides → matugen   (§3.4)
      ├─ write ~/.local/state/othala/theme.json
      │    → services/Theme.qml FileView
      │    → shell repaints, no restart, no reload
      ├─ emitters write fragments
      │    → reload hooks fire: hyprctl reload, makoctl reload,
      │      tmux source-file, nvim remote, gsettings poke
      └─ refresh the catalogue (§4.6) if anything it derives from has moved
```

The shell **never writes application fragments itself**, and never resolves a theme. That logic
lives once, in the CLI, for two reasons: themes must work headlessly over SSH with no Wayland
session, and they must survive swapping the shell backend for one that is not QML.

One command runs at a time. A click that lands mid-apply replaces whatever was queued rather
than interrupting the run, because an apply is half a dozen emitters and a reload hook each,
and killing it halfway leaves the fragments disagreeing with `theme.json`. A non-zero exit
surfaces the CLI's last `error:` line above the launcher's field.

### 4.4 Thumbnails

`~/.cache/othala/thumbs/<wallpaper id>.png`, 480×270, cropped from the centre, written by the
CLI itself (the `image` crate), so there is no ImageMagick dependency. The collection is roughly
113 MB across 23 files, so the gallery must not decode originals at open time. Thumbnails are
built by the theme engine as it builds the catalogue, and only when the source is newer than the
thumbnail. A thumbnail that cannot be made is not an error: the switcher falls back to the
full-size image.

Resolving a theme that matches its wallpaper runs matugen, which is far too slow to repeat for
every theme on every catalogue build, so matugen output is cached under
`~/.cache/othala/matugen/`, keyed by the image path, its mtime and size, and the variant.

### 4.5 Locality

The switcher lists only what is already installed: a wallpaper appears only if the file is
present under `~/.local/share/othala/wallpapers`. No network call, no install step, no spinner.

### 4.6 The catalogue

§4.3 forbids the shell from resolving a theme; §4.2 requires it to show what every theme would
look like before any of them is applied. The reconciliation is a file. `othala theme index`
resolves every theme and writes `~/.local/state/othala/themes.json`, which the shell watches with
the same kind of `FileView` it uses for `theme.json`, so a hover preview is a binding rather than
a subprocess.

```jsonc
{
  "generated_at": "2026-09-23T11:04:12Z",
  "themes":      [ /* each theme exactly as theme.json would hold it, minus applied_at and plus
                     wallpaper.thumb — so an entry can be previewed unchanged */ ],
  "schemes":    [ { "scheme": "nocturne-dark", "variant": "dark", "colors": { } } ],
  "wallpapers": [ { "id": "wallhaven-ml9g38", "path": "…", "thumb": "…",
                    "themes": ["nocturne"], "attribution": "…",
                    "tags": ["clouds", "scenery"],          // the manifest's, from wallhaven
                    "colors": ["#2a4f8c", "#e9eef5"],       // the main colours of the thumbnail
                    "color_names": ["blue", "white", "light"] } ],
  "presets":    [ /* each preset resolved like a theme entry, plus "preset": its name */ ],
  "broken":     [ { "theme": "aurora", "error": "…is not on this machine" },
                  { "preset": "evening", "error": "…" } ],
  "overrides":  { /* the [overrides] sections of local.toml, for >tweak */ }
}
```

A theme that does not resolve is listed in `broken` rather than aborting the build: one unusable
theme must not cost the switcher the other three. The catalogue is derived data, so every apply
rebuilds it when anything it derives from — `themes/`, `schemes/`, `assets/wallpapers.json`,
`local.toml`, `~/.config/othala/presets/`, or the installed wallpapers — is newer, and `>index` rebuilds it by hand.
A shell that finds no catalogue at all builds one, once.

`colors` and `color_names` are worked out from the thumbnail as the catalogue is built: every pixel
falls into one of twelve families — red, orange, yellow, green, teal, blue, purple, pink, brown,
black, grey, white — by hue, or by lightness for a neutral one. A family covering at least 8% of
the picture names it, the most first, and `dark` or `light` follows for a picture that is mostly
either. The average of each of the five biggest is a swatch. That is what `>wallpaper orange dark`
searches, along with the id and the tags.

## 5. Assets

### 5.1 Wallpapers

`assets/wallpapers.json` is the manifest:

```jsonc
{
  "wallhaven-ml9g38": {
    "source_url": "https://w.wallhaven.cc/full/ml/wallhaven-ml9g38.png",
    "sha256": "<64 hex chars>",
    "bytes": 17729585,
    "themes": ["nocturne"],
    "attribution": "wallhaven.cc/w/ml9g38",
    "tags": ["shirayuki (artist)", "clouds", "scenery"]
  }
}
```

Bootstrap downloads to `~/.local/share/othala/wallpapers/`, verifies every `sha256`, and skips
files already present and matching. A checksum mismatch is a hard failure, not a warning: it
means the file at the other end is not the file the manifest describes, and deciding which of
the two is right is a person's job.

The manifest covers the whole collection — all 23 files, every one a wallhaven id, which is why
it is keyed that way. `themes` is the reverse index: the themes that name this wallpaper, empty
for one that is only ever picked with `>wallpaper`. `tags` are the source's own, wallhaven's,
for searching the switcher; absent for an image from anywhere else. The checksums were computed
from the local files rather than taken from the remote, which is also how `othala wallpaper add`
records a new entry: download it, hash what arrived, record the URL it came from.

A wallpaper the manifest describes but the machine does not have is a warning, not a failure.
The theme still resolves and its colours still apply; only the image is missing. What the
switcher offers, though, is narrower: it lists the wallpapers actually on this machine, because
it must never show something it cannot apply instantly (§4.5).

**Several monitors.** `wallpaper_mode` in `[overrides]` says how the wallpaper covers them:

| Mode | What each monitor shows | `wallpaper.screens` |
|---|---|---|
| `duplicate` (default) | the wallpaper | empty |
| `split` | its own pick; every monitor without one starts on the wallpaper | monitor name → picture |
| `stretch` | its piece of the wallpaper, cut to its resolution | monitor name → piece |

Monitors are read from `hyprctl monitors all -j`. The primary is the one `othala display primary`
set (`~/.local/state/othala/display.json`), else the one at `0,0`, else the first listed. Under `split`, `othala theme wallpaper <path> --screen <monitor>` changes one monitor,
and without `--screen` every monitor gets the picture. The primary's pick is `wallpaper.path`,
so a theme that matches its wallpaper takes its colours from the primary. A monitor unplugged
keeps its pick for when it returns. `othala theme use` starts every monitor on the theme's own
wallpaper again.

Under `stretch` the CLI places the monitors by the edges they share in Hyprland's layout, fits
the wallpaper over their bounding box, and writes one PNG per monitor to
`~/.cache/othala/stretch/`, keyed by the picture, the layout and the options. Pieces already
cut are reused, and pieces no longer used are removed. hyprpaper shows them with `fit_mode =
cover`, which at the monitor's own resolution changes nothing. `[overrides.stretch]` adjusts it:

| Key | Values | Effect |
|---|---|---|
| `fit` | `cover` (default), `contain` | Fill every monitor and crop, or show the whole picture with the scheme's `base` colour around it. |
| `anchor` | `top`, `center` (default), `bottom` | Which part of a picture taller than the monitors stays in view, or where a contained one sits. |
| `bezel` | a number, default `0` | What the frames between two adjacent monitors hide, so a line crossing them stays straight: millimetres under `physical`, layout pixels otherwise. |
| `physical` | `true`, `false` (default) | Size each monitor by its panel (`physicalWidth`, `physicalHeight`) instead of its layout pixels, for monitors of different density. A monitor that reports no size gets the others' average. |

The pieces follow the layout `othala display save` records: under `split` or `stretch` it
reapplies the theme. A layout changed without a save keeps the old pieces until the next apply.

The reload hook sets every enabled monitor by name, not only the `,<path>` wildcard: hyprpaper
prefers a monitor's own setting to the wildcard for as long as it runs, so a monitor left over
from `split` would otherwise outlast a return to `duplicate`.

### 5.2 Fonts

`assets/fonts.json` lists the union of every theme's font stack, keyed by the family name as a
theme writes it, so no theme can render with fallback glyphs:

```jsonc
{
  "Rubik": { "source": "aur", "package": "ttf-rubik-vf", "used_for": "ui" }
}
```

Fonts are installed as packages, not fetched: `othala bootstrap` installs them long before it
applies a theme. So the manifest records where a family comes from, and the check that matters is
whether fontconfig can see it — not whether a package is recorded as installed. Every font in
use is packaged for Arch today; the release-archive flow the previous repository used for Nerd
Fonts (download, unzip into `~/.local/share/fonts`, `fc-cache`) is the documented fallback for a
family that is not, and is deliberately not implemented until one is.

A font a theme names and the manifest does not list is a check failure (§12.2), because the
symptom on a fresh machine is a theme quietly rendering in the wrong face. `used_for` is checked
against the slot a theme actually puts the family in, since swapping `ui` and `mono` is a typo
that yields a valid config and an unreadable terminal.

### 5.3 Command

| Command | Contract |
|---|---|
| `othala assets fetch [id…]` | Download what is missing, verify every checksum, report the fonts. Defaults to the whole manifest. Re-runnable; called by `othala bootstrap`. |
| `othala assets verify [id…]` | Change nothing. Report what is missing, corrupt or unrenderable. Non-zero exit on problems. |
| `othala assets prune [--yes]` | Delete local wallpapers no manifest entry describes, and thumbnails whose wallpaper is gone. |
| `othala wallpaper add <url> [--id <id>]` | Download an image, check it decodes, record it in the manifest with its checksum and install it, then rebuild the catalogue. A wallhaven page (`wallhaven.cc/w/<id>`, `whvn.cc/<id>`) or full-size link resolves through wallhaven's API, which also gives the id and the tags; any other https link must end in `.png`, `.jpg` or `.webp` and is named after its file. Refuses an id already recorded. |
| `othala wallpaper rm <id>…` | Remove from the manifest, the machine and the thumbnail cache, then rebuild the catalogue. Refuses a wallpaper a theme names, or the one on screen. |
| `othala wallpaper tag [id…]` | Fetch wallhaven's tags into the manifest. Defaults to every wallhaven entry. |
| `othala wallpaper list [word…] [--json]` | The wallpapers on this machine with their colour names and tags, only those matching every word: a word matches the start of one of the id's, the tags' or the colour names' words. |

`add`, `rm` and `tag` change `assets/wallpapers.json`, which is tracked: commit it, or the next
`othala repo pull` brings back the old one.

A download lands in a `.part` file and is moved into place only once its checksum matches, so an
interrupted fetch leaves nothing that looks installed. A local file that is present but does not
match is never silently replaced — `fetch` stops and says so.

`prune` deletes data that may exist nowhere else, so it lists every file first and asks. With no
terminal to ask it refuses rather than assuming; `--yes` is how a script means it.

`assets fetch`, `wallpaper add` and `wallpaper tag` are the only commands allowed to reach the
network. Everything else — resolving a theme, applying one, opening the switcher — works
offline, by construction (§1, §4.5).

## 6. Shell backends

A backend is a whole shell implementation. This axis is the escape hatch from lock-in, and it
changes rarely. It is not the switcher.

`shells/<name>/` contains `profile.json` and `stow/`, its own stow directory, and may contain
`emit/` (§3.5). The implementation is inside the stow directory rather than beside it, so the
files that run are the files in the checkout — for `astral`,
`stow/astral/.config/quickshell/astral/`, which is what `qs -c astral` resolves to.

`profile.json`:

| Key | Meaning |
|---|---|
| `name`, `description` | What `othala shell list` prints |
| `components` | Which of bar, launcher, notifications, osd, lock, session, switcher, dashboard, utilities, clipboard, capture it provides |
| `packages` | `packages/<name>.json` manifests it needs |
| `stow` | Its stow packages. Defaults to every directory in its `stow/` |
| `start`, `stop`, `reload` | Lists of steps, each an argv run without a shell: `["qs", "-c", "astral"]`, or `{"run": [...], "may_fail": true}` for one whose failure is expected and not worth a warning. Best-effort: none of them may fail a switch |
| `programs` | Entries for the `othala` table in `hyprland.lua`, replacing the defaults. Omitted by a backend that runs what Hyprland already defaults to |
| `layer_rules` | `hl.layer_rule` entries matching the backend's own layershell namespaces |
| `replaces` | Applications that must not run alongside it (§2.2) |

`othala shell use <name>` unlinks the old backend's packages, links the new one's with the same
backups as `othala link` (§2.3), regenerates `generated/hypr-shell.lua`, reloads Hyprland, rebuilds
`~/.local/share/applications/mimeinfo.cache` (GIO finds a backend's desktop entries for a type
only through it) and starts it. Unlinking removes exactly the links that point into the old backend's packages, so the
swap leaves no orphans.

`generated/hypr-shell.lua` is the only place Hyprland learns which shell is running, which
keeps `hyprland.lua` and `conf.d/` backend-agnostic. It is written from `profile.json` and
holds three things: the `othala` table overrides, the layer rules, and one
`hl.on("hyprland.start", …)` that runs `start`. That handler does not displace the one in
`conf.d/60-autostart.lua` — Hyprland keeps a vector of callbacks per event and runs all of
them. It is written by `othala shell use`, not by an emitter, because it changes when the
backend changes and emitters run on every theme switch.

### 6.1 astral (primary)

Quickshell and QML, run as `qs -c astral`. Three directories under `shell.qml`:

- `services/` — singletons, and the only things that talk to the outside world: `Theme` (the
  resolved state), `Hypr`, `Audio` (PipeWire), `Battery` (UPower), `Brightness`
  (`brightnessctl` for a backlight, else `ddcutil` over DDC/CI), `Players` (MPRIS), `Apps` (desktop entries), `Notifs` (with do not
  disturb, kept across restarts in `~/.local/state/othala/astral.json`), `Network` (`nmcli`), `Bluetooth` (BlueZ, with
  `bluetoothctl` as its pairing agent), `Monitors` (`hyprctl`), `Power` (power
  profiles, idle inhibition), `NightLight` (`hyprsunset`), `Airplane` (`rfkill`), `GameMode` (`hyprctl`), `Clipboard` (`cliphist`, with pins kept in `~/.local/state/othala/clipboard.json`), `Capture` (`grim` for screenshots, `gpu-screen-recorder` for recordings, with the audio toggles kept in `~/.local/state/othala/capture.json`; a click on its "saved" notification shows the file in the file manager), `Viewer` (the picture the image viewer shows, its siblings and its properties, read with `magick identify`), `SysStats` (`/proc`, hwmon, `nvidia-smi`, `top`), `Weather` (ip-api.com for the place,
  Open-Meteo for the forecast), `Cava` (the `cava` spectrum), `Lyrics` (lrclib.net), `Session`, `Ui`
  (what is currently open) and `Themes` (the catalogue of §4.6, and the only place the shell
  runs the CLI). No module reaches past them.
- `components/` — `StyledText`, `Glyph` and `Icons` (Material Symbols
  ligatures), `Surface`, `BarPill`, `Chip`, `Slider`, `StateLayer`, `ToolBar`, `ToolButton`, `ToolDivider`, `Anim` and `CAnim`.
- `modules/` — `drawers/` (one full-screen window per monitor: a frame around the screen
  whose widest side is the bar, with panels such as the notification centre sliding out of
  it), `bar/` (contents from `layout.bar_modules`, and the popouts that a click on the status
  icons, the active window, the player, the power button or a tray item's right click opens
  beside the bar; a popout near the top or bottom of the bar sits in that corner of the frame.
  Nothing opens on hover except the dashboard, and nothing closes when the pointer leaves: a
  click outside, Escape or the same click again does), `dashboard/` (tabs: an overview of user, weather,
  time, month, load and what is playing, with caelestia's `assets/bongocat.gif` drumming at the
  tempo `Cava` hears; media with a player picker, a spectrum ring and synced
  lyrics; CPU and GPU with temperatures, memory, disk, network and the busiest processes; every
  workspace with live window pictures, where a window dragged onto another workspace moves
  there; and the week's weather. Opened from the clock or by hovering the middle of the top edge, on every monitor),
  `utilities/` (the control centre, in the popout beside the bar: sliders; tiles for
  network, Bluetooth and the power profile beside icon toggles for do not disturb, night light,
  keep awake, the microphone, airplane mode and game mode; pages for wired, VPN and Wi-Fi networks, Bluetooth with pairing, audio devices
  and power, a tile opening `displays/`, and the session actions at its foot; opened from the power module or
  with its key, while a status icon opens one of its pages alone),
  `displays/` (the displays settings, a modal over the focused monitor: drag-to-arrange, mode, refresh rate, scale, rotation, mirror, VRR, 10-bit, colour management, the primary, workspace bindings and Identify; Apply reverts after 15 seconds unless kept, §8),
  `clipboard/` (the clipboard history, at the pointer on the monitor under it: pins first, then what `cliphist` kept, filtered as you type; picking one copies it back, without pasting),
  `capture/` (on `Print`: every monitor frozen and dimmed, a toolbar for a region, a window or a whole screen, as a photo or a video, with desktop audio and the microphone for a video; a photo is copied and saved to `~/Pictures/Screenshots`, a video goes to `~/Videos/Recordings`, and a pill in the bar stops it, as `Print` does), `viewer/` (the image viewer: a window of its own, tiled like any other, opened by the `astral-images` desktop entry; it zooms, pans and rotates, with an overview of the whole picture in the corner while zoomed in, walks the other pictures in the folder, and shows the file's properties and EXIF tags in a side panel),
  `launcher/` (applications, and the `>` commands that are the switcher, §4), `notifications/` (toasts that slide in from the edge and swipe away sideways, and the centre: one group per application, the newest three of each until expanded, cleared in a sweep, opened from the bell or with its key; a click on a notification's body invokes its `default` action), `wallpaper/` (the switcher's wallpaper preview, §4.2), `osd/` (volume, microphone and
  brightness sliders for a moment after a change, and a meter over the lock screen) and
  `lock/`.


Colours, shape, layout and fonts arrive from `~/.local/state/othala/theme.json` at runtime
through a `FileView` with `watchChanges`, so a theme switch needs no QML reload. `services/Theme`
is the only file that reads it, and nothing else in the shell names a colour, a radius or a
font. The one font it names is the icon font, Material Symbols Rounded, which belongs to the
shell rather than the theme — icons are its ligatures, so no other family could draw them —
and ships in `packages/shell-astral.json`.
Every window maps transparent and draws its own background, because a surface that maps
opaque can never become translucent afterwards and the theme has not been read when the first
window appears.

Hyprland reaches the shell over Quickshell's IPC: `qs ipc -c astral call <target> <function>`,
with targets `launcher`, `notifications`, `dashboard`, `utilities`, `clipboard`, `capture`, `viewer`, `session`, `lock`, `audio` and
`brightness`. `launcher themes` is the switcher's key: it opens the launcher on `>theme `.
`qs ipc -c astral show` lists them. The media keys route through `audio` and `brightness`
rather than straight to `wpctl` so that the OSD sees the change; locking is exposed and
unlocking deliberately is not, since the only way out of the lock screen is the PAM stack.

Layer surfaces are namespaced `astral-drawers` (the frame, the bar, and everything that slides
out of it: panels, launcher, toasts, popouts, sliders), `astral-border` (the frame's exclusive
zones), `astral-osd` (the lock-screen meter, its own window so it can show above the lock),
`astral-capture` (the capture overlay, one per monitor, above everything) and
`astral-wallpaper` (the switcher's wallpaper preview, on the bottom layer), which is what the `layer_rules` in `profile.json` match on. Layer blur is
still gated by `decoration:blur:enabled`, so the theme's `shape.blur` governs it.

Constraint restated because it is the reason this project exists: no `caelestia-cli`, no
caelestia IPC, no vendored QML.

### 6.2 minimal

waybar, fuzzel, mako and hyprlock: four separate programs, no shell of its own. Its purpose is
to prove the abstraction is real, and it was built after `astral` worked, so that it had to fit
an existing design rather than shape it.

It provides bar, launcher, notifications and lock. There is no OSD, no session menu and no
switcher: `othala theme use` from a terminal is what switches a theme under this backend, which
is the same path §4.3 already requires the CLI to support headlessly.

Three of its four programs are the ones every machine has anyway — `fuzzel`, `mako` and
`hyprlock` are what `othala.menu` and `othala.lock` run with no backend installed, and their
emitters in `emit/` already render for every theme. So `minimal` declares no `programs` at all:
its keybinds are the defaults in `hyprland.lua`, and the file `othala shell use` writes for it
contains only waybar's layer rule and its start hook.

waybar is the part that is genuinely new, and it is what makes the backend a real test rather
than a formality:

- `~/.config/waybar/style.css` is generated whole. It is GTK 3 CSS, which has `@define-color`
  but no `var()`, so a radius or a font size cannot be reached through a variable the way
  librewolf's can (§2.2).
- `~/.config/waybar/config.jsonc` is generated too, but holds only what the theme decides —
  edge, height, spacing, margins — and pulls in the hand-written
  `shells/minimal/stow/waybar/.config/waybar/modules.jsonc`, which says what the bar shows and
  names no colour. waybar's `include` takes an absolute path, and the generated file is free to
  spell one.
- Both are written by the emitter in `shells/minimal/emit/waybar/`, which reloads waybar with
  `SIGUSR2`.

The test this backend exists to pass: adding it required no edit to `stow/hypr/`, `themes/`,
`schemes/` or `emit/`. The one change outside `shells/` was to the theme engine, which learned
that a backend may ship emitters — a generalisation of the mechanism, not a mention of
`minimal`.

## 7. The othala CLI

One statically linked Rust binary (`cli/`), installed at `~/.local/bin/othala` with `oth` as a
link to it. It reads the checkout at `OTHALA_ROOT` (default `~/.local/share/othala/repo`) and
never lives in it (§2).

| Command | Contract |
|---|---|
| `othala bootstrap [--theme L] [--shell B] [--from S\|--only S]` | From an installed binary to a working desktop. §10. Composition only; no logic of its own. |
| `othala link [pkg…]` | Link packages into `$HOME`, backing up whatever is in the way. §2.1, §2.3. Defaults to every package. |
| `othala unlink <pkg…>\|--all` | Remove a package's links. Leaves generated files and state alone. |
| `othala diff [--json]` | What `link` and `theme reapply` would change: links and generated files. Changes nothing. |
| `othala theme list [--json]` | Themes available locally, marking the active one. |
| `othala theme use <name>` | Resolve, write state, run emitters, fire reload hooks. This is what the switcher calls. |
| `othala theme show [--json]` | Print the resolved state. |
| `othala theme wallpaper <path> [--screen <monitor>]` | Set wallpaper without changing theme; re-derives colours when the theme matches them to its wallpaper. Survives `reapply`. `--screen` sets one monitor under `split` (§5.1). |
| `othala theme reapply` | Re-run emitters against the current state. Use after editing a scheme. |
| `othala theme set <key> <value>…` | Write `[overrides…]` into `local.toml`, then apply. Keys are dotted: `scheme`, `match_wallpaper`, `wallpaper_mode`, `stretch.fit`, `shape.radius`, `layout.bar`, `colors.primary`. A value is read as JSON where it parses and as a string otherwise. Takes any number of pairs. |
| `othala theme unset <key>…\|--all` | Drop overrides, then apply. |
| `othala theme index` | Rebuild the switcher's catalogue (§4.6). |
| `othala preset list [--json]` | Every preset (§9) with its theme and wallpaper. |
| `othala preset save <name>` | Save the active theme, the `[overrides]` and the wallpapers as they are now, replacing a preset of that name. |
| `othala preset use <name>` | Apply a preset in one transaction. A picture no longer on this machine is dropped with a warning, and the theme's own wallpaper stands in. |
| `othala preset rm <name>` | Delete a preset. |
| `othala theme check` | Themes, schemes and the wallpaper manifest agree (§12.2). |
| `othala emit <app> [--stdout [--stdin]]` | Render one emitter against the active theme (§3.5), or with `--stdin` against a theme state read from stdin, which is how the shell previews Hyprland (§4.2). |
| `othala assets fetch\|verify\|prune` | Install, check and tidy the wallpaper collection; report the themes' fonts. §5.3. |
| `othala wallpaper add <url>\|rm <id>…\|tag\|list [word…]` | Grow, shrink and search the wallpaper collection. §5.3. |
| `othala shell list\|use <name>\|show\|restart\|stop` | §6. |
| `othala system` | Copy `system/` into `/` with sudo, backing up anything that differs, and enable the system units of §2.4: `greetd.service`, `grub-btrfsd.service`, `snapper-timeline.timer`, `snapper-cleanup.timer`, `NetworkManager.service`, `bluetooth.service`, `power-profiles-daemon.service`, `systemd-timesyncd.service`. Copied, never linked. §2.4. |
| `othala hardware` | Detect the CPU and GPU, install the matching groups of `packages/hardware.json`, install the two generated `/etc` drop-ins and regenerate what reads them, and write `generated/hypr-hardware.lua`. §2.4, §9. |
| `othala display save\|reset` | Write the monitor layout Hyprland is running now (`hyprctl monitors all -j`) to `generated/hypr-monitors.lua`, or remove it. `save` reapplies the theme under a `split` or `stretch` wallpaper (§5.1). §8, §9. |
| `othala sync [pkg\|plugins\|all] [set…]` | Reconcile declared against installed. |
| `othala snapshot <command…>` | Take a snapper `pre` snapshot, run the command, take the `post` snapshot, exit with the command's status. Everything after `snapshot` is the command, passed through untouched, so othala's own options must come first. Aliased to `snp`. §2.5. |
| `othala update` | `self update` → `repo pull` → system upgrade → `sync pkg` → `hardware` → `link` → `theme reapply` → `system` → `doctor`. The maintenance loop of `docs/90-maintenance.md` as one command. §2.5. |
| `othala doctor [--json]` | Verify the binary, the checkout, links, dependencies, services, fragments and unfinished transactions. Non-zero exit on problems; warnings do not count. |
| `othala self version` | Print `othala <version>`. |
| `othala self update [--check] [--to X.Y.Z]` | Install the latest release over this binary (§10). `--check` only asks. |
| `othala repo pull` | Fetch, then fast-forward the checkout. Never merges; a dirty tree or diverged history stops it. |
| `othala repo status` | HEAD, its upstream, uncommitted changes, and whether this binary and the checkout agree (§7.2). |
| `othala txn list\|show <id>\|rollback <id>` | What othala changed, and undoing it (§7.3). `othala history` is `txn list`. |
| `othala root` | Print the checkout's path. |
| `othala cd` | `cd` into the checkout. A zsh function in `40-alias.zsh`, since a program cannot change its parent shell's directory; the binary itself only says so. |
| `othala completions <shell>` | Print shell completions. |

Global options: `-n`/`--dry-run` (every mutating command: print the plan, change nothing),
`-v`/`-q`, `--color auto|always|never`, `-y`/`--yes` (answer confirmations) and `--no-input`
(never prompt). They may trail the command, except after `snapshot` (§2.5).

### 7.1 Output, prompts and exit codes

Results go to stdout; everything else goes to stderr, coloured and with glyphs on a terminal
(§2), and otherwise one `info:`, `warn:` or `error:` line per message. The switcher shows the
last `error: ` line of a failed command (§4.3), so an error's first line is always the human
reason; a `hint: run othala …` line may follow it. `bootstrap` and `update` also keep a plain log
of each run under `~/.local/state/othala/logs/`, the last ten of each, and name it when they
fail.

Exit codes: 0 success, 1 failure, 2 a usage error. `snapshot` exits with its command's status.

The CLI prompts only when stdin and stderr are both terminals and neither `--no-input` nor `CI`
is set. Otherwise a question with a default takes it, and a confirmation that guards something
destructive fails and asks for `--yes`.

Every command except `root` and `self version` refuses to run as root. Privilege is `sudo --`
with an argv, for pacman, `othala system` and snapper, and nothing else; no command runs through
a shell, and every name from the command line or a data file is validated before it reaches a
path.

### 7.2 The binary and the checkout

They update separately — the binary from releases, the checkout from git — so either can be ahead
of the other. `othala.toml` at the root of the checkout says which binaries it needs:

```toml
cli = ">=0.2.0"   # a semver requirement on the binary
schema = 1        # the layout of the checkout's data
```

Every command checks it first. A binary that does not meet `cli`, or reads an older `schema` than
the checkout has, says `run othala self update`; a checkout whose `schema` is older than the
binary reads says `run othala repo pull`. Raise `cli` when the checkout starts relying on
something a release added, and `schema` with a change to a data format an older binary would
misread.

### 7.3 Transactions

Every change othala makes is planned before anything changes, then applied in a transaction:
each change is recorded in a journal under `~/.local/state/othala/txn/<id>/` before it is made,
checked after, and undone in reverse order when a later one fails. A file that is replaced or
removed is kept until the transaction commits, so an undo restores the bytes that were there.
Each command is one transaction, and `bootstrap` and `update` one per step, since undoing a whole
bootstrap is neither possible nor wanted.

Some changes cannot be undone and are ordered last within their step: a package transaction,
which snap-pac brackets with a snapshot pair instead (§2.5), and reload hooks, which only ever
warn. A transaction left unfinished by a crash or a kill is found by the next command, which
offers to roll it back on a terminal and otherwise refuses to change anything until
`othala txn rollback <id>` has run. `doctor` reports one too. The newest 20 transactions are
kept for `othala txn list`.

Mutating commands take an exclusive lock on `~/.local/state/othala/othala.lock`, so a click in
the switcher and a command in a terminal run one after the other.

## 8. Component scope

### Hyprland
Hyprland configures in **Lua** as of 0.56, which is what Arch ships. `hyprland.lua` is the
entry point; `conf.d/*.lua` covers environment, monitors, input, behaviour, binds and rules.
Nothing in either sets a colour, a gap, a radius or a font: that is the theme's half.

`hyprland.lua` loads four things in this order, and the order is load-bearing:

1. the `othala` table, naming every command the binds run: `terminal`, `menu`, `lock`,
   `screenshot`, `session`, `notifications`, and the six media-key commands. `session` and
   `notifications` are empty by default, and the binds that use them are registered only when a
   backend fills them in — there is no standalone session menu to fall back to;
2. `generated/hypr-shell.lua`, the shell backend, which may replace those names. It comes
   before the binds because `hl.bind` captures a command when the bind is registered, so a
   later change would not reach a bind already made;
3. `require("./conf.d/*")`, then `generated/hypr-hardware.lua` and
   `generated/hypr-monitors.lua` (`othala display save`) and `~/.config/hypr/monitors.lua`
   (nwg-displays), then `~/.config/hypr/local.lua` for
   this machine's monitors and keyboard layout, which othala never writes;
4. `generated/hypr-theme.lua`, the appearance, last so that it wins.

Both generated files are loaded with `pcall(require, …)`, which makes their absence a no-op
rather than a config error, and paths carry the `.lua` suffix while wildcards do not, matching
Hyprland's own require tests. Each `require` is its own Lua scope: an error in one file does
not take the session down with it.

Keybind migration reference:
`~/.local/share/chezmoi/home/dot_config/sway/config.d/40-bind.conf.tmpl`. Mod4, vim-direction
focus and move, workspaces 1 to 10, the scratchpad (a special workspace under Hyprland) and the
resize mode (a submap) all carry over. Sway's tabbed and stacking layouts become Hyprland
groups; `focus mode_toggle` has no equivalent and is dropped.

### zsh
`ZDOTDIR=~/.config/zsh`, set from `~/.zshenv`. **No oh-my-zsh and no plugin manager at all**:
`zsh-autosuggestions`, `zsh-syntax-highlighting` and `zsh-completions` are Arch packages,
sourced directly from `/usr/share`. Nothing to update, nothing to vendor.

Numbered `conf.d/*.zsh` mirroring the fish layout being replaced: `20-gpg`, `30-node`,
`40-alias`, `45-tools`, `50-prompt`, `60-plugins`. PATH and exported environment move up into
`~/.zshenv`, so non-interactive shells get them too; `conf.d` is interactive-only. Port from
`~/.local/share/chezmoi/home/dot_config/private_fish/`: the conditional PATH blocks, the
GPG-agent-as-SSH-agent setup (`GPG_TTY`, `SSH_AUTH_SOCK` from `gpgconf --list-dirs`), fzf,
zoxide and eza integration, the `y` yazi-cd wrapper, and XDG history paths. fish abbreviations
become plain aliases.

**Install from the repositories, never from a vendor script.** `curl | sh` installers
(rustup, bun, deno, nvm and friends) append their own lines to whatever rc file they find.
Those files are symlinks into this repository, so an append edits tracked content. Three things
keep that from happening, in order:

1. every tool in `packages/*.json` comes from `pacman`, so the installers are never run;
2. `ZDOTDIR` means a naive append to `~/.zshrc` produces a stray file zsh does not read;
3. `othala doctor` reports both a stray `~/.zshrc` and any uncommitted change under `stow/`.

When a vendor installer is genuinely unavoidable, pass its opt-out (`rustup-init
--no-modify-path`, `fnm install --skip-shell`) and put the line it wanted into
`~/.config/zsh/conf.d/99-local.zsh`, which is machine-local and outside the repository.

### starship
Replaces tide: two lines, sparse, dotted connection to a right-hand side carrying the language
versions and a 12-hour clock. Style strings name roles from §3.2, never colours. The stowed
config ends with a fallback `[palettes.othala]` mapping each role to a terminal colour, so the
prompt is themed by the terminal palette before any theme is applied; from the `# othala:palette`
marker down is what the emitter replaces.

### Neovim
`init.lua`; `lua/core/{options,keymaps,autocmds}.lua`;
`lua/plugins/{lsp,completion,treesitter,ui,git,editor}.lua`; lazy.nvim with its lockfile
committed; `lua/theme.lua` reading the generated colours. No distribution: the reason for
avoiding caelestia applies equally to LazyVim.

Keep the habits from the current `init.vim`: `;` opens the file finder, `<C-h/j/k/l>` moves
between windows, relative numbers on, `F11` toggles spell. Drop vim-plug, NERDTree, lightline
and the manual gruvbox pinning.

`lazy-lock.json` is stowed, so `:Lazy update` writes straight into the working tree. That is
the point, and it is also why `othala doctor` reports uncommitted changes under `stow/` as a
note rather than a problem: after updating plugins, commit the lockfile.

### Terminal
foot is primary, including the `--server` plus systemd socket arrangement already in use.
ghostty is a documented drop-in: only the generated fragment differs.

### tmux
Port `tmux.conf` close to as-is: `C-a` prefix, vi mode keys, XDG plugin path
(`~/.config/tmux/plugins`), tpm, `resurrect` and `continuum`. Colours via fragment.

### git
Port `config` verbatim. The alias set is long and deliberate. Keep GPG signing and the
`includeIf gitdir:~/cwd/tud/` identity split.

### librewolf
Two stowed files, both at fixed paths in `~/.librewolf`, because a profile directory is named
`<random>.<profile>` and nothing inside it can be stowed. `librewolf.overrides.cfg` carries the
preferences LibreWolf's own `librewolf.cfg` reads at startup — portal file dialogs, hardware
video decoding, a new tab that is not a feed, and the
`toolkit.legacyUserProfileCustomizations.stylesheets` toggle the next file needs. It replaces
the `user.js` this section used to call for, which has nowhere to live. `chrome.css` is the
browser chrome itself, written entirely in `var(--othala-*)`; `emit/librewolf/` generates the
`userChrome.css` that defines those properties and imports it, into every profile
`profiles.ini` names (§2.2).

Extensions and search engines are documented rather than provisioned, in
`docs/23-browser.md`: both live inside the profile, they carry logged-in state, and installing
them from a manifest would mean either tracking profile data or driving a browser headlessly at
bootstrap. A checklist is the honest form. Profile data is never tracked, and no credential or
account setting is ever written to a tracked file.

### CLI toolbelt
eza, fzf, ripgrep, fd, zoxide, yazi, bat, btop, jq, croc, task, pass.

### Dropped, and why
chezmoi (replaced by a linker plus a CLI); fish, tide and fisher (replaced by zsh and starship);
Sway, swaylock, swayidle and the nwg-* tools (replaced by Hyprland, hyprlock, hypridle);
waybar as the default bar (moved to the deferred `minimal` backend); rofi (replaced by the
Quickshell launcher); the KDE and GNOME default-application scripts (no longer relevant);
Flatpak provisioning (unused on this target); and the bespoke Helium and Zen portable-upgrade
scripts with their systemd timers, since the AUR packages those browsers.

## 9. Packages and machine data

`packages/*.json`, one file per set: `base`, `desktop`, `dev`, and one per shell backend
(`shell-astral`, `shell-minimal`). Each splits `pacman` and `aur`. paru is the AUR helper,
installed by `othala bootstrap` when no helper is; `OTHALA_AUR_HELPER` overrides which one is
called.

`othala sync pkg` installs what is declared and missing, and never removes anything: it cannot
tell a package this repository used to declare from one installed by hand, so pruning would be
guesswork with root privileges. Given no set names it installs every set *except* the backends',
plus the installed backend's own — `othala shell use` owns that one, because installing every
backend's dependencies would defeat the point of having backends (§6).

Arch official repositories come first, and the AUR only when nothing official provides the
software: `ttf-rubik-vf` is currently the single AUR entry in the repository.

`packages/hardware.json` is the one file under `packages/` that is **not** a set. It is keyed by
vendor — `cpu.amd`, `cpu.intel`, `gpu.amd`, `gpu.intel`, `gpu.nvidia` — and `othala hardware`
installs the groups that match what it detected, which is why `othala sync pkg` never names it
and `sync pkg hardware` is refused. Official repositories only: a group that needed the AUR
could not be installed before a machine has a helper, so an `aur` key there is an error.

Detection reads `/proc/cpuinfo` for the CPU vendor and `/sys/bus/pci/devices/*` for every
display-class device's vendor, rather than calling `lspci`, which is not a declared package.
`OTHALA_HARDWARE=amd-cpu,amd-gpu` overrides it, as `OTHALA_OS_ID` overrides the distribution.
Three things follow from what it finds: those packages, the two generated `/etc` drop-ins (§2.4),
and `generated/hypr-hardware.lua`, which `hyprland.lua` requires between `conf.d` and
`local.lua`. On an AMD machine the last two are comments only, and that is the right answer —
amdgpu is in-tree, loads itself and needs no parameter; what matters there is `amd-ucode`,
`vulkan-radeon` and `MODULES+=(amdgpu)`.

`~/.config/othala/local.toml` holds per-machine state and is gitignored:

```toml
hostname = "thurisaz"
profile  = "laptop"          # laptop | desktop
theme     = "nocturne"        # the theme to apply when none is active yet

[overrides]                  # merged over the active theme (§3.4)
scheme = "daybreak-light"

[overrides.shape]            # >tweak lands here
radius = 4
blur   = false

[overrides.colors]           # forces one role, whatever the scheme says
primary = "#ff0066"

[packages]
extra = []
```

`othala theme set` and `othala theme unset` own the `[overrides]` and `[overrides.<table>]`
sections and nothing else in the file. The file is edited in place with `toml_edit`, so comments
and ordering survive everywhere, inside those sections included.

Presets live beside it, one file each in `~/.config/othala/presets/<name>.toml`, written by
`othala preset save` and outside the repository, because they name pictures on this machine.
A preset holds the look in full: the theme, the `[overrides]` sections as they were, the
wallpaper set with `othala theme wallpaper`, and under `split` each monitor's pick.

```toml
theme = "aurora"
wallpaper = "/home/me/.local/share/othala/wallpapers/wallhaven-ml3prm.jpg"  # when overridden

[screens]                    # under split
DP-2 = "/home/me/.local/share/othala/wallpapers/wallhaven-3qkggv.jpg"

[overrides]
wallpaper_mode = "split"

[overrides.shape]
radius = 16
```

This replaces the per-machine facts previously derived in `.chezmoi.yaml.tmpl`. Monitor
layouts are the exception: they live in `~/.config/hypr/local.lua` as `hl.monitor()` calls
(§8), because transliterating Hyprland syntax through TOML buys nothing — or in
`generated/hypr-monitors.lua`, which `othala display save` writes from what Hyprland is running,
so a layout arranged live (astral's displays settings) survives a reload, or in
`~/.config/hypr/monitors.lua`, which nwg-displays saves and Hyprland loads after it. `local.lua`
loads after both and wins.

`[update] require_signed = true` makes `othala repo pull` refuse a commit whose signature
`git verify-commit` does not accept (§10).

Secrets stay in `pass` backed by GPG, outside this repository. othala configures the GPG agent
(including `SSH_AUTH_SOCK` via `gpgconf`) and references secrets by path; it stores none.

## 10. Bootstrap

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/brewcoua/othala/-/raw/master/install.sh | sh
```

`install.sh` installs one file, and is kept small enough to read before piping it to `sh`: it is
the one piece of othala that runs unverified. It:

1. refuses to run as root, on a non-Arch system, or without sudo;
2. `pacman -S --needed git`;
3. downloads the latest release (or `OTHALA_VERSION`): the binary and `SHA256SUMS`, over https
   only;
4. checks the binary against `SHA256SUMS`, and runs the downloaded binary's `self version`, which
   must name the same release;
5. installs it at `~/.local/bin/othala`, with `oth` a link to it, by a rename in that directory,
   refusing a path pacman owns;
6. offers to run `othala bootstrap` when there is a terminal to ask on, and otherwise says to.

`othala bootstrap` then runs fifteen steps, each a command that exists on its own: `base`
(`git`, `base-devel`), `helper` (paru, built from source in a temporary directory, unless a
working AUR helper is installed), `checkout` (clone `OTHALA_REPO` into `OTHALA_ROOT`, default
`~/.local/share/othala/repo`, or fast-forward it), `packages`, `hardware` (what this machine's
CPU and GPU need, §9), `assets` (every wallpaper and
font), `links`, `plugins` (Neovim and tmux), `index` (render every theme), `theme` (the default or
the chosen one), `shell` (`astral` unless told otherwise), `system` (the root-owned files and
system units, §2.4), `services` (user units), `defaults` (the default applications for pictures and video, in
`~/.config/mimeapps.list`) and `login-shell` (`chsh` to zsh, last, so a failure
never leaves an account with an unusable shell). On a terminal it asks for the theme and the
backend and shows the plan before starting; `--theme`, `--shell` and `--yes` answer for it.

Progress is kept in `~/.local/state/othala/bootstrap.json`, so running bootstrap again resumes at
the first step that has not finished; `--from <step>` and `--only <step>` override that. The file
records the version that wrote it, and another version discards it: its steps are not these
steps. Every step being idempotent is what makes that cheap.

The greeter step is what makes the machine reachable without this repository: after the next
reboot `greetd` presents `tuigreet` on tty1 and starts the session with
`uwsm start -- hyprland.desktop`. It comes after the shell backend, because the session it
launches expects the backend to be there.

**Releases.** A `vX.Y.Z` tag builds `othala-x86_64-linux-musl` and `SHA256SUMS` in CI and
publishes them as a GitLab release, installable as soon as the pipeline finishes. `SHA256SUMS`
comes from the same release as the binary, so it catches a corrupted or half-published download,
not a tampered one: the binary is trusted as far as the GitLab release is.

`othala self update` applies the same checks as `install.sh`: the checksum, a version newer than the running one (unless `--to` names one), and a self-test of the
new binary before it is renamed over the old. A binary pacman owns is never replaced.

**Migrating from the bash CLI.** A machine set up before the Rust CLI has
`~/.local/bin/othala` as a link into the checkout's old `bin/`, which no longer exists. Running
the new `install.sh` once replaces the link with the binary; `othala doctor` reports a leftover
link and says so.

## 11. Documentation set

| File | Covers |
|---|---|
| `docs/00-arch-install.md` | Installing Arch from the ISO through to first boot, ending at the single `curl … \| sh` line. |
| `docs/01-bootstrap.md` | What `install.sh` and `othala bootstrap` do, environment variables, re-running, recovery. |
| `docs/02-stow.md` | Package layout, the three file categories, conflicts and backups, adding and removing a package. |
| `docs/10-themes.md` | Theme schema, role vocabulary, adding a theme, scheme or emitter, colours from the wallpaper, several monitors. |
| `docs/11-switcher.md` | Using the switcher, and how one click reaches every application. |
| `docs/12-shell-backends.md` | Backend anatomy, switching, writing a new one. |
| `docs/20-hyprland.md` | Keybind map, monitor configuration, window rules. |
| `docs/21-shell-env.md` | zsh layout, starship, foot, tmux, the toolbelt. |
| `docs/22-neovim.md` | Structure, plugin set, LSP servers, keymaps. |
| `docs/23-browser.md` | librewolf preferences and their rationale, extensions, theming. |
| `docs/24-agents.md` | opencode and Claude Code: shared rules and skills, subagents, permissions. |
| `docs/90-maintenance.md` | `othala update`, `doctor`, snapshots and rollback, transactions, assets, plugins, releases, the static checks. |
| `docs/91-troubleshooting.md` | Failure modes with symptoms and recovery. |
| `docs/99-migration.md` | chezmoi to othala, fish to zsh, Sway to Hyprland mapping tables. |

## 12. Conventions and checks

Rust (`cli/`): edition 2024 on the pinned toolchain, `cargo fmt`, `cargo clippy --all-targets
-- -D warnings` with `pedantic`, no `unsafe`, and no `unwrap` in library code. `clippy.toml` bans
`std::fs`, `std::process::Command` and their kin outside `cli/src/sys/`, which is the only module
that touches the OS; everything else plans changes and hands them to `txn`. `cargo deny` checks
advisories, licences and sources, and `Cargo.lock` is committed.
Shell (`install.sh`, `.ci/`): `set -eu`, shellcheck clean (`shellcheck -x`), `shfmt -i 4`
formatted, functions over inline blocks. zsh is exempt from both, because shellcheck has no zsh
mode and shfmt formats zsh as though it were bash, mangling constructs like
`(( $+commands[x] ))`; `zsh -n` stands in for them.
Naming: kebab-case files, `lower_snake` shell functions, `OTHALA_*` environment prefix.
Commits: conventional-commit prefixes, matching the existing `init:` style.

### 12.1 Running the checks

`.pre-commit-config.yaml` is the gate and `.ci/check.sh` runs it over every file. The checks
run before a commit rather than after a push, so the feedback is immediate and nothing broken
leaves the machine. `.gitlab-ci.yml` runs the same entry point on a runner, in a clean Arch
container — a second opinion, not the thing that decides whether the work is good. The gate is
here, and the pipeline exists so that a machine without the hooks installed cannot push
something the hooks would have caught.

```sh
uv tool install pre-commit   # git hooks need pre-commit on PATH, so install it
pre-commit install           # installs both the pre-commit and pre-push hooks
.ci/check.sh                 # everything, over every file, at any time
```

`.ci/check.sh` falls back to `uvx pre-commit` when pre-commit is not installed, so a fresh
checkout can be checked with nothing but `uv` present.

Hooks from other repositories are pinned by revision and are pure Python, so pre-commit builds
their environments without a toolchain: whitespace and JSON hygiene, broken and destroyed
symlinks, shebang and executable-bit agreement, `shellcheck -x`, `shfmt -i 4`. The Rust checks
— `cargo fmt --check`, `cargo clippy` and `cargo test` — are local hooks, so they need the
toolchain `cli/rust-toolchain.toml` pins; the pipeline adds `cargo deny`.

### 12.2 The repository's own checks

| Script | What it protects |
|---|---|
| `.ci/check-zsh.sh` | zsh parses, since shellcheck and shfmt cannot read it |
| `.ci/check-lua.sh` | Lua parses. Hyprland and Neovim only report a syntax error when the session or the editor next starts, which is the worst possible moment |
| `.ci/check-qml.sh` | QML parses. A backend that will not parse is a session with no bar, no launcher and no way to lock. Syntax only: qmllint cannot resolve Quickshell's modules, so its semantic warnings are all false and are filtered out. Skips loudly when qmllint is absent |
| `.ci/check-colours.sh` | §1's rule: no colour literal in a tracked config. Comment-only lines are exempt, since a colour in a comment documents the contract rather than setting anything |
| `.ci/check-themes.sh` | Every scheme resolves through the engine's own resolver; every theme names a scheme, a wallpaper and fonts that exist; the manifest and the themes agree about each other |
| `.ci/render-themes.sh` | Every emitter renders every theme, into a throwaway `HOME` with the reload hooks pointed at throwaway directories so a running session is never touched |
| `.ci/check-categories.sh` | §2.2's table and `stow/` agree: no application in two categories, every stowed or hybrid one has a package, every package is named by the table, and no generated one has a package. A stowed file an emitter also writes is a theme switch clobbering tracked content |
| `.ci/check-links.sh` | Every relative link in the documentation points at a file that exists. Nothing else notices a renamed file, and a dead link in a repository whose purpose is rebuilding a machine from its own instructions is worse than no link |

`.ci/render-themes.sh` is the smoke test this section used to describe. It checks that every
fragment is written and non-empty, that foot receives 8 regular and 8 bright colours, that
Neovim and LibreWolf receive all 34 roles, that each Qt palette is exactly 20 colours long —
the file is positional, so a short line recolours widgets at random rather than failing — that
both Lua fragments parse and that starship accepts the configuration. It creates a LibreWolf
profile in the throwaway `HOME`, since that emitter writes nothing without one. A theme that
matches its colours to a wallpaper is skipped, loudly, when matugen or the wallpaper file is
absent. Every theme is applied once more under each backend that ships emitters (§6.2), so a
theme cannot become unrenderable under a backend nobody has installed on the machine running the
check; a generated `.jsonc` has its comment banner stripped and is parsed as JSON. Both scripts
drive the CLI itself (`cli/target/debug/othala`, built first, or `OTHALA_BIN`), so they check
the engine that ships rather than a copy of its rules.

## 13. Roadmap

Each phase has an explicit completion condition.

| Phase | Done when | Status |
|---|---|---|
| 0. Scaffold and CLI | `othala link`, `unlink`, `doctor` work against one trivial stow package | done |
| 1. Shell environment | zsh, starship, tmux, git, Neovim and the toolbelt usable on a fresh machine | done |
| 2. Hyprland and theme engine | `othala theme use` changes colours across Hyprland, foot, tmux and Neovim | done |
| 3. astral | Bar, launcher, notifications and lock run as the daily shell | done |
| 4. Switcher | A theme change from inside the shell repaints without a restart | done |
| 5. Theme library | Three or four complete themes over the existing wallpaper collection | done |
| 6. Browser, GTK, Qt | Application chrome follows the active theme | done |
| 7. minimal backend | `othala shell use minimal` works with no edit outside `shells/` | done |
| 8. Docs and CI | Every file in §11 exists; CI gates every rule in §12 | done |
| 9. Bootstrap | `install.sh` takes a fresh Arch install to a working desktop unattended | done |
| 10. Rust CLI | One binary replaces `bin/`, `lib/` and the emitter scripts, with the same contracts, transactional changes, self-update and `othala diff` | done |

Every command in §7, and every file listed in §11 and §12.2, exists. Phase 9 was not in the original plan:
it is the work §10 always specified, split out once phase 8 made clear that the documentation
was describing a script that did not exist.

Phase 9 also closed a gap the plan never noticed. Nothing anywhere installed a display manager,
so a machine provisioned exactly as specified booted to a TTY and had no way to start a
Hyprland session at all. `system/`, `othala system` and §2.4 are the answer, and the shape of
the answer — one root-owned file, copied rather than linked — is why it needed a section of its
own rather than a line in §10.

Phase 10 replaced the bash CLI once it had outgrown what bash does safely: hooks ran through
`sh -c`, a `die` inside `$(…)` only ended a subshell, the `local.toml` writer dropped comments,
and updating the CLI meant pulling the checkout it ran from. The Rust CLI was built beside the
bash one and held to it — the linker against stow's own plan, every emitter byte for byte against
its script for every theme — before the scripts were deleted.
