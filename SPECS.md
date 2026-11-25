# othala configuration specification

`othala` (ᛟ: ancestral estate, inheritance, the homestead) is the single source of truth for
dotfiles, configuration, scripts and documentation across every machine its owner runs. Machines
are named for runes (`thurisaz` is the laptop); othala is the estate they are provisioned from.

This repository is the data half: the dotfiles, package lists, presets, schemes, emitters, assets
and root-owned files that the `othala` binary applies, and the documentation of them. It is
`OTHALA_ROOT`. Three repositories make up othala, one owner each, and each document below lives in
the repository that owns the thing it describes:

| Repository | Holds | Specification |
|---|---|---|
| [`othala/cli`](https://gitlab.com/futharkd/othala/cli) | the Rust binary, `install.sh`, the CLI-shell contract | [docs/cli.md](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md) and [docs/contract.md](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/contract.md) |
| `othala/config` (this one) | the data, at `~/.local/share/othala/config` | this file |
| [`othala/shell`](https://gitlab.com/futharkd/othala/shell) | the Quickshell desktop `astral`, at `~/.local/share/othala/shell` | [docs/astral.md](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md) |

**Status: implemented.** The binary, the linker, the shell environment, the theme engine and its
emitters, astral and its Settings app, the preset library, the documentation, the static checks and
`install.sh` all exist and work: `install.sh` puts one binary on a fresh Arch or Fedora install,
`othala bootstrap` prepares an Arch machine's system layer, and `othala setup` takes it from there
to a desktop whose entire theme changes from inside the shell. §13 tracks what is done. Read this document before adding a file to this repository.

Sections that moved to another repository keep their number here, as a one-line link, so a
reference such as "§2.2" means the same thing everywhere.

Target platform is **Arch Linux with Hyprland**. The `tools` layer (shell, editor, terminal tools,
Claude Code) also runs on **Fedora**, without the desktop. The previous generation of this setup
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

**Modular.** Components swap independently. The shell backend, the preset, the terminal and the
launcher are separate axes.

**Shape is hand-written and linked; appearance is generated and included.** No tracked config
file contains a hex colour, a corner radius, or a font name. See §2 and §3.

**One resolved theme state, two front-ends.** See §3 and the [Settings app](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md#settings-app).

**Idempotent.** Every command is safe to re-run. Re-running with nothing drifted changes
nothing and exits zero.

**Declarative data, dumb templates.** Behaviour lives in JSON under `presets/`, `schemes/`,
`assets/` and `modules/`, and what each application is told lives in a template under a module's `emit/`.
The binary only applies them: no preset, package or application is named in its code.

**Everything preinstalled.** `othala setup` installs every preset, scheme, wallpaper and font. A preset
switch never downloads, installs, or waits.

**Bootstrappable.** One `curl … | sh` on a bare Arch install, then `othala bootstrap` and `othala setup`
(on Fedora, `othala setup` alone), with no toolchain prerequisite beyond what the distribution's
package manager provides. The binary is prebuilt by CI; nothing
compiles on the machine being set up.

**No secrets.** The repository commits none, ever. Secrets live in `pass` backed by GPG.

Non-goals: this is not Nix, not a framework for other people, not a general multi-distro tool (Arch, and Fedora for the `tools` layer), and not a
secret store.

## 2. Repository layout and the link layer

```
config/                          # OTHALA_ROOT
├── SPECS.md  README.md
├── othala.toml              # which binary versions this checkout needs
├── modules/<layer>/<name>/  # the unit a user selects; layers: system, desktop, tools
│   ├── module.json          # label, description, requires, install recipes, emitters, service
│   ├── README.md            # the description, and links to the docs that cover the module
│   ├── home/                # linked into $HOME, mirroring it: home/.config/foot/foot.ini
│   ├── merge/               # JSON files merged into $HOME's, key by key, for programs that rewrite their own
│   └── emit/<app>/          # emitters, rendered only while the module is enabled
├── presets/<name>/preset.json   # the switchable unit
├── presets/defaults.json     # optional: keys every preset shares (§3.1)
├── schemes/<name>.json      # colour schemes, shared between presets
├── assets/
│   ├── wallpapers.json
│   └── fonts.json
├── system/                  # root-owned files, copied with sudo, never linked
│   └── etc/
│       ├── greetd/config.toml
│       ├── pam.d/greetd
│       ├── default/grub
│       ├── default/grub-btrfs/config
│       ├── snapper/configs/root
│       ├── conf.d/snapper
│       ├── snap-pac.ini
│       └── pacman.d/hooks/95-grub-mkconfig.hook
├── docs/
├── .pre-commit-config.yaml  # the static checks, and the hooks that run them
└── .ci/                     # check.sh plus one script per repository-specific check
```

The shell backends are not here: `shells/<name>/` (the profile and its stow directory) is in the
shell repository, which is `OTHALA_SHELL_ROOT`. The binary is not in either checkout and is not
linked from them: `install.sh` puts the released binary at `~/.local/bin/othala`, with `oth` a
link to it, and `othala self update` replaces it from the next release. Each checkout is data the
binary reads. `othala.toml` here says which binary this checkout works with (`cli`) and which
data layout it has (`schema`, now 6); every command checks it, and the mechanics are in the
[CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md).

A module is one directory holding everything one piece of configuration needs. The layer is a
directory, not a field, and decides where a module runs: `system` and `desktop` on Arch only,
`tools` on Arch and Fedora. A module also runs only where one of its `install` recipes applies, so a
`tools` module with an `arch` list and nothing for Fedora is not offered there. A module's name is its identity across layers, so two modules with the
same name in different layers are an error.

```
modules/tools/nvim/
├── module.json
├── README.md
├── home/.config/nvim/…
└── emit/nvim/{emit.toml,theme.lua.j2}
```

`module.json` has these fields; `home/` and `emit/` are optional:

| Field | Meaning |
|---|---|
| `label` | A few words, shown next to the name by `othala module list` |
| `description` | Shown by `othala module show` |
| `requires` | Other modules; enabling a module enables what it requires |
| `install` | Recipes. Every one that applies on the machine runs, in list order; the kinds are below |
| `emit` | The emitters under `emit/` this module owns, by directory name |
| `service` | A user unit the module ships, or `null` |

**Recipes.** An `install` entry is an object with a `kind`; unknown fields are refused. `distros`
(`["arch"]`, `["fedora"]`) limits a recipe to those distributions; without it, a recipe applies
everywhere. How each runs, and what is verified, is in the
[CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#recipes).

| Kind | Fields |
|---|---|
| `pkg` | `arch` and `fedora`, each a list of a package name or `{"name": "…", "aur": true}`. Applies where its list for the machine's distribution is not empty. `aur` is Arch only; on a `fedora` entry the manifest is refused (§9) |
| `npm` | `packages`: npm package names, no version. `prefix`: where to install, under `~/`, default `~/.local`. `distros` |
| `git` | `url` (https) and `dest` (under `~/`): a shallow clone. `distros` |
| `repo` | `fedora`: the https URL of a dnf `.repo` file. Fedora only |
| `release` | A binary or archive from its publisher; fields below |

A `release` names the latest version, the download, where it lands and what points at it:

| Field | Meaning |
|---|---|
| `version` | An https URL whose body is the version, or `{"github": "owner/repo"}` for that repository's latest release |
| `url` or `asset` | Exactly one. `url` is the download; `asset`, with a GitHub `version`, names an asset of the release. Templates over `{version}` (without a leading `v`), `{tag}` and `{platform}` |
| `platforms` | `uname -m` to the publisher's name for it: `{"x86_64": "linux-x64", "aarch64": "linux-arm64"}` |
| `dest` | Under `~/`, ending in a name that contains `{version}`: one directory (an unpacked `.tar.gz`, `.tar.xz` or `.zip`) or file (a plain download, or a gzipped binary `.gz`) per version |
| `links` | Path under `~/` to what it points at, `{dir}` (`dest`) or `{dir}/path` in an archive; at least one. The previous version is removed once they point at the new one |
| `verify` | Where the sha256 comes from; omit it for a GitHub release that publishes a `digest`, which is then used |
| `distros` | As above |

`verify` is `{"manifest": {"url", "signature", "key", "fingerprint", "checksum"}}`, a JSON manifest
with a detached gpg signature, checked against the pinned 40-digit `fingerprint` in a temporary
keyring, with `checksum` the dotted path to this platform's sha256 in it; or `{"checksums": "<url>"}`,
a checksum file published with the release. A recipe with neither and no GitHub digest installs, and
othala warns that the download is unverified. Nothing is pinned to a version in a module: a new
upstream release needs no commit here. The shape `tools/claude` uses:

```json
{
  "kind": "release",
  "version": "https://downloads.claude.ai/claude-code-releases/stable",
  "url": "https://downloads.claude.ai/claude-code-releases/{version}/{platform}/claude",
  "platforms": { "x86_64": "linux-x64", "aarch64": "linux-arm64" },
  "dest": "~/.local/share/claude/versions/{version}",
  "links": { "~/.local/bin/claude": "{dir}" },
  "verify": { "manifest": { "url": "…/{version}/manifest.json", "signature": "…/{version}/manifest.json.sig",
                            "key": "…/keys/claude-code.asc", "fingerprint": "<40 hex digits>",
                            "checksum": "platforms.{platform}.checksum" } }
}
```

The real file spells the URLs out and pins Anthropic's fingerprint.

The enabled modules are `[modules] enabled` in `~/.config/othala/local.toml` (§9). While it is
absent, every module the platform runs is enabled. `othala module list|show|add|rm` manages it;
`link`, `unlink`, `sync pkg` and `theme reapply` act on the enabled modules, and `link` and
`sync pkg` also take module names.

The checks under `.ci/` need an `othala` binary: set `OTHALA_BIN` or put one on `PATH`. They print
the same `info:`, `warn:` and `error:` prefixes as the binary, through `.ci/lib.sh`.

### 2.1 How linking works

How `othala link` links each enabled module's `home/` into `$HOME` (never folding, never adopting, idempotent,
`unlink` removing exactly its own links) is specified in the [CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#the-linker).
What this repository owes the linker is §2.2: every application in exactly one category.

### 2.2 Three categories of config file

Every managed application falls into exactly one category. Placing an application in the wrong
one either breaks theme switching or clobbers a tracked file, so the classification is part of
the contract.

| Category | Meaning | Applications |
|---|---|---|
| **Stowed** | Hand-written, symlinked from a module's `home/`, never rewritten by othala | `git`, `zsh`, `claude`, `searxng`, `wireplumber` |
| **Hybrid** | Hand-written and linked from a module's `home/`, includes a generated fragment by absolute path | `hypr`, `foot`, `tmux`, `starship`, `nvim`, `bat`, `librewolf`, `task`, `mpv`, `pi` |
| **Generated** | Config format has no include mechanism; the emitter writes the whole file into `~/.config/<app>/` and no module has a `home/` for it | `hyprpaper`, `mako`, `gtk-3.0`, `gtk-4.0`, `qt5ct`, `qt6ct`, `fuzzel`, `hyprlock`, `btop` |

The table names applications, not modules. An application's `home/` is in the module of the same
name, except `hypr`, whose files are in the `hyprland` module; its emitters are in the module
that lists them under `emit`. `hyprland` owns the `hypr`, `hyprlock`, `hyprpaper`, `mako`,
`fuzzel`, `gtk` and `qt` emitters; every other emitter sits in the module of its application.
`yazi`, `theme`, `shell`, `documents`, `plasma` and the `system` layer have no `home/`; `plasma`
merges into its rc files and copies its look-and-feel package (Plasma refuses one made of links).

Several entries have moved since this table was first written, all for the same reason — the
category follows what the application's own configuration can do, not what would be tidy.
`.ci/check-categories.sh` holds the repository to the table: it fails when an application
appears twice, when a stowed or hybrid one has no module with a `home/`, when a module's
`home/` is not named here, or when a generated one has a `home/` — which would mean an emitter writing
straight through a symlink into this repository.

`librewolf` is hybrid with the inclusion running backwards. A LibreWolf profile directory is
named `<random>.<profile>`, so nothing inside it has a path a module's `home/` could target: the generated
`userChrome.css` is what lands in the profile, and it `@import`s the hand-written
`~/.librewolf/chrome.css` that the module's `home/` does own. Shape stays tracked and appearance stays
generated, which is what §1's rule asks for; only the direction differs.

Kvantum was listed as generated and is not managed at all. A Kvantum theme is a palette *and*
an SVG sheet, so generating one from a theme would mean vendoring SVGs to recolour — the kind of
dependency this repository exists without (§1). qt5ct and qt6ct with the Fusion style give full
palette control and carry no asset, which is what the `qt` emitter writes.

`btop` and `bat` both find their theme by name in a directory of their own rather than by a
path in a config file, so their emitters write into `~/.config/btop/themes/othala.theme` and
`~/.config/bat/themes/othala.tmTheme`. That difference in mechanism is not what separates them.
`bat` is hybrid: its configuration is hand-written, linked, and says `--theme="othala"` — an
include by name. `btop` is generated and its module has no `home/` at all, because btop rewrites its
entire configuration file when it exits: a symlinked `btop.conf` would write every setting
changed in its menu back into this repository. `color_theme = "othala"` is set once, by hand,
and btop preserves it across its own rewrites.

`yazi` was listed as stowed and is not managed. It runs on its defaults; the only thing othala
supplies is the `y` shell function that changes directory on exit (§8).

Root-owned files are outside this classification too, for a different reason: they are not in
`$HOME` and are not symlinks at all (§2.4).

Shell backends are outside this classification. Their configuration lives in the shell
repository, under `shells/<name>/stow/`, and their appearance comes from the resolved state
directly ([Settings app](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md#settings-app)), so neither a module's `home/` nor the table above owns them.

A backend may take over an application listed above. `astral` is its own notification daemon,
its own launcher and its own lock screen, so `mako`, `fuzzel` and `hyprlock` must not run
alongside it. Their emitters still render — they are the fallback when no backend is installed —
but the backend names what it replaces in
its `profile.json`, and `othala doctor` reports any of them found running. Two notification daemons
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

Specified in the [CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#conflicts-and-backups): `othala link` moves anything in
its way to `~/.local/state/othala/backup/<timestamp>/` before it links.

### 2.4 Root-owned files

Everything above lives in `$HOME` and is a symlink into the checkout. `system/` is the one
exception, and `othala system` is the command that installs it — `othala hardware` writes two
generated files under `/etc` as well, at the end of this section:

```
system/etc/greetd/config.toml                   →  /etc/greetd/config.toml
system/etc/pam.d/greetd                         →  /etc/pam.d/greetd
system/etc/default/grub                         →  /etc/default/grub
system/etc/default/grub-btrfs/config            →  /etc/default/grub-btrfs/config
system/etc/snapper/configs/root                 →  /etc/snapper/configs/root
system/etc/conf.d/snapper                       →  /etc/conf.d/snapper
system/etc/snap-pac.ini                         →  /etc/snap-pac.ini
system/etc/pacman.d/hooks/95-grub-mkconfig.hook →  /etc/pacman.d/hooks/95-grub-mkconfig.hook
system/etc/modules-load.d/i2c-dev.conf          →  /etc/modules-load.d/i2c-dev.conf
system/etc/firewalld/zones/*.xml                →  /etc/firewalld/zones/
system/etc/firewalld/services/t3code.xml        →  /etc/firewalld/services/t3code.xml
```

The tree mirrors `/`, so a file's destination is its path with `system/` removed. Files are
**copied with sudo, never symlinked**. A root process must not take its configuration — and in
greetd's and GRUB's case its command line — from a directory the invoking user can write: a
symlink there would turn "edit a file in your own checkout" into "run anything you like as
root, before anyone has logged in or after the next reboot". The copy costs one command after a
`git pull`; the link would cost the boundary between the user and root.

`othala system` compares before it copies, so re-running it is a no-op. A destination that
exists and differs is moved to `~/.local/state/othala/backup/<timestamp>/` first, exactly as
the link pre-pass does ([§2.3](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#conflicts-and-backups)), because a file already there is either the package's own default
or an edit made on this machine, and neither should vanish. Files land `0644 root:root`. There
is no per-file mode table: none of these holds a secret, and adding the machinery before a file
needs it would be machinery for nothing.

Six are in their package's `backup=()` array — `/etc/greetd/config.toml`, `/etc/pam.d/greetd`,
`/etc/default/grub`, `/etc/default/grub-btrfs/config`, `/etc/conf.d/snapper` and
`/etc/snap-pac.ini` — so pacman writes a `.pacnew` beside them on upgrade instead of replacing
them. That is the intended behaviour and the reason to check `pacdiff` after upgrading any of
those packages, not a conflict to resolve. The rest are not any package's file:
`/etc/snapper/configs/root` is generated once by `snapper -c root create-config /` and then
owned by this repository, and the pacman hook, the module list and the firewalld zones and
service are othala's own.

The greeter is also the one screen that cannot follow the theme. It runs before any user
session exists, so it has no access to the resolved state, no fragments to include, and no way
to be reloaded when a theme changes — which is why `system/etc/greetd/config.toml` is
hand-written, contains no colour, and is not a category in §2.2.

Nothing in `system/` is a §2.2 category, and that is deliberate rather than an omission.
`.ci/check-categories.sh` cross-checks every row of that table against the modules' `home/` directories, so
a category for the boot stack would fail the check, correctly: these files are not linked, do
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
| `firewalld.service` | the host firewall. Without it t3code, which listens on every address, is open to any network the machine joins. Zones and services are `system/etc/firewalld/`; firewalld rejects incoming traffic the zone does not allow, which is why `ssh` is allowed over NetBird only |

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

`othala snapshot <command…>` and the `othala update` loop are specified in the
[CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#snapshots). The snapper policy they rely on is
`system/etc/snapper/configs/root` (§2.4).

## 3. The theme model

The look of the machine is one resolved state built from a **preset** plus individually set
**scheme**, **wallpaper**, **shape** and **fonts**. Four presets ship in `presets/`, read-only;
a user's own presets (§9) hold a look saved from the current state. Switching a preset is meant
to read as a different rice, not a recolour. Bar layout is not part of the model: it lives in
the shell's own settings.

### 3.1 Preset schema

```jsonc
// presets/nocturne/preset.json
{
  "name": "Nocturne",
  "scheme": "nocturne-dark",        // schemes/nocturne-dark.json; carries the light/dark variant
  "match_wallpaper": false,         // true derives the accent roles from the wallpaper (§3.3)
  "wallpaper": "wallhaven-og3p6m",  // id in assets/wallpapers.json
  "shape": {
    "radius": 14,                   // px, corner rounding
    "gap": 8,                       // px, window and widget gaps
    "border": 2,                    // px, border width
    "blur": true,
    "opacity": 0.94
  },
  "fonts": {
    "ui": "Rubik",
    "size": 13                      // "mono" comes from presets/defaults.json
  }
}
```

`presets/defaults.json`, when present, is a partial preset merged *under* every `preset.json`:
objects merge key by key, the preset wins, and anything else is replaced. Everything downstream
sees the merged result, so a key that every preset repeats lives there once (today
`fonts.mono`); a preset that differs sets it again. The file is not a preset, and
`othala theme check` still requires each preset to be complete once merged.

`layout` (bar edge, density, dock, modules, screens) is not in a preset or in the resolved
state. The shell keeps it in its own settings; the `fuzzel` and `mako` emitters, the only
templates that read it, use constants (14 launcher lines, notifications at the top right).

`shape` and `fonts` are not decoration for the shell alone. They reach Hyprland (rounding,
gaps, blur, border width), GTK and Qt (font, corner radius), and the terminal (font family and
size). An emitter that ignores them produces a look that only half applies.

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

A scheme missing a role fails CI (§12.2) rather than falling back silently. A silent fallback
produces an unreadable widget somewhere nobody looks.

### 3.3 Two colour sources, one output

Every preset names a curated scheme. `"match_wallpaper": true` additionally runs
[matugen](https://github.com/InioX/matugen) over the preset's wallpaper and overlays the result
onto that scheme. Emitters never learn which was used, and no emitter branches on it. The
Settings app exposes this as the "Match wallpaper" switch on its Appearance page.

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
presets/defaults.json, under presets/<name>/preset.json
  → [overrides] from ~/.config/othala/local.toml, merged over the preset
    → schemes/<scheme>.json, optionally overlaid with matugen(wallpaper)
      → [overrides.colors] from local.toml
        → ~/.local/state/othala/theme.json      (canonical resolved state)
```

Overrides are merged into the preset *before* the scheme is read, so `[overrides] scheme = …`
picks a different scheme and `[overrides.shape] radius = 4` reshapes every preset on this
machine. `[overrides.colors]` is applied afterwards, since it overrides the scheme's output
rather than the preset's input.

`theme.json` in the state directory is the only thing downstream consumers read:

```jsonc
{
  "schema": 2,
  "preset": "nocturne", "name": "Nocturne",
  "scheme": "nocturne-dark", "variant": "dark", "match_wallpaper": false,
  "wallpaper": { "id": "wallhaven-og3p6m", "path": "/…/wallhaven-og3p6m.jpg", "override": false,
                 "mode": "duplicate", "screens": {} },
  "colors": { "base": "#0e1119", … , "ansi15": "#eef1fa" },   // every role, resolved to hex
  "shape": { … }, "fonts": { … },
  "applied_at": "2026-09-23T13:11:35Z"
}
```

`schema` versions the file for its readers, so a shell can tell a state file it does not
understand from one it does; `themes.json` carries the same field. It is not `schema` in
`othala.toml`, which versions this repository's layout.

`wallpaper.override` records that the path came from `othala theme wallpaper <file>` rather than
from the preset, so `othala theme reapply` keeps it instead of snapping back. `wallpaper.mode` and
`wallpaper.screens` say what each monitor shows (§5.1); `path` stays the one picture colours are
matched to.

Resolution fails loudly. A scheme missing a role, a role naming a palette key that does not
exist, a resolved colour that is not `#rrggbb`, a wallpaper id absent from the manifest, or a
preset missing `shape` or `fonts` each abort before anything is written.

### 3.5 Emitters

`modules/<layer>/<module>/emit/<app>/` holds one emitter: an `emit.toml` naming the files it writes and how the running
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
| `gtk` | `~/.config/gtk-{3,4}.0/settings.ini` and `gtk.css` | `gsettings set` poke, which the portal broadcasts to running applications |
| `qt` | `~/.config/qt{5,6}ct/qt{5,6}ct.conf` and `colors/othala.conf` | none: Qt offers no way to push a palette into a running process; restart |
| `mako` | `~/.config/mako/config` | `makoctl reload` |
| `kde` | `~/.local/share/color-schemes/Othala.colors` and `OthalaAlt.colors` (one template, two names), and the fonts, icon theme and cursor merged into `~/.config/kdeglobals` and `kcminputrc` (`merge = "kconfig"`) | `plasma-colorscheme`, then `kwin-reconfigure`: running Qt applications repaint; GTK ones follow through kde-gtk-config |
| `fuzzel` | `~/.config/fuzzel/fuzzel.ini` | none: read at launch |
| `hyprlock` | `~/.config/hypr/hyprlock.conf` | none: read at launch |
| `btop` | `~/.config/btop/themes/othala.theme` | none: read once at startup, so a running instance keeps the colours it started with |
| `bat` | `~/.config/bat/themes/othala.tmTheme` | `bat cache --build`, which compiles the theme into the cache bat actually reads |
| `librewolf` | `<profile>/chrome/userChrome.css`, one per profile in `profiles.ini` | none: parsed when a window opens; restart |
| `task` | `generated/taskrc`: Taskwarrior's `dark-16` or `light-16` theme, so its colours come from the terminal palette | none: read on every run |
| `mpv` | `generated/mpv.conf`: the OSD font and colours, and uosc's | none: read at start |
| `pi` | `~/.pi/agent/themes/othala.json`, the theme the `pi` module's settings select by name | none: Pi hot-reloads it |

There is deliberately no emitter for hardware either. `generated/hypr-hardware.lua` changes when
the machine's GPU does, not when the theme does, and emitters run on every theme switch; it is
written by `othala hardware`, as `hypr-shell.lua` is by `othala shell use` (§2.4, §9).

There is deliberately no emitter for the shell. A backend reads
`~/.local/state/othala/theme.json` itself, so a fragment rendered for it would be a second copy
of the file it is already watching, stale between the two writes ([apply path](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md#applying-a-look)).

A tools module does not `requires` `theme`: it works on a machine without the theme module, where
nothing renders its emitter. For the five whose generated file the application includes
or selects unconditionally (`foot`, `task`, `mpv`, `bat`, `pi`), an `[[output]]` may name a `fallback`, a file in the
same `emit/<app>/` directory. When `link` or `module add` finds the output path missing, it writes
the fallback there and runs the emitter's reload hooks; a rendered theme overwrites it, and an
existing output is never touched. The fallbacks are the default preset's (`nocturne`) rendering,
committed with a header comment saying so. Regenerate one by hand: `othala preset use nocturne` in a
throwaway HOME with that module enabled, copy the output over the fallback, and swap the generated
header for the fallback's comment. `pi`'s fallback is JSON, which has no comments, so it has no header and
its `emit.toml` says what it is.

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
path = "modules/tools/starship/home/.config/starship.toml"
until = "# othala:palette"                 # only the lines before this one

[[output]]
path = "{{ paths.generated }}/foot.ini"    # itself a template; must be absolute
template = "foot.ini.j2"
each = "librewolf-profile"                 # optional: one output per profile, or "preset"
vars = { tool = "qt5ct" }                  # optional: extra template values

[[reload]]
hook = "tmux"                              # a built-in hook, never a command
```

Templates see the resolved state (§3.4) as it is, plus `c` (the colours), `alpha`,
`icon_theme`, `gtk_prefer_dark`, `color_scheme`, `paths` (`generated`, `config_home`, `home`)
and `input`; the `hex` filter drops a colour's `#`, `rgb` writes it as decimal `r,g,b`, and `header(prefix)` writes the "generated by
othala" banner. Undefined values are errors, so a missing role fails the render instead of
writing an empty string, and templates can neither read files nor run anything. An output may
not land in the checkout or `/etc`.

Reloads are built into the CLI, never a command from the spec: `hyprctl-reload`, `hyprpaper`,
`tmux`, `nvim`, `gsettings`, `bat-cache`, `makoctl`, `kwin-reconfigure`, `plasma-colorscheme`
(alternates the `Othala` and `OthalaAlt` schemes, since re-applying the active name does nothing),
`plasma-wallpaper` (the theme's wallpaper: its package, or the image when it is in none), and
`signal` with a `process`
and a `signal`. A reload hook must succeed when the application is not running: a theme switch cannot
fail because nothing was listening. Every output of every emitter is rendered before anything is
written, and then all of them are written in one transaction, so a template that fails leaves
every file as it was. `othala emit <app>` renders one emitter on its own.

### 3.6 The library

Four presets ship, chosen to span the axes the schema exposes rather than to be four variations on
one idea. A fifth should earn its place the same way: by being the first preset to demonstrate
something.

| Preset | Scheme | Colours from | Shape |
|---|---|---|---|
| `nocturne` | `nocturne-dark` | the scheme | radius 14, gap 8, border 2, blurred |
| `daybreak` | `daybreak-light` | the scheme | radius 10, gap 10, border 1, opaque |
| `aurora` | `nocturne-dark` | **the wallpaper** (matugen) | radius 25, gap 10, no border, blurred |
| `ember` | `ember-dark` | the scheme | radius 4, gap 4, border 1, blurred |

`aurora` is the flagship: astral's frame at its fullest, a vertical bar on the left and wide
rounding, so it is the preset the shell is designed against first.

Between them they cover both variants, both colour sources (§3.3), radii from nearly square to
fully rounded, and two UI typefaces — so a change to the engine that breaks one of those paths
breaks a preset somebody would notice, and `.ci/render-themes.sh` renders every one of them on
every commit.

`aurora` is the one that reaches for matugen (`extra/matugen`), which makes it the preset that
fails first when matugen is missing. That is deliberate: the other three are unaffected, and the Settings app lists
it as broken rather than refusing to open (the [catalogue](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#the-catalogue)).

### 3.7 Checklists

**Add a scheme.** Create `schemes/<name>.json` with the full palette and every role. Run
`othala theme reapply`. Run the CI role check locally.

**Add a preset.** Create `presets/<name>/preset.json`; keys it shares with every other preset come from
`presets/defaults.json` and need not be repeated. Reference an existing scheme, and set
`match_wallpaper` if its colours should follow the wallpaper. Reference a wallpaper id that
exists in `assets/wallpapers.json`, and add the preset to that entry's `themes`. Every font it
names must be in `assets/fonts.json`. Run `othala preset use <name>`.

**Add an application.** Decide its category (§2.2). If hybrid, add the include line to the
linked config in the application's module (`modules/<layer>/<module>/home/`). Write `emit/<app>/emit.toml` in that module, list the emitter under `emit` in its `module.json`, and give it outputs and, if
the application can be told, a built-in reload hook, and the templates it names; a reload the binary
does not have yet is a change to `src/emit/` in the cli repository. Check the result with `othala emit <app>`. Add
it to the emitter table above and to `docs/10-themes.md`.

## 4. The Settings app

The Settings app is the shell's window for the look and for the machine's settings, so it belongs
to the shell repository: its pages, the Appearance page's controls, the apply path and locality
are in the [astral specification](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md#settings-app).
The catalogue and thumbnails it reads are written by the binary and specified in the
[CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#the-catalogue). Presets (§9) and the wallpaper modes (§5.1) are the
data it presents.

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

`othala setup` downloads to `~/.local/share/wallpapers/`, verifies every `sha256`, and skips
files already present and matching. Each lands as a KDE wallpaper package, so System Settings' wallpaper page lists it:
`~/.local/share/wallpapers/<id>/metadata.json` (the id, `name` or else the first two tags
title-cased as the title, `attribution` as the author) and `contents/images/<W>x<H>.<ext>`. An
optional `name` sets the title. A checksum mismatch is a hard failure, not a warning: it
means the file at the other end is not the file the manifest describes, and deciding which of
the two is right is a person's job.

The manifest covers the whole collection — all 75 files, every one a wallhaven id, which is why
it is keyed that way. `themes` is the reverse index: the presets that name this wallpaper, empty
for one that is only ever picked in the Settings app. `tags` are the source's own, wallhaven's,
for `othala wallpaper list <word>`; absent for an image from anywhere else. The checksums were computed
from the local files rather than taken from the remote, which is also how `othala wallpaper add`
records a new entry: download it, hash what arrived, record the URL it came from.

A wallpaper the manifest describes but the machine does not have is a warning, not a failure.
The preset still resolves and its colours still apply; only the image is missing. What the
Appearance page offers, though, is narrower: it lists the wallpapers actually on this machine, because
it must never show something it cannot apply instantly ([locality](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md#locality)).

**Several monitors.** `wallpaper_mode` in `[overrides]` says how the wallpaper covers them:

| Mode | What each monitor shows | `wallpaper.screens` |
|---|---|---|
| `duplicate` (default) | the wallpaper | empty |
| `split` | its own pick; every monitor without one starts on the wallpaper | monitor name → picture |
| `stretch` | its piece of the wallpaper, cut to its resolution | monitor name → piece |

Monitors are read from `hyprctl monitors all -j`. The primary is the one `othala display primary`
set (`~/.local/state/othala/display.json`), else the one at `0,0`, else the first listed. Under `split`, `othala theme wallpaper <path> --screen <monitor>` changes one monitor,
and without `--screen` every monitor gets the picture. The primary's pick is `wallpaper.path`,
so a preset that matches its wallpaper takes its colours from the primary. A monitor unplugged
keeps its pick for when it returns. `othala preset use` starts every monitor on the preset's own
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

`assets/fonts.json` lists the union of every preset's font stack, keyed by the family name as a
preset writes it, so no preset can render with fallback glyphs:

```jsonc
{
  "Rubik": { "source": "aur", "package": "ttf-rubik-vf", "used_for": "ui" }
}
```

Fonts are installed by the `theme` module's recipes, which `othala setup` runs long before it
applies a theme. So the manifest records where a family comes from, and the check that matters is
whether fontconfig can see it — not whether a package is recorded as installed. Every font in
use is packaged for Arch. On Fedora, which does not package the JetBrains Mono Nerd Font, a
`release` recipe unpacks Nerd Fonts' own archive and links it into `~/.local/share/fonts`.

A font a preset names and the manifest does not list is a check failure (§12.2), because the
symptom on a fresh machine is a preset quietly rendering in the wrong face. `used_for` is checked
against the slot a preset actually puts the family in, since swapping `ui` and `mono` is a typo
that yields a valid config and an unreadable terminal.

### 5.3 Command

`othala assets fetch|verify|prune` and `othala wallpaper add|rm|tag|list` are specified in the
[CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#assets). `add`, `rm` and `tag` change `assets/wallpapers.json`, which is
tracked: commit it, or the next `othala repo pull` brings back the old one.

## 6. Shell backends

A backend is a whole shell implementation, and lives in the shell repository. The profile format is
in the [contract](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/contract.md), what `othala shell use` does is in the [CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md), and
astral is described in the [astral specification](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md). Writing a new backend:
[`docs/12-shell-backends.md`](docs/12-shell-backends.md).

### 6.1 astral

See the [astral specification](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md).

## 7. The othala CLI

The command table, output and exit-code contract, transactions, the linker, `self update` and the
compatibility check are in the [CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md); the interface to the shell is in the
[contract](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/contract.md).

## 8. Component scope

### Hyprland
Hyprland configures in **Lua** as of 0.56, which is what Arch ships. `hyprland.lua` is the
entry point; `conf.d/*.lua` covers environment, monitors, input, behaviour, binds and rules.
Nothing in either sets a colour, a gap, a radius or a font: that is the theme's half.

`hyprland.lua` loads four things in this order, and the order is load-bearing:

1. the `othala` table, naming every command the binds run: `terminal`, `menu`, `lock`,
   `screenshot`, `session`, `notifications`, `settings`, `utilities`, `clipboard`, `capture`, and
   the six media-key commands. `session`, `notifications`, `settings`, `utilities`, `clipboard`
   and `capture` are empty by default, and the binds that use them are registered only when a
   backend fills them in — there is no standalone session menu to fall back to;
2. `generated/hypr-shell.lua`, the shell backend, which may replace those names. It comes
   before the binds because `hl.bind` captures a command when the bind is registered, so a
   later change would not reach a bind already made;
3. `require("./conf.d/*")`, then `generated/hypr-hardware.lua` and
   `generated/hypr-monitors.lua` (`othala display save`) and `~/.config/hypr/monitors.lua`
   (nwg-displays), then `generated/hypr-input.lua` (`othala desktop set`: the keyboard, pointer
   and touchpad settings from the Settings app, which beat the defaults in `conf.d/30-input.lua`),
   then `~/.config/hypr/local.lua` for this machine's monitors and keyboard layout, which othala
   never writes;
4. `generated/hypr-theme.lua`, the appearance, last so that it wins.

The generated files are loaded with `pcall(require, …)`, which makes their absence a no-op
rather than a config error, and paths carry the `.lua` suffix while wildcards do not, matching
Hyprland's own require tests. Each `require` is its own Lua scope: an error in one file does
not take the session down with it.

Two generated files come from `othala desktop set` (the `[input]` and `[idle]` tables of
`local.toml`) and from `othala shell use`: `generated/hypr-input.lua`, an `hl.config({ input = … })`
of only the keys that are set, and `generated/hypridle.conf`, whose `lock_cmd` is the backend's
`lock` program. `conf.d/60-autostart.lua` starts `hypridle -c` on the second when it exists. The
keys and the rendering are in the
[CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#desktop-settings).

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

1. a tool in a module's `install` comes from the package manager, npm, a git clone, or a `release` recipe that downloads the publisher's binary and checks it, so the installers are never run;
2. `ZDOTDIR` means a naive append to `~/.zshrc` produces a stray file zsh does not read;
3. `othala doctor` reports both a stray `~/.zshrc` and any uncommitted change under `modules/`.

When a vendor installer is genuinely unavoidable, pass its opt-out (`rustup-init
--no-modify-path`, `fnm install --skip-shell`) and put the line it wanted into
`~/.config/zsh/conf.d/99-local.zsh`, which is machine-local and outside the repository.
As a last guard, every recipe other than `pkg` runs between two `GuardFiles` steps that record
`~/.zshrc`, `~/.zshenv`, `~/.bashrc`, `~/.profile`, `~/.bash_profile` and `~/.config/fish/`
(following the links into this repository) and put back whatever an installer changed, logging
the lines it tried to add.

### starship
Replaces tide: two lines, sparse, dotted connection to a right-hand side carrying the language
versions and a 12-hour clock. Style strings name roles from §3.2, never colours. The linked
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

`lazy-lock.json` is linked, so `:Lazy update` writes straight into the working tree. That is
the point, and it is also why `othala doctor` reports uncommitted changes under `modules/` as a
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
Two linked files, both at fixed paths in `~/.librewolf`, because a profile directory is named
`<random>.<profile>` and nothing inside it can be linked. `librewolf.overrides.cfg` carries the
preferences LibreWolf's own `librewolf.cfg` reads at startup — portal file dialogs, hardware
video decoding, a new tab that is not a feed, and the
`toolkit.legacyUserProfileCustomizations.stylesheets` toggle the next file needs. It replaces
the `user.js` this section used to call for, which has nowhere to live. `chrome.css` is the
browser chrome itself, written entirely in `var(--othala-*)`; the `librewolf` emitter generates the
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
waybar as the default bar (replaced by astral); rofi (replaced by the
Quickshell launcher); the KDE and GNOME default-application scripts (no longer relevant);
Flatpak provisioning (unused on this target); and the bespoke Helium and Zen portable-upgrade
scripts with their systemd timers, since the AUR packages those browsers.

## 9. Packages and machine data

A module's packages are its `install` recipes in `module.json`. A `pkg` recipe has an `arch`
and a `fedora` list: a name for a package in the repositories, `{"name": "ttf-rubik-vf", "aur": true}`
for an Arch one from the AUR. Fedora has no AUR, so an `aur` entry in a `fedora` list is an error,
and a shell backend's inline packages are not installed there. What Fedora's repositories lack can be
installed by the other recipe kinds (§2), `npm`, `git`, `repo` and `release`, rather than left out. The `base` module declares what every machine needs, `hyprland` the desktop, and
the modules under `tools` what each tool needs, so enabling a module installs only its own
packages. A shell backend's packages are not a module's: they sit inline in its
`profile.json`, in the shell repository, as the same list. paru is the AUR helper,
installed by `othala bootstrap` when no helper is; `OTHALA_AUR_HELPER` overrides which one is
called.

`othala sync pkg` installs what is declared and missing, and never removes anything: it cannot
tell a package this repository used to declare from one installed by hand, so pruning would be
guesswork with root privileges. Given no module names it installs the packages of every enabled module, plus the
installed backend's inline packages; given names, those modules' and what they require. `othala shell use` installs those too, when it switches,
because installing every backend's dependencies would defeat the point of having backends (§6).
A package listed in two modules is a mistake: it installs once, and removing it from one module
silently keeps it from the other.

Arch official repositories come first, and the AUR only when nothing official provides the
software. One entry is AUR today: `ttf-rubik-vf` in `theme`. uosc, for `mpv`, comes from its own GitHub release.
Claude Code is not one of them: `tools/claude` downloads Anthropic's own release.

The `fedora` lists cover the `tools` modules whose packages Fedora's official repositories carry.
A repository other than the distribution's is one more party trusted with root, so a `repo`
recipe names only a project's own, official repository, never a third party's rebuild. Before
adding it, othala prints the file's sections and asks, and does nothing when a repository with the
same id or `baseurl` is already under `/etc/yum.repos.d/`.

`modules/system/hardware/hardware.json` sits beside the `hardware` module's manifest, which has
no `install` recipe. It is keyed by
vendor — `cpu.amd`, `cpu.intel`, `gpu.amd`, `gpu.intel`, `gpu.nvidia` — and `othala hardware`
installs the groups that match what it detected, which is why `othala sync pkg` installs
nothing for that module. Official repositories only: a group that needed the AUR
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
preset    = "nocturne"        # the preset to apply when none is active yet

[overrides]                  # merged over the active preset (§3.4)
scheme = "daybreak-light"

[overrides.shape]            # `othala theme set shape.*`, and the Settings app's Fonts & shape tab
radius = 4
blur   = false

[overrides.colors]           # forces one role, whatever the scheme says
primary = "#ff0066"

[input]                      # `othala desktop set`, and the Settings app's Input page
kb_layout = "fr"

[idle]                       # minutes; the Settings app's Power page
lock = 5

[modules]                    # absent: every module this platform runs
enabled = ["zsh", "nvim", "theme"]

[merge.keep]                 # merged keys changed by hand that othala leaves alone
".config/kglobalshortcutsrc" = ["[services][foot.desktop] _launch"]

[packages]
extra = []
```

`othala theme set` and `othala theme unset` own the `[overrides]` and `[overrides.<table>]`
sections, `othala desktop set` and `desktop unset` own `[input]`, `[input.touchpad]` and `[idle]`,
the "keep yours always" answer of `othala link` adds to `[merge.keep]` (cli docs/cli.md, Hand edits
of merged keys), and none touches anything else in the file. A file from before presets reads `theme = "…"` as
`preset`, and its `[overrides.layout]` is dropped with a warning. The file is edited in place with `toml_edit`, so comments
and ordering survive everywhere, inside those sections included.

Presets live beside it, one file each in `~/.config/othala/presets/<name>.toml`, written by
`othala preset save` and outside the repository, because they name pictures on this machine.
A preset holds the look in full: its base preset, the `[overrides]` sections as they were, the
wallpaper set with `othala theme wallpaper`, and under `split` each monitor's pick.

```toml
preset = "aurora"
wallpaper = "/home/me/.local/share/wallpapers/wallhaven-ml3prm/contents/images/3840x2160.jpg"  # when overridden

[screens]                    # under split
DP-2 = "/home/me/.local/share/wallpapers/wallhaven-3qkggv/contents/images/3840x2160.jpg"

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
`git verify-commit` does not accept, in either checkout.

Secrets stay in `pass` backed by GPG, outside this repository. othala configures the GPG agent
(including `SSH_AUTH_SOCK` via `gpgconf`) and references secrets by path; it stores none.

## 10. Bootstrap

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/futharkd/othala/cli/-/raw/master/install.sh | sh
```

`install.sh` puts one verified binary at `~/.local/bin/othala`, with `oth` a link to it, installs
`git` through `pacman` or `dnf` when it is missing, and offers to start `othala bootstrap` on Arch
or `othala setup` on any other distribution. It needs `curl`, `sha256sum` and `sudo`, and is kept
small enough to read before piping it to `sh`; what it checks, and how releases and
`othala self update` work, is in the
[CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#bootstrap-installer-and-releases).

`othala bootstrap` is Arch only and takes a machine to the point where `othala setup` can run. It
runs five steps, each a command that exists on its own: `base` (`git`, `base-devel`), `helper`
(paru, built from source in a temporary directory, unless a working AUR helper is installed),
`checkout` (clone this repository to `OTHALA_ROOT`, default `~/.local/share/othala/config`, and the
shell repository to `OTHALA_SHELL_ROOT`, default `~/.local/share/othala/shell`, or fast-forward
both), `hardware` (what this machine's CPU and GPU need, §9) and `system` (the root-owned files and
system units, §2.4). It ends by naming `othala setup`.

`othala setup` runs on Arch and Fedora. It runs ten steps, each only while the module it serves is
enabled: `checkout`, `modules` (the picker, then `module add` for the choice, which installs each
module's recipes and links its `home/`), `assets` (every wallpaper and font), `index` (resolve
every preset into the catalogue) and `theme` (the default preset or the chosen one) for the `theme`
module, `plugins` (Neovim and tmux) for `nvim`, `shell` (`astral` unless told otherwise) for
`shell`, `services` (user units) and `defaults` (the default applications for pictures and video,
in `~/.config/mimeapps.list`) for `hyprland`, and `login-shell` (`chsh` to zsh, last, so a failure
never leaves an account with an unusable shell) for `zsh`. On a terminal the picker asks which
modules to use, with the enabled ones ticked, and shows what each will install and link before
asking to go ahead; `--modules a,b` names them instead, and `--preset`, `--shell` and `--yes` answer
the other questions.

Progress is kept in `~/.local/state/othala/bootstrap.json` and `setup.json`, so running either
again resumes at the first step that has not finished; `--from <step>` and `--only <step>` override
that. Every step being idempotent is what makes that cheap.

The greeter step is what makes the machine reachable without this repository: after the next
reboot `greetd` presents `tuigreet` on tty1 and starts the session with
`uwsm start -- hyprland.desktop`. It comes after the shell backend, because the session it
launches expects the backend to be there.

A machine set up before the split has one checkout at `~/.local/share/othala/repo`. The first
`othala update` moves it to the two new ones and prints an `info:` line to delete the old one once
`othala doctor` passes ([migration](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#migrating-from-localshareothalarepo)). A machine set up
before the Rust CLI migrates by running `install.sh` once.

## 11. Documentation set

The guides in `docs/` are indexed in [`docs/README.md`](docs/README.md).

| File | Covers |
|---|---|
| `docs/00-arch-install.md` | Installing Arch from the ISO through to first boot, ending at the single `curl … \| sh` line. |
| `docs/01-bootstrap.md` | What `install.sh`, `othala bootstrap` and `othala setup` do, environment variables, re-running, recovery. |
| `docs/02-stow.md` | The link layer: a module's `home/`, the three file categories, conflicts and backups, adding and removing a module. |
| `docs/10-themes.md` | Preset schema, role vocabulary, adding a preset, scheme or emitter, colours from the wallpaper, several monitors. |
| `docs/11-settings.md` | Using the Settings app for the look, and how one click reaches every application. |
| `docs/12-shell-backends.md` | Backend anatomy, switching, writing a new one. |
| `docs/20-hyprland.md` | Keybind map, monitor configuration, window rules. |
| `docs/21-shell-env.md` | zsh layout, starship, foot, tmux, the toolbelt. |
| `docs/22-neovim.md` | Structure, plugin set, LSP servers, keymaps. |
| `docs/23-browser.md` | librewolf preferences and their rationale, extensions, theming. |
| `docs/24-agents.md` | Claude Code: the release, its rules, skills and subagents, permissions. |
| `docs/25-pi.md` | Pi: the install, the offline switches, the merged settings, providers, the theme. |
| `docs/26-searxng.md` | The local SearXNG: socket activation, the container, the engines, checking and stopping it. |
| `docs/90-maintenance.md` | `othala update`, `doctor`, snapshots and rollback, transactions, assets, plugins, releases, the static checks. |
| `docs/91-troubleshooting.md` | Failure modes with symptoms and recovery. |
| `docs/99-migration.md` | chezmoi to othala, fish to zsh, Sway to Hyprland mapping tables. |

Specifications that live in the other repositories: the [CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md) and
[contract](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/contract.md), and the [astral specification](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md).

## 12. Conventions and checks

Rust conventions are in the [CLI specification](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/cli.md#conventions).
Shell (`.ci/`): `set -eu`, shellcheck clean (`shellcheck -x`), `shfmt -i 4`
formatted, functions over inline blocks. zsh is exempt from both, because shellcheck has no zsh
mode and shfmt formats zsh as though it were bash, mangling constructs like
`(( $+commands[x] ))`; `zsh -n` stands in for them.
Naming: kebab-case files, `lower_snake` shell functions, `OTHALA_*` environment prefix.
Commits: conventional-commit prefixes.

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
symlinks, shebang and executable-bit agreement, `shellcheck -x`, `shfmt -i 4`. The theme hooks
run the `othala` binary, so they need `OTHALA_BIN` or `othala` on `PATH`; the pipeline installs
the latest release with `install.sh`, which has to satisfy the `cli` requirement in `othala.toml`.

### 12.2 The repository's own checks

| Script | What it protects |
|---|---|
| `.ci/check-zsh.sh` | zsh parses, since shellcheck and shfmt cannot read it |
| `.ci/check-lua.sh` | Lua parses. Hyprland and Neovim only report a syntax error when the session or the editor next starts, which is the worst possible moment |
| `.ci/check-colours.sh` | §1's rule: no colour literal in a tracked config. Comment-only lines are exempt, since a colour in a comment documents the contract rather than setting anything |
| `.ci/check-themes.sh` | Every scheme resolves through the engine's own resolver; every preset names a scheme, a wallpaper and fonts that exist; the manifest and the presets agree about each other |
| `.ci/render-themes.sh` | Every emitter renders every preset, into a throwaway `HOME` with the reload hooks pointed at throwaway directories so a running session is never touched |
| `.ci/check-categories.sh` | §2.2's table and the modules' `home/` directories agree: no application in two categories, every stowed or hybrid one has a module with a `home/`, every `home/` is named by the table, and no generated one has a `home/`. A stowed file an emitter also writes is a theme switch clobbering tracked content |
| `.ci/check-links.sh` | Every relative link in the documentation points at a file that exists, and so does every link to the cli and shell docs when those checkouts sit next to this one. Nothing else notices a renamed file, and a dead link in a repository whose purpose is rebuilding a machine from its own instructions is worse than no link |

`.ci/render-themes.sh` is the smoke test. It checks that every
fragment is written and non-empty, that foot receives 8 regular and 8 bright colours, that
Neovim and LibreWolf receive all 34 roles, that each Qt palette is exactly 20 colours long —
the file is positional, so a short line recolours widgets at random rather than failing — that
both Lua fragments parse and that starship accepts the configuration. It creates a LibreWolf
profile in the throwaway `HOME`, since that emitter writes nothing without one. A preset that
matches its colours to a wallpaper is skipped, loudly, when matugen or the wallpaper file is
absent. A generated `.jsonc` has its comment banner stripped and is parsed as JSON. Both
`check-themes.sh` and `render-themes.sh` drive the binary itself (`OTHALA_BIN`, else `PATH`), so
they check the engine that ships rather than a copy of its rules. QML checks live in the shell
repository.

## 13. Roadmap

Each phase has an explicit completion condition.

| Phase | Done when | Status |
|---|---|---|
| 0. Scaffold and CLI | `othala link`, `unlink`, `doctor` work against one trivial module | done |
| 1. Shell environment | zsh, starship, tmux, git, Neovim and the toolbelt usable on a fresh machine | done |
| 2. Hyprland and theme engine | `othala preset use` changes colours across Hyprland, foot, tmux and Neovim | done |
| 3. astral | Bar, launcher, notifications and lock run as the daily shell | done |
| 4. Settings app | A preset or scheme change from inside the shell repaints without a restart | done |
| 5. Preset library | Three or four complete presets over the existing wallpaper collection | done |
| 6. Browser, GTK, Qt | Application chrome follows the active preset | done |
| 8. Docs and CI | Every file in §11 exists; CI gates every rule in §12 | done |
| 9. Bootstrap | `install.sh` takes a fresh Arch install to a working desktop unattended | done |
| 10. Rust CLI | One binary replaces `bin/`, `lib/` and the emitter scripts, with the same contracts, transactional changes, self-update and `othala diff` | done |
| 11. Repository split | The binary, the data and the shell are three repositories with a written contract between them; per-checkout compatibility; `othala update` migrates `~/.local/share/othala/repo`; the `minimal` backend is gone | done |

Every command in the CLI specification, and every file listed in §11 and §12.2, exists. Phase 9 was not in the original plan:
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
