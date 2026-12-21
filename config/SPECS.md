# othala configuration specification

`othala` (ᛟ: ancestral estate, inheritance, the homestead) is the single source of truth for
dotfiles, configuration, scripts and documentation across every machine its owner runs. Machines
are named for runes (`thurisaz` is the laptop); othala is the estate they are provisioned from.

This repository is the data half: the dotfiles, package lists, assets
and root-owned files that the `othala` binary applies, and the documentation of them. It is
`OTHALA_ROOT`. Two repositories make up othala, one owner each, and each document below lives in
the repository that owns the thing it describes:

| Repository | Holds | Specification |
|---|---|---|
| [`othala/cli`](https://gitlab.com/futharkd/othala/cli) | the Rust binary and `install.sh` | [docs/cli.md](https://github.com/brewcoua/othala/blob/master/docs/cli.md) |
| `othala/config` (this one) | the data, at `~/.local/share/othala/config` | this file |

**Status: implemented.** The binary, the linker, the shell environment, the Plasma module and its
four Global Themes, the documentation, the static checks and
`install.sh` all exist and work: `install.sh` installs `othala` on a fresh Arch install,
`othala bootstrap` prepares an Arch machine's system layer, and `othala setup` takes it from there
to a Plasma desktop with its Global Themes installed. §13 tracks what is done. Read this document before adding a file to this repository.

Sections that moved to another repository keep their number here, as a one-line link, so a
reference such as "§2.2" means the same thing everywhere.

Target platform is **Arch Linux with KDE Plasma**. The previous generation of this setup
(chezmoi, Fedora, Sway, fish, at `codeberg.org/brewcoua/dotfiles`) is the migration source and
is referenced throughout; it is not a supported target.

## 1. Purpose and principles

othala exists to do two things well:

1. take a bare Arch install to a complete, personal working environment with one command;
2. keep that environment current with one more, without a step that can leave it half applied.

Eight rules follow from that. They are enforceable, and a change that breaks one is a bug.

**Standalone.** No upstream rice framework. Every dependency must be replaceable without touching
an unrelated component.

**Modular.** Components swap independently. The desktop, the terminal and the editor
are separate axes.

**Applications carry their own appearance.** Each application's linked config holds its fonts
and colours, so it works before any othala command runs. See §2.2. The desktop's own appearance is
Plasma's: see §3.

**Idempotent.** Every command is safe to re-run. Re-running with nothing drifted changes
nothing and exits zero.

**Declarative data.** Behaviour lives in JSON under `assets/` and `modules/`.
The binary only applies it: no package or application is named in its code.

**Everything preinstalled.** `othala setup` installs the four Global Themes, their wallpapers and
the fonts. Picking a Global Theme never downloads, installs, or waits.

**Bootstrappable.** One `curl … | sh` on a bare Arch install, then `othala bootstrap` and `othala setup`,
with no toolchain prerequisite beyond what pacman provides.

**No secrets.** The repository commits none, ever. Secrets live in `pass` backed by GPG.

Non-goals: this is not Nix, not a framework for other people, not a multi-distro tool (Arch Linux only), and not a
secret store.

## 2. Repository layout and the link layer

```
config/                          # OTHALA_ROOT
├── SPECS.md  README.md
├── othala.toml              # which binary versions this checkout needs
├── modules/<layer>/<name>/  # the unit a user selects; layers: system, desktop, tools
│   ├── module.json          # label, description, requires, install recipes, service
│   ├── README.md            # the description, and links to the docs that cover the module
│   ├── home/                # linked into $HOME, mirroring it: home/.config/foot/foot.ini
│   ├── for/<peer>/home/     # conditional overlay linked into $HOME only while both <name> and <peer> are enabled
│   ├── options/<opt>/home/  # optional tree linked into $HOME only while <name> and its <opt> option are enabled
│   └── merge/               # JSON, TOML and KConfig files merged into $HOME's, key by key, for programs that rewrite their own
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

The binary is not in the checkout and is not
linked from it: `install.sh` puts the released binary at `~/.local/bin/othala`, with `oth` a
link to it, and `othala self update` replaces it from the next release. The checkout is data the
binary reads. `othala.toml` here says which binary this checkout works with (`cli`) and which
data layout it has (`schema`, now 12); every command checks it, and the mechanics are in the
[CLI specification](https://github.com/brewcoua/othala/blob/master/docs/cli.md).

A module is one directory holding everything one piece of configuration needs. The layer is a
directory, not a field (`system`, `desktop`, `tools`); all layers run on Arch Linux. A module's name is its identity across layers, so two modules with the
same name in different layers are an error.

```
modules/tools/nvim/
├── module.json
├── README.md
└── home/.config/nvim/…
```

`module.json` has these fields; `home/` and `merge/` are optional:

| Field | Meaning |
|---|---|
| `label` | A few words, shown next to the name by `othala module list` |
| `description` | Shown by `othala module show` |
| `requires` | Other modules; enabling a module enables what it requires |
| `install` | Recipes. Every one that applies on the machine runs, in list order; the kinds are below |
| `service` | A user unit the module ships, or `null` |
| `system_service` | Optional system unit enabled and started (or restarted when `system_env` changes) by `othala system` and checked by `othala doctor` while the module is enabled, or `null` |
| `system_env` | Optional `{"file": "<rel under /etc>", "env": {"KEY": "VALUE"}}` generated into `/etc/<file>` by `othala system` while the module is enabled |
| `options` | Optional map of `<option-name>` to `{"label", "default", "install", "service", "system_env"}`, prompted when enabling the module and saved under `[modules.options]` in `local.toml` |

**Recipes.** An `install` entry is an object with a `kind`; unknown fields are refused. How each runs, and what is verified, is in the
[CLI specification](https://github.com/brewcoua/othala/blob/master/docs/cli.md#recipes).

| Kind | Fields |
|---|---|
| `pkg` | `arch`: a list of a package name or `{"name": "…", "aur": true, "pgp_keys": [{"url": "…", "fingerprint": "<40 hex>"}]}`. `pgp_keys` is optional on AUR entries; each key is verified against its pinned fingerprint in a temporary keyring and imported before the AUR helper runs. Applies when `arch` is not empty (§9) |
| `npm` | `packages`: npm package names, no version. `prefix`: where to install, under `~/`, default `~/.local`. `manager`: `npm` (the default) installs them as npm's global packages under `prefix`; `pnpm` makes `prefix` a pnpm project and installs them into its `node_modules`, without running dependency build scripts, so only a package whose native parts ship prebuilt works |
| `uv` | `packages`: PyPI project names, no version, installed with `uv tool install`. `python`: the version to install them with, such as `3.14` |
| `flatpak` | `packages`: reverse-DNS Flatpak app IDs installed with `flatpak install --user`. `remote`: remote name, default `flathub`. `remote_url`: https `.flatpakrepo` URL (defaults to Flathub when `remote` is `flathub`, required otherwise) |
| `git` | `url` (https) and `dest` (under `~/`): a shallow clone |
| `release` | A binary or archive from its publisher; fields below |

A `release` names the latest version, the download, where it lands and what points at it:

| Field | Meaning |
|---|---|
| `version` | An https URL whose body is the version, `{"github": "owner/repo"}` for that repository's latest release, or `{"manifest": "<https URL>"}`, a JSON document `{version, url, sha512}` that names the download and its checksum (the URL may use `{platform}`) |
| `url` or `asset` | Exactly one, or neither with a `manifest` version. `url` is the download; `asset`, with a GitHub `version`, names an asset of the release. Templates over `{version}` (without a leading `v`), `{tag}` and `{platform}` |
| `platforms` | `uname -m` to the publisher's name for it: `{"x86_64": "linux-x64", "aarch64": "linux-arm64"}` |
| `dest` | Under `~/`, ending in a name that contains `{version}`: one directory (an unpacked `.tar.gz`, `.tar.xz` or `.zip`) or file (a plain download, or a gzipped binary `.gz`) per version |
| `links` | Path under `~/` to what it points at, `{dir}` (`dest`) or `{dir}/path` in an archive; at least one. The previous version is removed once they point at the new one |
| `verify` | Where the sha256 comes from; omit it for a GitHub release that publishes a `digest`, which is then used, and with a `manifest` version, whose sha512 is used |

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
`link`, `unlink` and `sync pkg` act on the enabled modules, and `link` and
`sync pkg` also take module names.

The checks under `.ci/` print
the same `info:`, `warn:` and `error:` prefixes as the binary, through `.ci/lib.sh`.

### 2.1 How linking works

How `othala link` links each enabled module's `home/` into `$HOME` (never folding, never adopting, idempotent,
`unlink` removing exactly its own links) is specified in the [CLI specification](https://github.com/brewcoua/othala/blob/master/docs/cli.md#the-linker).
What this repository owes the linker is §2.2: hand-written config under each module's `home/`.

### 2.2 Linked config

Every module's `home/` is hand-written and symlinked into `$HOME`; othala never rewrites a linked
file. Each application carries its own appearance defaults there, so it looks right before any
othala command runs. Applications whose programs rewrite their own config are merged key by key
from `merge/` instead (§2).

`home/` is in the module of the same name as the application: `git`, `gpg`, `zsh`, `paseo`, `searxng`,
`wireplumber`, `foot`, `tmux`, `starship`, `nvim`, `bat`, `librewolf`, `task` and `btop`.
`plasma` links one file, the `othala-update.desktop` launcher, merges the rest into its rc files and copies
its Global Theme packages (Plasma refuses one made of links). `yazi`, `theme`, `documents`, `research` and the `system` layer have
no `home/`. `tud` links only its conditional `for/git/home/` overlay, and `netbird` links `NB_DAEMON_ADDR` via `home/` and `for/zsh/home/` plus `options/gui/home/` when its `gui` option is enabled. `agents` and the agent harnesses (`claude`, `codex`, `pi`, `vibe`, `antigravity`, `opencode`)
have none either: they link from the agents repository's clone and merge into the settings files
their programs rewrite.

Files a theme once generated under `~/.local/state/othala/generated/` stay on disk as user data:
tmux and Neovim still read theirs as a fallback, and the module READMEs say how to keep the others.

`librewolf` links `~/.librewolf/chrome.css`, which a profile's own `userChrome.css` may
`@import`; a profile directory is named `<random>.<profile>`, so nothing inside it has a path a
`home/` could target. `btop` links only `themes/othala-default.theme`, never `btop.conf`,
because btop rewrites its entire configuration file when it exits.

`yazi` is not managed. It runs on its defaults; the only thing othala
supplies is the `y` shell function that changes directory on exit (§8).

Root-owned files are outside this section: they are not in `$HOME` and are not symlinks at all
(§2.4).

### 2.3 Conflicts and backups

Specified in the [CLI specification](https://github.com/brewcoua/othala/blob/master/docs/cli.md#conflicts-and-backups): `othala link` moves anything in
its way to `~/.local/state/othala/backup/<timestamp>/` before it links.

### 2.4 Root-owned files

Everything above lives in `$HOME` and is a symlink into the checkout. `system/` is the one
exception, and `othala system` is the command that installs it — `othala hardware` writes two
generated files under `/etc` as well, at the end of this section:

```
system/etc/greetd/config.toml                   →  /etc/greetd/config.toml
system/etc/pam.d/greetd                         →  /etc/pam.d/greetd
system/etc/default/grub                         →  /etc/default/grub
system/etc/default/grub-btrfs/config            →  /etc/default/grub-btrfs/config            (snapper module only)
system/etc/snapper/configs/root                 →  /etc/snapper/configs/root                 (snapper module only)
system/etc/conf.d/snapper                       →  /etc/conf.d/snapper                       (snapper module only)
system/etc/snap-pac.ini                         →  /etc/snap-pac.ini                         (snapper module only)
system/etc/pacman.d/hooks/95-grub-mkconfig.hook →  /etc/pacman.d/hooks/95-grub-mkconfig.hook
system/etc/modules-load.d/i2c-dev.conf          →  /etc/modules-load.d/i2c-dev.conf
system/etc/firewalld/zones/*.xml                →  /etc/firewalld/zones/
system/etc/firewalld/services/t3code.xml        →  /etc/firewalld/services/t3code.xml
```

The four snapshot files (`grub-btrfs/config`, `snapper/configs/root`, `conf.d/snapper`, and
`snap-pac.ini`) are gated on the `snapper` module: `othala system` installs them and `othala
doctor` checks them only when `snapper` is enabled (btrfs + snapshots installs). On plain ext4
installs with `snapper` disabled, they are skipped.

The 1G FAT32 ESP mounts directly at `/boot` (unencrypted), so `/etc/default/grub` leaves
`GRUB_ENABLE_CRYPTODISK` unset and LUKS unlock runs once inside the initramfs (`sd-vconsole` +
`sd-encrypt`) via `/etc/crypttab` (`x-initrd.attach`) in the native keymap. `/etc/default/grub`
sets `GRUB_TOP_LEVEL="/boot/vmlinuz-linux-lts"` so `linux-lts` boots by default alongside
`linux`, enables `os-prober`, and disables recovery entries.

The tree mirrors `/`, so a file's destination is its path with `system/` removed. Files are
**copied with sudo, never symlinked**. A root process must not take its configuration — and in
greetd's and GRUB's case its command line — from a directory the invoking user can write: a
symlink there would turn "edit a file in your own checkout" into "run anything you like as
root, before anyone has logged in or after the next reboot". The copy costs one command after a
`git pull`; the link would cost the boundary between the user and root.

`othala system` compares before it copies, so re-running it is a no-op. A destination that
exists and differs is moved to `~/.local/state/othala/backup/<timestamp>/` first, exactly as
the link pre-pass does ([§2.3](https://github.com/brewcoua/othala/blob/master/docs/cli.md#conflicts-and-backups)), because a file already there is either the package's own default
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

The greeter is also the one screen that cannot follow a Global Theme. It runs before any user
session exists, so Plasma has not started and nothing can reload it — which is why
`system/etc/greetd/config.toml` is hand-written and contains no colour.

Nothing in `system/` is linked config (§2.2): these files are not linked, do not live in
`$HOME`, and are not generated from a theme. This section is the whole specification of them.

Two files under `/etc` are **generated** rather than tracked, because what they say depends on
the machine rather than on the repository, and `othala hardware` owns both (§9):

```
/etc/mkinitcpio.conf.d/00-othala-hardware.conf   MODULES+=(…): the GPU's early-KMS module,
                                                 and a touchpad's GPIO driver (§9)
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
contract as `~/.config/othala/local.toml` (§9).

A changed drop-in is followed by what reads it — `mkinitcpio -P`, `grub-mkconfig -o
/boot/grub/grub.cfg` — in the same transaction, and by nothing when it has not changed: an
initramfs and a `grub.cfg` are generated, so a drop-in nothing has re-read changes nothing at the
next boot. `othala doctor` reports an initramfs older than the drop-in for that reason.

`othala system` additionally enables the **system** units those files configure, and the daemons
Plasma's panels drive. The three snapshot units (`grub-btrfsd.service`, `snapper-timeline.timer`,
and `snapper-cleanup.timer`) are enabled by `othala system` and checked by `othala doctor` only
when the `snapper` module is enabled. Every unit below either starts a session, runs when no
session exists, or is a system bus service:

| Unit | Scope | Why othala enables it |
|---|---|---|
| `greetd.service` | always | what starts a session at all, so it cannot be left to a user instance that only exists once a session has started |
| `grub-btrfsd.service` | `snapper` module | watches `/.snapshots` and regenerates the snapshot submenu. Without it a snapshot exists on disk but never appears in the boot menu |
| `snapper-timeline.timer` | `snapper` module | creates the hourly snapshots the daily and weekly buckets in `/etc/snapper/configs/root` are filled from. snapper has no "create daily" setting; the buckets are retention, not creation |
| `snapper-cleanup.timer` | `snapper` module | applies `NUMBER_LIMIT` and the timeline buckets. snap-pac creates a pair per pacman transaction and nothing else ever deletes one, so without this timer the disk fills |
| `NetworkManager.service` | always | brings networks up, and is what Plasma's network applet talks to |
| `bluetooth.service` | always | BlueZ, which Plasma's Bluetooth applet drives over D-Bus |
| `power-profiles-daemon.service` | always | the power profiles Plasma's power applet switches between |
| `systemd-timesyncd.service` | always | keeps the clock on time over NTP, which is what `timedatectl set-ntp true` enables. A clock left to drift fails package signatures and TLS once it is far enough off, and a dual boot with Windows moves it by hours |
| `firewalld.service` | always | the host firewall. Without it t3code, which listens on every address, is open to any network the machine joins. Zones and services are `system/etc/firewalld/`; firewalld rejects incoming traffic the zone does not allow, which is why `ssh` is allowed over NetBird only |
| `pcscd.socket` | always | socket activation for the PC/SC smartcard daemon, shared between `scdaemon` (`disable-ccid`), `ykman` and browsers |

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
[CLI specification](https://github.com/brewcoua/othala/blob/master/docs/cli.md#snapshots).
Snapshots are optional and gated on the `snapper` module (which declares `btrfs-progs`,
`snapper`, `snap-pac`, and `grub-btrfs`); when enabled, `othala system` installs
`system/etc/snapper/configs/root` and the related configs and units (§2.4), and `othala doctor`
verifies them. Plain ext4 installs leave `snapper` disabled.

## 3. Appearance

Appearance belongs to Plasma's four Global Themes (Aurora, Daybreak, Ember, Nocturne), which
`othala setup` installs and the user picks in System Settings, and to each application's own
linked config (§2.2). othala holds no resolved theme state and has no command that changes the
look. [`docs/20-plasma.md`](docs/20-plasma.md) covers the Global Themes.

## 4. Removed

The theme engine, its presets and schemes, and the `othala theme`, `preset`, `scheme` and `emit`
commands are gone. The section number stays so that a reference such as "§5" means the same thing
everywhere. [`docs/99-migration.md`](docs/99-migration.md) records the change.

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
it is keyed that way. `themes` is the reverse index: the Global Themes that use this wallpaper
(`aurora`, `daybreak`, `ember`, `nocturne`), empty for one no theme uses. `tags` are the source's own, wallhaven's,
for `othala wallpaper list <word>`; absent for an image from anywhere else. The checksums were computed
from the local files rather than taken from the remote, which is also how `othala wallpaper add`
records a new entry: download it, hash what arrived, record the URL it came from.

A wallpaper the manifest describes but the machine does not have is a warning, not a failure:
`othala doctor` lists it under assets.

`othala assets fetch` installs the whole library. `othala setup`'s `themes` step fetches only the four
Global Themes' wallpapers. Plasma applies a wallpaper from a Global Theme or the desktop's wallpaper
settings, per monitor; `othala display primary` only sets the primary output.

### 5.2 Fonts

`assets/fonts.json` lists the fonts the configuration names, keyed by the family name as the
configuration writes it, so nothing renders with fallback glyphs:

```jsonc
{
  "Inter": { "source": "pacman", "package": "inter-font", "used_for": "ui" }
}
```

Fonts are installed by the `theme` module's recipes, labelled "Fonts". The manifest records where a family comes from, and the check that matters is
whether fontconfig can see it, not whether a package is recorded as installed. Every font in
use is packaged for Arch.

`othala doctor` reports a font in the manifest that fontconfig cannot see.

### 5.3 Command

`othala assets fetch|verify|prune` and `othala wallpaper add|rm|tag|list` are specified in the
[CLI specification](https://github.com/brewcoua/othala/blob/master/docs/cli.md#assets). `add`, `rm` and `tag` change `assets/wallpapers.json`, which is
tracked: commit it, or the next `othala repo pull` brings back the old one.

## 6. Removed

The shell backends are gone: the desktop is Plasma (§8). The section number stays so that a
reference such as "§8" means the same thing everywhere.

## 7. The othala CLI

The command table, output and exit-code contract, transactions, the linker, `self update` and the
compatibility check are in the [CLI specification](https://github.com/brewcoua/othala/blob/master/docs/cli.md).

## 8. Component scope

### Plasma
The `plasma` module configures stock KDE Plasma and adds nothing to it. Settings go into KDE's own
files: `merge/.config/` holds KConfig fragments that `othala link` merges key by key into
`~/.config`. The appearance comes from four Global Themes, the look-and-feel packages under
`look-and-feel/`, which `othala setup` installs as copies and `othala update` refreshes; each
carries the shared panel layout, applied only when the user ticks **Desktop layout**. The module's
one linked file is the static `othala-update.desktop` launcher. Keyboard, pointer, idle and displays belong to
System Settings. [`docs/20-plasma.md`](docs/20-plasma.md) lists what the module sets.

Keybind migration reference:
`~/.local/share/chezmoi/home/dot_config/sway/config.d/40-bind.conf.tmpl`. Mod4, vim-direction
focus and move, workspaces and the resize mode carry over where Plasma has an action for them.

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
versions and a 12-hour clock. Style strings name entries of the linked config's
`[palettes.othala]`, which maps each to a terminal colour, so the prompt follows the terminal
palette.

### Neovim
`init.lua`; `lua/core/{options,keymaps,autocmds}.lua`;
`lua/plugins/{lsp,completion,treesitter,ui,git,editor}.lua`; lazy.nvim with its lockfile
committed; `lua/theme.lua` loading an optional `appearance.lua` palette. No distribution: the reason for
avoiding caelestia applies equally to LazyVim.

Keep the habits from the current `init.vim`: `;` opens the file finder, `<C-h/j/k/l>` moves
between windows, relative numbers on, `F11` toggles spell. Drop vim-plug, NERDTree, lightline
and the manual gruvbox pinning.

`lazy-lock.json` is linked, so `:Lazy update` writes straight into the working tree. That is
the point, and it is also why `othala doctor` reports uncommitted changes under `modules/` as a
note rather than a problem: after updating plugins, commit the lockfile.

### Terminal
foot is primary, including the `--server` plus systemd socket arrangement already in use.
`foot.ini` carries its font and colours.

### tmux
Port `tmux.conf` close to as-is: `C-a` prefix, vi mode keys, XDG plugin path
(`~/.config/tmux/plugins`), tpm, `resurrect` and `continuum`. The status bar uses terminal colours;
`~/.config/tmux/appearance.conf` overrides them.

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
browser chrome itself, written in `var(--othala-*, <system colour>)`, so it follows the system
colours unless a profile's own `userChrome.css` defines those properties and imports it (§2.2).

Extensions and search engines are documented rather than provisioned, in
`docs/23-browser.md`: both live inside the profile, they carry logged-in state, and installing
them from a manifest would mean either tracking profile data or driving a browser headlessly at
bootstrap. A checklist is the honest form. Profile data is never tracked, and no credential or
account setting is ever written to a tracked file.

### CLI toolbelt
eza, fzf, ripgrep, fd, zoxide, yazi, bat, btop, jq, croc, task, pass.

### Dropped, and why
chezmoi (replaced by a linker plus a CLI); fish, tide and fisher (replaced by zsh and starship);
Sway, swaylock, swayidle and the nwg-* tools, waybar and rofi (replaced by KDE Plasma); the KDE and GNOME default-application scripts (no longer relevant);
and the bespoke Helium and Zen portable-upgrade
scripts with their systemd timers, since the AUR packages those browsers.

## 9. Packages and machine data

A module's packages are its `install` recipes in `module.json`. A `pkg` recipe has an `arch`
list: a name for a package in the repositories, or `{"name": "<package>", "aur": true}`
for one from the AUR. Software outside pacman can be
installed by the other recipe kinds (§2), `npm`, `uv`, `git` and `release`. The `base` module declares what every machine needs (including `linux-lts`, `grub`, `efibootmgr`,
`os-prober`, `firewalld`, and `openssh`), `snapper` declares the optional btrfs snapshot stack
(`btrfs-progs`, `snapper`, `snap-pac`, `grub-btrfs`) so plain ext4 installs do not pull btrfs
tooling, `plasma` declares the desktop, and the modules under `tools` declare what each tool
needs, so enabling a module installs only its own packages. paru is the AUR helper,
installed by `othala bootstrap` when no helper is; `OTHALA_AUR_HELPER` overrides which one is
called.

`othala sync pkg` installs what is declared and missing, and never removes anything: it cannot
tell a package this repository used to declare from one installed by hand, so pruning would be
guesswork with root privileges. Given no module names it installs the packages of every enabled module; given names, those
modules' and what they require.
A package listed in two modules is a mistake: it installs once, and removing it from one module
silently keeps it from the other.

Arch official repositories come first, and the AUR only when nothing official provides the
software (`tud` installs `python-eduvpn-client` from the AUR with its pinned upstream signing key,
and `app.eduroam.geteduroam` via a user Flatpak recipe).
Claude Code is not one of them: `tools/claude` downloads Anthropic's own release.

`modules/system/hardware/hardware.json` sits beside the `hardware` module's manifest, which has
no `install` recipe. It is keyed by
vendor — `cpu.amd`, `cpu.intel`, `gpu.amd`, `gpu.intel`, `gpu.nvidia` — and `othala hardware`
installs the groups that match what it detected, which is why `othala sync pkg` installs
nothing for that module. Official repositories only: a group that needed the AUR
could not be installed before a machine has a helper, so an `aur` key there is an error.

Detection reads `/proc/cpuinfo` for the CPU vendor and `/sys/bus/pci/devices/*` for every
display-class device's vendor, rather than calling `lspci`, which is not a declared package.
`OTHALA_HARDWARE=amd-cpu,amd-gpu` overrides it, as `OTHALA_OS_ID` overrides the distribution.
It also reads `/sys/bus/acpi/devices/*`, which the override does not replace: when an I2C-HID
touchpad (compatible ID `PNP0C50`) is present, `i2c_hid_acpi` goes into the initramfs, with every
GPIO controller whose driver is a loadable module (`pinctrl_tigerlake` on Tiger Lake). Without the
touchpad driver, an interrupt the touchpad raises during the LUKS prompt goes unserviced, the
kernel disables the I2C controller's IRQ, and the touchpad is missing after boot.
Two things follow from what it finds: those packages and the two generated `/etc` drop-ins (§2.4).
On an AMD machine the drop-ins are comments only, and that is the right answer —
amdgpu is in-tree, loads itself and needs no parameter; what matters there is `amd-ucode`,
`vulkan-radeon` and `MODULES+=(amdgpu)`.

`~/.config/othala/local.toml` holds per-machine state and is gitignored:

```toml
hostname = "thurisaz"
profile  = "laptop"          # laptop | desktop

[modules]                    # absent: every module this platform runs
enabled = ["zsh", "nvim", "theme"]

[modules.options]            # optional per-module selectable options
netbird = ["gui", "ssh"]

[merge.keep]                 # merged keys changed by hand that othala leaves alone
".config/kglobalshortcutsrc" = ["[services][foot.desktop] _launch"]

[packages]
extra = []
```

The "keep yours always" answer of `othala link` adds to `[merge.keep]` (cli docs/cli.md, Hand edits
of merged keys) and touches nothing else in the file. The file is edited in place with `toml_edit`, so comments
and ordering survive everywhere, inside those sections included.

A `preset` key, `[overrides]` tables, and the files in `~/.config/othala/presets/` and
`~/.config/othala/schemes/` from the theme engine stay on disk as user data and are no longer read.

This replaces the per-machine facts previously derived in `.chezmoi.yaml.tmpl`. Monitor
layouts, keyboard and pointer are the exceptions: they are System Settings', not othala's (§8).

`[update] require_signed = true` makes `othala repo pull` refuse a commit whose signature
`git verify-commit` does not accept, in the checkout.

Secrets stay in `pass` backed by GPG, outside this repository. othala configures the GPG agent
(including `SSH_AUTH_SOCK` via `gpgconf`) and references secrets by path; it stores none.

## 10. Bootstrap

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://raw.githubusercontent.com/brewcoua/othala/master/install.sh | sh
```

`install.sh` installs `git` and `uv` through `pacman` when missing, stages the managed checkout and launcher at `~/.local/bin/othala`, and offers to start `othala bootstrap`. It is kept
small enough to read before piping it to `sh`; what it checks, and how
`othala self update` works, is in the
[CLI specification](https://github.com/brewcoua/othala/blob/master/docs/cli.md#bootstrap-installer-and-releases).

`othala bootstrap` takes an Arch machine to the point where `othala setup` can run. It
runs five steps, each a command that exists on its own: `base` (`git`, `base-devel`), `helper`
(paru, built from source in a temporary directory, unless a working AUR helper is installed),
`checkout` (clone this repository to `OTHALA_ROOT`, default `~/.local/share/othala/config`, or
fast-forward it), `hardware` (what this machine's CPU and GPU need, §9) and `system` (the root-owned files and
system units, §2.4). It ends by naming `othala setup`.

`othala setup` runs seven steps, each only while the module it serves is
enabled: `checkout`, `modules` (the picker, then `module add` for the choice, which installs each
module's recipes and links its `home/`), `themes` (install the four Global Themes and fetch their
wallpapers) for `plasma`, `plugins` (Neovim and tmux) for `nvim`, `services` (user units) and
`defaults` (the default applications for pictures and video, in `~/.config/mimeapps.list`) for
`plasma`, and `login-shell` (`chsh` to zsh, last, so a failure never leaves an account with an
unusable shell) for `zsh`. On a terminal the picker asks which modules to use, with the enabled
ones ticked, and shows what each will install and link before asking to go ahead; `--modules a,b`
names them instead, and `--yes` answers the other questions.

Progress is kept in `~/.local/state/othala/bootstrap.json` and `setup.json`, so running either
again resumes at the first step that has not finished; `--from <step>` and `--only <step>` override
that. Every step being idempotent is what makes that cheap.

The greeter step is what makes the machine reachable without this repository: after the next
reboot `greetd` presents `tuigreet` on tty1 and starts the session with `startplasma-wayland`.

A machine set up before the split has one checkout at `~/.local/share/othala/repo`. The first
`othala update` moves it to the two new ones and prints an `info:` line to delete the old one once
`othala doctor` passes ([migration](https://github.com/brewcoua/othala/blob/master/docs/cli.md#migrating-from-localshareothalarepo)). A machine set up
before the Rust CLI migrates by running `install.sh` once.

## 11. Documentation set

The guides in `docs/` are indexed in [`docs/README.md`](docs/README.md).

| File | Covers |
|---|---|
| `docs/00-arch-install.md` | Installing Arch from the ISO through to first boot, ending at the single `curl … \| sh` line. |
| `docs/01-bootstrap.md` | What `install.sh`, `othala bootstrap` and `othala setup` do, environment variables, re-running, recovery. |
| `docs/02-stow.md` | The link layer: a module's `home/`, conflicts and backups, adding and removing a module. |
| `docs/20-plasma.md` | What the plasma module sets, the binds, the Global Themes, a merged key that reverts. |
| `docs/21-shell-env.md` | zsh layout, starship, foot, tmux, the toolbelt. |
| `docs/22-neovim.md` | Structure, plugin set, LSP servers, keymaps. |
| `docs/23-browser.md` | librewolf preferences and their rationale, extensions, theming. |
| `docs/24-agents.md` | The agent harnesses, Paseo, and the agents repository's links. |
| `docs/25-gpg.md` | GnuPG and YubiKey setup, SSH via `gpg-agent`, `pcscd`, touch notifications, backup swap and rotation. |
| `docs/26-searxng.md` | The local SearXNG: socket activation, the container, the engines, checking and stopping it. |
| `docs/27-tud.md` | TU Delft connectivity (`tud`) and academic tooling (`research`). |
| `docs/28-netbird.md` | NetBird mesh VPN, ML-KEM post-quantum protection, and selectable module options. |
| `docs/90-maintenance.md` | `othala update`, `doctor`, snapshots and rollback, transactions, assets, plugins, releases, the static checks. |
| `docs/91-troubleshooting.md` | Failure modes with symptoms and recovery. |
| `docs/99-migration.md` | chezmoi to othala, fish to zsh, Sway mapping tables, and the move to Plasma. |

The CLI is specified in the [CLI specification](https://github.com/brewcoua/othala/blob/master/docs/cli.md).

## 12. Conventions and checks

Rust conventions are in the [CLI specification](https://github.com/brewcoua/othala/blob/master/docs/cli.md#conventions).
Shell (`.ci/`): `set -eu`, shellcheck clean (`shellcheck -x`), `shfmt -i 4`
formatted, functions over inline blocks. zsh is exempt from both, because shellcheck has no zsh
mode and shfmt formats zsh as though it were bash, mangling constructs like
`(( $+commands[x] ))`; `zsh -n` stands in for them.
Naming: kebab-case files, `lower_snake` shell functions, `OTHALA_*` environment prefix.
Commits: conventional-commit prefixes.

### 12.1 Running the checks

`.pre-commit-config.yaml` is the gate and `.ci/check.sh` runs it over every file. The checks
run before a commit rather than after a push, so the feedback is immediate and nothing broken
leaves the machine. `.github/workflows/ci.yml` runs the same entry point on a runner, in a clean Arch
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
symlinks, shebang and executable-bit agreement, `shellcheck -x`, `shfmt -i 4`.

### 12.2 The repository's own checks

| Script | What it protects |
|---|---|
| `.ci/check-zsh.sh` | zsh parses, since shellcheck and shfmt cannot read it |
| `.ci/check-lua.sh` | Lua parses. Neovim only reports a syntax error when the session or the editor next starts, which is the worst possible moment |
| `.ci/check-readmes.sh` | Every module has a README whose first paragraph is its `module.json` description |
| `.ci/check-links.sh` | Every relative link in the documentation points at a file that exists, and so does every link to the cli docs when that checkout sits next to this one. Nothing else notices a renamed file, and a dead link in a repository whose purpose is rebuilding a machine from its own instructions is worse than no link |

## 13. Roadmap

Each phase has an explicit completion condition.

| Phase | Done when | Status |
|---|---|---|
| 0. Scaffold and CLI | `othala link`, `unlink`, `doctor` work against one trivial module | done |
| 1. Shell environment | zsh, starship, tmux, git, Neovim and the toolbelt usable on a fresh machine | done |
| 2. Appearance | Plasma's four Global Themes and each application's own config carry the look (§3); replaced the theme engine and preset library | done |
| 8. Docs and CI | Every file in §11 exists; CI gates every rule in §12 | done |
| 9. Bootstrap | `install.sh` takes a fresh Arch install to a working desktop unattended | done |
| 10. Rust CLI | One binary replaces `bin/` and `lib/`, with the same contracts, transactional changes, self-update and `othala diff` | done |
| 11. Repository split | The binary and the data are two repositories with a written compatibility check between them; `othala update` migrates `~/.local/share/othala/repo` | done |
| 12. Plasma | KDE Plasma is the only desktop; the earlier compositor and shell modules are removed | done |

Every command in the CLI specification, and every file listed in §11 and §12.2, exists. Phase 9 was not in the original plan:
it is the work §10 always specified, split out once phase 8 made clear that the documentation
was describing a script that did not exist.

Phase 9 also closed a gap the plan never noticed. Nothing anywhere installed a display manager,
so a machine provisioned exactly as specified booted to a TTY and had no way to start a
desktop session at all. `system/`, `othala system` and §2.4 are the answer, and the shape of
the answer — one root-owned file, copied rather than linked — is why it needed a section of its
own rather than a line in §10.

Phase 10 replaced the bash CLI once it had outgrown what bash does safely: hooks ran through
`sh -c`, a `die` inside `$(…)` only ended a subshell, the `local.toml` writer dropped comments,
and updating the CLI meant pulling the checkout it ran from. The Rust CLI was built beside the
bash one and held to it — the linker against stow's own plan — before the scripts were deleted.
