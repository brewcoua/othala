# The othala CLI

How the `othala` CLI behaves: commands, transactions, modules, the linker, the maintenance loop, installers, state files and checkout compatibility.

The config payload describes its layout, presets, emitters, assets, packages and system files in [`config/SPECS.md`](../config/SPECS.md).

The Python CLI, config and agents are versioned together in one managed Git checkout. The legacy Rust binary, installed at `~/.local/bin/othala`, reads a separate config checkout. Where their behavior differs, this reference names the implementation.

## Checkouts and environment

| Checkout | Variable | Default | Clone URL (override) |
|---|---|---|---|
| managed (Python) | `OTHALA_ROOT` selects a config payload for reading | `$XDG_DATA_HOME/othala/checkout` | `https://gitlab.com/futharkd/othala/cli.git` (`OTHALA_REPO`) |
| config (Rust) | `OTHALA_ROOT` | `~/.local/share/othala/config` | `https://gitlab.com/futharkd/othala/config.git` (`OTHALA_REPO`) |

Rust binary releases come from `https://gitlab.com/futharkd/othala/cli` (`OTHALA_RELEASES`). `othala root` prints the config payload's path. The `othala cd` zsh function changes into that directory.

`othala bootstrap` and `othala setup` can clone an absent checkout over HTTPS and print the `git remote set-url` line that switches it to SSH for pushing. In Python they clone the monorepo and leave any explicitly selected or legacy config checkout alone. `othala repo pull` fetches and fast-forwards the checkout; a dirty tree or diverged history stops it. In the same transaction it removes links to deleted module files. In Python, `repo pull` only moves the managed checkout and `--dry-run` uses the last fetched refs. `othala repo status` reports HEAD, upstream, uncommitted changes and compatibility without fetching.

### Paths

| Thing | Value |
|---|---|
| data dir | `$XDG_DATA_HOME/othala` (`~/.local/share/othala`) |
| config dir | `$XDG_CONFIG_HOME/othala`, holds `local.toml`, `presets/` and `schemes/` |
| state dir | `$XDG_STATE_HOME/othala` (`~/.local/state/othala`) |
| cache dir | `$XDG_CACHE_HOME/othala` |
| bin dir | `~/.local/bin` |
| generated | `<state>/generated`; backup `<state>/backup` |
| modules dir | `<OTHALA_ROOT>/modules`, holding `<layer>/<name>/{module.json,home,emit}` (see Modules) |
| exported to emitters and hooks | `OTHALA_ROOT OTHALA_CONFIG_DIR OTHALA_STATE_DIR OTHALA_DATA_DIR OTHALA_CACHE_DIR OTHALA_GENERATED_DIR OTHALA_BACKUP_DIR` |

A relative `OTHALA_ROOT` is resolved against the working directory. The linker uses each module's `home/` directory.

### Migrating from `~/.local/share/othala/repo`

Before the split, one checkout at `~/.local/share/othala/repo` held everything. The legacy Rust `othala update` moves a machine off it, in the `repo` step and one transaction:

1. clone the config checkout, if it is not there;
2. check it against the binary (see below);
3. unlink every package linked from the old checkout, then link the same packages from the new one.

It runs while `repo` exists, so an update that stopped halfway is finished by the next one. It does not delete `repo`: that checkout may hold commits that were never pushed, and removing a git checkout is not something a transaction can undo. It ends with `info: the old checkout is still at ~/.local/share/othala/repo; delete it once othala doctor passes`. A machine with `OTHALA_ROOT` pointing at `repo` is left alone.

The Python `update` leaves legacy checkouts in place. `install.sh` archives and links them once, as a transaction ([`cutover.md`](cutover.md)).

### Compatibility

The managed checkout versions the Python CLI and its config together. A separately selected config payload, or the config checkout used by Rust, can be ahead of or behind the running CLI. The config payload has an `othala.toml` at its root:

```toml
cli = ">=0.12.0"  # a semver requirement on the binary
schema = 8        # the layout of this checkout's data
```

The binary knows one schema (`CONFIG_SCHEMA = 8` in `src/compat.rs`), and every command checks the checkout first. A binary that does not meet `cli`, or reads an older schema than the checkout has, says `run othala self update`. A checkout whose schema is older than the binary reads says `run othala repo pull`. A checkout without an `othala.toml` is accepted. Raise `cli` in the data repository when it starts relying on something a release added, and `schema` (with the constant) when a data format changes in a way an older binary would misread.

`schema` here is the layout of a data repository. Config schema 5 is the module layout (see Modules): `modules/<layer>/<name>/` replaces `stow/`, `emit/` and `packages/`, and `local.toml` may carry `[modules]`. Config schema 6 is the manifest format of phase 2: `fedora` package lists, the `npm`, `git`, `repo` and `release` recipe kinds, and `distros`. A 0.11 binary reads schema 5 and would misread a schema 6 manifest, so it says `run othala self update`; a 0.12 binary asked to read a schema 5 checkout says `run othala repo pull`. Config schema 7 added the KConfig merge, and schema 8 the Plasma layout: the `plasma` module replaces `hyprland` and the shell, and the `gtk` and `qt` emitters go. Release 0.24.0 added the `uv` recipe kind, the `{"manifest": …}` release version and the TOML merge without a schema change: an older binary refuses them by name instead of misreading them, and `cli = ">=0.24.0"` sends it to `othala self update`. The separate `schema` field inside `theme.json` and `themes.json` (both `2`) versions the state files; see State files.

## Commands

| Command | Contract |
|---|---|
| `othala bootstrap [--from S\|--only S]` | Arch only: from an installed binary to a machine ready for `setup`, the system layer. Composition only; see Bootstrap below. |
| `othala setup [--modules M,…] [--preset P] [--from S\|--only S]` | Choose the modules this machine uses, install them and set up the desktop they make. On Arch and Fedora. See Setup below. |
| `othala module [list [--json]]` | Show prerequisites above their dependents. `*` marks enabled modules. `--json` returns one row per module. Alias `mod`. See Modules. |
| `othala module show <name>` | A module's description, status, requirements, service, emitters, how it installs on this machine (one line per recipe that applies) and the files it would link. |
| `othala module add [name…]` | Enable prerequisites first. For each module, write `[modules] enabled`, run the install recipes, link `home/`, render the emitters, then enable and start its `service`. Refuses a module or prerequisite that does not run here. |
| `othala module rm [name…]` | Report and disable enabled dependents before the named modules. Stop each module's service before unlinking its `home/`. Packages stay installed. |
| `othala module start\|stop\|status\|enable\|disable <name>` | `systemctl --user` on the module's `service` unit. An error for a module with none. `start` and `enable` run `systemctl --user daemon-reload` first, so a unit linked since the last reload, or a Podman quadlet's generated one, is found. |
| `othala link [module…]` | Link modules' `home/` into `$HOME`, backing up whatever is in the way. Defaults to the enabled modules. See The linker. |
| `othala unlink <module…>\|--all` | Remove the modules' links; `--all` is every enabled module. Leaves generated files and state alone. |
| `othala diff [--json]` | What `link` and `theme reapply` would change: links and generated files. Changes nothing. |
| `othala kde capture` | The keys of the merged KConfig files a module's fragment should learn about: keys that differ from the fragment, and keys no fragment names that changed since the last `link` (shortcuts: that left their default). Changes nothing. See Capturing System Settings changes. |
| `othala theme show [--json]` | Print the resolved state: the current look. |
| `othala theme wallpaper <path> [--screen <monitor>]` | Set the wallpaper without changing preset; re-derives colours when the preset matches them to its wallpaper. Survives `reapply`. `--screen` sets one monitor under `split`. |
| `othala theme wallpaper --own` | Drop the wallpaper set by hand for the base preset's own; the overrides stay. |
| `othala theme reapply` | Re-run the enabled modules' emitters against the current state. Use after editing a scheme. |
| `othala theme set <key> <value>…` | Write `[overrides…]` into `local.toml`, then apply. Keys are dotted: `scheme`, `wallpaper_mode`, `shape.radius`, `colors.primary`. `layout.*` is refused: the layout belongs to Plasma. A value is read as JSON where it parses and as a string otherwise. Takes any number of pairs. |
| `othala theme unset <key>…\|--all` | Drop overrides, then apply. |
| `othala theme index` | Rebuild the catalogue (see The catalogue). |
| `othala theme check` | Shipped presets, schemes and the wallpaper manifest agree. |
| `othala preset list [--json]` | Every preset: the shipped ones (`presets/` in the config repository, read-only) and the user's (`~/.config/othala/presets/`). `*` marks the base preset in force and a user preset whose look is the current one. |
| `othala preset save <name>` | Save the base preset, the `[overrides]` and the wallpapers as they are now as a user preset, replacing one of that name. Refuses the name of a shipped preset. |
| `othala preset use <name>` | Apply a preset in one transaction. A shipped one sets `preset = "<name>"` in `local.toml`, clears `[overrides]` and takes its own wallpaper. A user one sets its base and brings back its overrides and wallpapers; a picture no longer on this machine is dropped with a warning, and the base's own wallpaper stands in. |
| `othala preset rm <name>` | Delete a user preset. Refuses the name of a shipped preset. |
| `othala scheme list [--json]` | Every scheme: the shipped ones (`schemes/` in the config repository, read-only) and the user's (`~/.config/othala/schemes/<name>.json`, the same shape). `*` marks the one in use; `--json` is an array of `{scheme, name, variant, description, active, user}`. A user file is read before a shipped one of the same name. |
| `othala scheme copy <src> <new>` | Copy a shipped or user scheme to a user scheme, with `name` set to `<new>`. Refuses a name that is already a scheme, shipped or the user's. |
| `othala scheme set <name> <role> <value>…` | Edit a user scheme: `<role>` is one of the 34 roles, `<value>` a `#rrggbb` or a key of the scheme's own palette. Nothing is written unless every pair is good. Reapplies the look when it is the scheme in use. Refuses a shipped scheme. |
| `othala scheme rm <name>` | Delete a user scheme. Refuses a shipped scheme, the one in use, and one a saved preset uses. |
| `othala emit <app> [--stdout]` | Render one emitter, found in any module whether or not it is enabled, against the current look; `--stdout` prints what it would write. |
| `othala assets fetch\|verify\|prune` | Install, check and tidy the wallpaper collection; report the presets' fonts. See Assets. |
| `othala wallpaper add <url>\|rm <id>…\|tag\|list [word…]` | Grow, shrink and search the wallpaper collection. See Assets. |
| `othala system` | Copy the config checkout's `system/` into `/` with sudo, backing up anything that differs, and enable the system units. The files and units are specified in the config repository's SPECS.md section 2.4. |
| `othala hardware` | Detect the CPU and GPU, install the matching groups of `modules/system/hardware/hardware.json`, install the two generated `/etc` drop-ins and regenerate what reads them, and write `~/.config/environment.d/90-othala-hardware.conf` (`KEY=value` lines, read by the systemd user manager a Plasma session starts from). |
| `othala display primary <output>` | Make the output KScreen's primary (`kscreen-doctor output.<output>.priority.1`). KScreen keeps the layout, set in System Settings; the wallpaper modes read the monitors and the primary from `kscreen-doctor -j`, and a `split` wallpaper is reapplied. |
| `othala sync [pkg\|plugins\|all] [module…]` | Reconcile declared against installed. `pkg` runs the install recipes (see Recipes) of the named modules and what they require, plus `[packages] extra`; with no names, of every enabled module. It never removes. |
| `othala snapshot <command…>` | Take a snapper `pre` snapshot, run the command, take the `post` snapshot, exit with the command's status. Aliased to `snp`. See Snapshots. |
| `othala update` | Update the checkout → migrate `[modules]` → system upgrade → declared packages → recipe updates → `hardware` → `link` → `theme reapply` → `system` → `doctor`. See The maintenance loop. |
| `othala doctor [--json]` | Verify the binary, the checkout, links, dependencies, services, fragments and unfinished transactions. The theme and assets sections are skipped while the `theme` module is not enabled. The plasma section warns when the `plasma` module is enabled and no `plasmashell` runs. Non-zero exit on problems; warnings do not count. |
| `othala self version` | Print `othala <version>`. |
| `othala self update [--check] [--to X.Y.Z]` | Update the managed checkout in Python, or install a release over the Rust binary. `--check` only asks. |
| `othala repo pull\|status` | See Checkouts and environment. |
| `othala txn list\|show <id>\|rollback <id>` | What othala changed, and undoing it. `othala history` is `txn list`. |
| `othala heal` | Rolls back every unfinished transaction, oldest first, without asking: for a machine where nothing can prompt. Exits non-zero when a rollback fails. `--dry-run` lists what it would roll back. See Transactions. |
| `othala root` | Print the config checkout's path. |
| `othala cd` | A zsh function; see Checkouts and environment. |
| `othala completions <shell>` | Print shell completions. |

Global options: `-n`/`--dry-run` (every mutating command: print the plan, change nothing), `-v`/`-q`, `--color auto|always|never`, `-y`/`--yes` (answer confirmations) and `--no-input` (never prompt). They may trail the command, except after `snapshot`.

`local.toml` names the base look with `preset = "<name>"`, above the `[overrides]` sections. Themes are no longer a concept: the old looks are shipped, read-only presets. A file from before reads the same without a migration step: `theme = "<name>"` is accepted as `preset` (in user presets too) and is rewritten as `preset` by the next command that writes the file, and `[overrides.layout]` is dropped with one warning (`othala theme unset layout` removes it), because the layout is Plasma's now. The `[input]` and `[idle]` tables, which `othala desktop` kept before System Settings took keyboard, pointer and idle over, are no longer read; `othala update` warns about them once and leaves the file alone. A `[modules] enabled` naming `hyprland` or `shell` is rewritten by `othala update`: `hyprland` reads as `plasma`, `shell` is dropped.

## Output, prompts and exit codes

Results go to stdout; everything else goes to stderr. Stderr is coloured and carries glyphs when it is a terminal, `NO_COLOR` is unset and `TERM` is not `dumb`; `OTHALA_COLOR=always|never` (or `--color`) overrides that, as do `CLICOLOR_FORCE` and `FORCE_COLOR`. Everywhere else it is one `info:`, `warn:` or `error:` line per message. An error's first line is always the human reason, so it stands alone in a log or a notification; a `hint: run othala …` line may follow it. The scripts under `.ci/` in the config repository print the same prefixes. `bootstrap`, `setup` and `update` also keep a plain log of each run under `~/.local/state/othala/logs/`, the last ten of each, and name it when they fail.

Exit codes: 0 success, 1 failure, 2 a usage error. `snapshot` exits with its command's status.

The CLI prompts only when stdin and stderr are both terminals and neither `--no-input` nor `CI` is set. Otherwise a question with a default takes it, and a confirmation that guards something destructive fails and asks for `--yes`.

Every command except `root` and `self version` refuses to run as root. Privilege is `sudo --` with an argv, for pacman, dnf, `othala system` and snapper, and nothing else. No command runs through a shell, and every name from the command line or a data file is validated before it reaches a path.

A program that drives the binary can rely on these: on failure the exit code is not 0 and stderr carries a last line `error: <message>`, in the form `level: message` that `src/ui/log.rs` documents as byte-stable (a pipe is not a terminal, so no glyphs); every `Mark::Error`, `Failed`, `Blocked` and `RevertFailed` renders as `error`. `--json` exists on `theme show` (the state file as written), `preset list`, `scheme list`, `wallpaper list`, `diff`, `doctor`, `history`, `txn list`, `txn show` and `self update --check`.

## Transactions

Every change othala makes is planned before anything changes, then applied in a transaction: each change is recorded in a journal under `~/.local/state/othala/txn/<id>/` before it is made, checked after, and undone in reverse order when a later one fails. A file that is replaced or removed is kept until the transaction commits, so an undo restores the bytes that were there. Each command is one transaction, and `bootstrap`, `setup` and `update` one per step, since undoing a whole bootstrap is neither possible nor wanted.

Some changes cannot be undone and are ordered last within their step: a package transaction, which snap-pac brackets with a snapshot pair instead, and reload hooks, which only ever warn. A transaction left unfinished by a crash or a kill is found by the next command, which offers to roll it back on a terminal and otherwise refuses to change anything until `othala txn rollback <id>` has run. `doctor` reports one too. The newest 20 transactions are kept for `othala txn list`.

`othala heal` is that rollback without the question: it rolls back every unfinished transaction, oldest first, and exits non-zero if one fails. Run it on a machine where nothing can prompt. It takes the lock itself, since the lock check that guards other commands refuses while a transaction is unfinished. In Python, rolling back a move recreates the original parent directory when the move had removed it; the Rust binary fails that rollback.

**Guarded installers.** Installers append to shell rc files, and here those files are links into the config checkout, so a write would land in the repository. Every install recipe other than `pkg` (see Recipes) runs between two `GuardFiles` ops. `begin` follows each of `~/.zshrc`, `~/.zshenv`, `~/.bashrc`, `~/.profile`, `~/.bash_profile` and the files under `~/.config/fish/` to its real file and stashes the bytes and mode. `end` puts back whatever changed, removes a file the installer created, relinks a link it replaced, and logs each line the installer added as a warning, so a line that is needed can go into the module's own zsh fragment. Reverting `begin` (a failure, Ctrl+C, `othala heal`) restores the same files whether or not `end` ran. A directory an installer created under `~/.config/fish/` is left.

**Progress.** A transaction says what it does, one line per op, with the prefix scripts match on: `plan:` for a dry run (then `<scope>: N to change, M already done (dry run)`), `skip:` for an op already done (shown with `-v`), `ok:` once an op is applied and checked (also for one only a snapshot can take back), `warn:` for a reload hook that failed, and `error:` for a blocked, failed or unrevertable op. When it settles it prints `<scope>: N ok, M skipped, K failed (txn <id>)`, after a failure too, where `K` counts the op that failed and `info: reverted: <op>` lines come before it; an op a snapshot has to undo prints `warn: <op>: not undone by othala; use the snapper pre/post pair` in place of its revert. The Python CLI prints this for `module add` and `module rm`; its other commands print the lines they print today.

Mutating commands take an exclusive lock on `~/.local/state/othala/othala.lock`, so two commands run one after the other.

## Modules

A module is the unit `othala` links, installs and themes. The config repository holds one directory per module, grouped by layer:

```text
modules/<layer>/<name>/
├── module.json   # the manifest, required
├── home/         # linked into $HOME
└── emit/<app>/   # emitters, each an emit.toml and its templates
```

A directory under a layer without a `module.json` is not a module. A module may hold other data beside these: `modules/system/hardware/` also holds `hardware.json`, which `othala hardware` reads.

**Layers.** The layer is the directory, not a manifest field. `system`, `desktop` and `tools` are the only layers; another name is an error. A layer decides where its modules run: `system` and `desktop` on Arch only, `tools` on Arch and Fedora (`Layer::runs_here`). On any other distribution no layer runs. A module also needs a way to install on this machine: it runs here when its layer does and it has either no `install` recipes or at least one that applies (`Module::runs_here`). A `tools` module with only an `arch` package list does not run on Fedora. The module's name is its id across layers (`othala module add nvim`), and the same name in two layers is an error.

**Manifest.** `module.json`, with unknown fields refused:

| Field | Type | Meaning |
|---|---|---|
| `label` | string | Required. A few words, shown by `module list`. |
| `description` | string | Required. Shown by `module show`. |
| `requires` | [module name] | Enable prerequisites before a module. Disable enabled dependents before removing a prerequisite. A cycle or an unknown name is an error. |
| `install` | [recipe] | How the module puts software on the machine. Every recipe that applies here runs, in list order; the kinds are in Recipes below. |
| `emit` | [emitter name] | The emitters in the module's `emit/`. The list must match the directories there that hold an `emit.toml`, or loading fails. An emitter name in two modules is an error. |
| `service` | string or null | A user unit, which the `start`, `stop`, `status`, `enable` and `disable` verbs pass to `systemctl --user`. `module add` enables and starts it after linking (`daemon-reload`, then `enable --now`); a unit that fails to start is a warning, and the module stays added. `module rm` disables and stops it before unlinking. |

**Distributions.** The distribution is `ID` in `/etc/os-release`, or `$OTHALA_OS_ID` when that is set: `arch` or `fedora`. Any other value means no layer runs and `module add` refuses everything. Arch installs with `pacman` and, for AUR packages, the first AUR helper found (`OTHALA_AUR_HELPER`, then `paru`, then `yay`); Fedora installs with `dnf`, has no AUR. `othala bootstrap` provisions Arch only; every other command runs on both. `doctor` warns on a distribution that is not Arch, and does not check the hardware packages on Fedora, whose `hardware.json` lists pacman packages only.

### Recipes

`install` is a list of recipes, each with a `kind`. Every recipe that applies on this machine runs, in list order, not only the first. `pkg` applies when it lists packages for this distribution; every other kind applies everywhere unless it names `distros` (`["arch"]`, `["fedora"]`, or both), and `repo` applies on Fedora only. Fields not listed for a kind are refused.

| Kind | Fields | What it does |
|---|---|---|
| `pkg` | `arch`, `fedora`: lists of a name or `{"name": "...", "aur": true}` | Installs what is missing with the distribution's package manager. The `aur` flag is Arch only; on a `fedora` entry the manifest fails to load. The first `pkg` recipe with a list for this distribution is the module's list. |
| `npm` | `packages`, `prefix` (under `~/`, default `~/.local`; no `..`), `manager` (`npm`, the default, or `pnpm`), `distros` | `npm install --global --prefix <prefix>`, skipped when every package is already in `<prefix>/lib/node_modules`. With `pnpm`, `pnpm add --dir <prefix>` into a project of its own, skipped when every package is in `<prefix>/node_modules`; dependency build scripts are not run, and the install does not fail for skipping them, so a package that needs one is not supported. A name has no version and is lowercase. `othala update` runs `npm update --global` or `pnpm update --latest`. |
| `uv` | `packages`, `python` (a version like `3.14`), `distros` | `uv tool install [--python <python>] <package>` for each package not yet under `~/.local/share/uv/tools/<package>`; the tool's commands land in `~/.local/bin`. A name is a plain PyPI project name, with no version or extras. `othala update` runs `uv tool upgrade` for the installed ones. Needs `uv`. |
| `git` | `url` (https), `dest` (under `~/`), `links`, `distros` | A shallow `git clone` into `dest`. Skipped when `dest` is already a clone of `url`; blocked when it holds anything else. Undone by removing what it made. (The Rust binary's revert refuses to remove a clone under `~/` and leaves the transaction `revert-failed`; the Python CLI removes it, and either rolls back the other's journal.) `links` maps a path under `~/` to a file in the clone, relative to `dest`; `link` places them (see The linker). |
| `repo` | `fedora`: the https URL of a `.repo` file | Adds a dnf repository with `dnf config-manager addrepo --from-repofile`. |
| `release` | below | A binary or archive from its publisher, checked before it is placed. |

An example of each of the other kinds, and an `npm` with `pnpm` and a `prefix`, then the rules:

```json
{ "kind": "npm", "packages": ["pyright"], "distros": ["fedora"] }
{ "kind": "npm", "manager": "pnpm", "packages": ["@example/web"], "prefix": "~/.local/share/example" }
{ "kind": "uv", "packages": ["mistral-vibe"], "python": "3.14" }
{ "kind": "git", "url": "https://github.com/zsh-users/zsh-completions.git", "dest": "~/.local/share/zsh/zsh-completions" }
{ "kind": "repo", "fedora": "https://repo.librewolf.net/librewolf.repo" }
```

- **Order.** For the modules being installed, every `repo` recipe runs first, then one package-manager command installs all the `pkg` lists, then the other recipes run in module order and list order. A recipe other than `pkg` runs inside the `GuardFiles` pair (see Transactions).
- **Repositories.** A `repo` recipe fetches the file and prints each section's id, `baseurl` and `gpgkey`, then asks; the default is no, `--yes` answers, and without a terminal the answer is no and the recipe fails with `pass --yes to add it`. It adds nothing when `/etc/yum.repos.d/*.repo` already has a section with the same id or `baseurl`, so running it twice never duplicates a repository. Only a project's own, official repository belongs in a module. Adding one is not undone by a rollback.
- **Updates.** Nothing is pinned in a module. `sync pkg` and `module add` install what is missing, and `release` recipes reinstall the publisher's latest version every time. `npm`, `uv` and `git` recipes, once installed, are left alone by `sync`; `othala update` brings them up to date in its recipe updates step (`npm update --global --prefix <prefix>`, `uv tool upgrade`, `git pull --ff-only` in a clone the recipe made).

**`release`.**

```json
{
  "kind": "release",
  "version": "https://downloads.example.org/stable",
  "url": "https://downloads.example.org/{version}/{platform}/tool",
  "platforms": { "x86_64": "linux-x64", "aarch64": "linux-arm64" },
  "dest": "~/.local/share/tool/versions/{version}",
  "links": { "~/.local/bin/tool": "{dir}" },
  "verify": { "checksums": "https://downloads.example.org/{version}/SHA256SUMS" }
}
```

| Field | Meaning |
|---|---|
| `version` | Where the latest version comes from: an https URL whose body is the version, `{"github": "owner/repo"}` for that repository's latest GitHub release, or `{"manifest": "<https URL>"}`, a JSON document `{"version", "url", "sha512"}` that names the download too (the URL may use `{platform}`). |
| `url` or `asset` | Exactly one, except with a `manifest` version, which takes neither. `url` is the download. `asset`, with a GitHub `version`, is the name of an asset of that release. Both are templates. |
| `platforms` | Maps `uname -m` (`x86_64`, `aarch64`) to the publisher's name for it. An architecture with no entry fails with `no release for <arch>`. |
| `dest` | Under `~/`; its last component contains `{version}`. A plain download is placed at `dest`, a gzipped binary (`.gz`, not `.tar.gz`) is decompressed to it, and an archive (`.tar.gz`, `.tar.xz`, `.zip`) is unpacked into it. One directory or file per version. The sha256 covers the download as published. |
| `links` | Maps a path under `~/` to what it points at: `{dir}` (`dest`) or `{dir}/path` inside an unpacked archive. A plain file can only be linked as `{dir}`. At least one. |
| `verify` | Where the sha256 comes from; see below. Optional. |
| `distros` | As for the other kinds. |

The templates use `{version}` (the tag without a leading `v`), `{tag}` and `{platform}`; `links` values also have `{dir}`. After the links point at a new version, the directory they pointed at before is removed.

Before anything is downloaded, othala logs the origin, the version, the verification method and, for a signed manifest, the key's fingerprint. The sha256 comes from, in the order the recipe says:

| `verify` | Source |
|---|---|
| `{"manifest": {url, signature, key, fingerprint, checksum}}` | A JSON manifest with a detached gpg signature. The key is downloaded from `key` into a fresh keyring under `~/.cache/othala/release/`, so the user's keyring is never touched; it must be the pinned 40-digit `fingerprint`, and the signature must be a valid one by it. `checksum` is the dotted path in the manifest to this platform's sha256 (`platforms.{platform}.checksum`). Needs `gpg` (`install gnupg`). |
| `{"checksums": "<url>"}` | A checksum file published with the release: `SHA256SUMS`-style lines (`<hex>  [*]<name>`), or a file holding one bare digest. |
| absent, GitHub release | The `digest` GitHub records for the asset, when it has one. |
| absent, `manifest` version | The manifest's `sha512` (128 hex digits). It comes unsigned from the host that serves the binary, so it guards against a corrupt download more than a malicious one; othala says so in the log line. A `manifest` version refuses `verify`. |
| absent, no digest | Nothing. othala logs `warn: <module>: <asset> is unverified: nothing publishes a checksum for it` and installs it. |

A recipe that names `manifest` or `checksums` has promised a check. When the evidence cannot be had (the file does not download, or does not list the asset) othala asks `Install <version> without that check?`. The default is no, `--yes` does not answer it, and without a terminal it refuses with `needs an answer`. Evidence of tampering always refuses and installs nothing: a key that is not the pinned fingerprint, a signature that does not hold, or a download whose sha256 differs from the one verified.

**Enabled modules.** `local.toml` holds the choice:

```toml
[modules]
enabled = ["zsh", "nvim"]
```

Every command that acts on modules uses the enabled list plus its transitive prerequisites. With no `[modules]` table, the list defaults to modules that run on this machine and their prerequisites. `enabled = []` is an explicit empty list. `module add` and `module rm` preserve the rest of the file and its comments. The first `rm` without a table writes the default list minus the requested modules and their enabled dependents. Other prerequisites stay enabled. Use `othala module rm agents --dry-run` to list affected modules before disabling them.

`module list` shows every dependency. A module that has several prerequisites appears under each of them, with its own dependents expanded once. The tree marks modules unavailable because of their layer, recipe, or a prerequisite. `module list --json` retains the `runs_here` field for the module's own layer and recipes and lists prerequisites separately in `requires`.

On a terminal, `module add` with no names lists available disabled modules. `module rm` with no names lists enabled modules. Enter with no selection to leave the enabled list alone. Omitted names return exit code 2 with `--no-input`, `--yes`, CI, or without a terminal. Names on the command line skip the picker.

**Migration.** The first `othala update` after the pull that brings schema 5 runs once, right after the checkout compatibility check. A machine with no `[modules]` table gets `enabled` set to the modules it has links for, the modules with no `home/` that run here (they leave no link to find, and their packages and emitters were in use), and what they all require, so nothing it uses is dropped. A module counts as linked when a link at one of its `home/` paths points into that `home/` or, for a pull that has just deleted `stow/<package>/`, into the old stow package of that name . The same transaction relinks those modules from `home/`, and removes links into the old `stow/` whose target no longer exists and which no module replaces. A machine with no such links keeps the default and no table is written. Writing the table is what makes the next run a no-op; a machine that already has one is left alone.

**Renamed modules.** When a module is split, renamed or removed, `RENAMED` in `src/module.rs` maps the old name to its successors: `agents` became `agents-common` and `opencode` in 0.13.0, and `agents-common` became `claude` and `opencode` was removed in 0.18.0 (`agents` maps to `claude` while the checkout has no `agents` module), and `pi` became `agents` in 0.23.0; since 0.24.0 the checkout has a `pi` module again, which `RENAMED` then leaves alone. A name in the enabled list that the checkout no longer has, and that `RENAMED` knows, reads as those of its successors the checkout has, or as nothing. Any other name the checkout lacks is skipped with a warning, and stays in `local.toml`. `othala update` writes the mapped list back to `local.toml` after the pull, logging `renamed agents-common to claude` or `opencode was removed`; the pull has already removed the links into the old modules' `home/`, and the link step makes the successors'. A name the checkout still has is never renamed.

## The linker

`othala link` is a native linker with the semantics of `stow --target "$HOME" --no-folding --restow`, so a tree stow linked is already in the state it plans. A package is a directory whose contents mirror `$HOME`. In the config checkout a module's `home/` is its package, named after the module, and a module without a `home/` has nothing to link; there is no `stow/` directory. No package is named in the code. `link` and `unlink` with no module name act on the enabled modules; a name that is not a module is an error. Four constraints apply, each because the alternative causes a specific failure.

**Never fold.** Stow's default "tree folding" replaces a missing target directory with a single symlink, so `~/.config/foot` becomes a link into the checkout. Anything written into that directory afterwards, including a generated fragment, lands inside the working tree and shows up as an untracked file. The linker creates real directories and links individual files, with a relative link computed from the link's own directory, exactly as stow wrote them. Stow's default ignore list is honoured and nothing else: version-control names and editor backups anywhere, `README*`, `LICENSE*` and `COPYING` at a package's top level.

**Never adopt.** Stow's `--adopt` resolves a conflict by moving the user's existing file into the checkout, silently overwriting tracked content with whatever was on the machine. The linker has no such mode; a conflict is backed up instead.

**Re-linking is a no-op; `unlink` removes.** A link already in place is skipped, which is what makes `othala link` idempotent. `othala unlink <package>` removes exactly the links that point into that package, which is what makes a module's removal clean. A link counts as ours only when it resolves into a checkout, and a symlinked parent directory is never followed out of `$HOME`.

**Files that leave a package.** `link` removes a link into the checkout whose file is gone, in every directory of the packages it links, as stow did. It also walks the subdirectories no package has any more, so a whole subtree that left a module goes too, with the directories it empties; a directory holding a file or a link that is not ours is left, and nothing below it is read. A directory where a link now belongs, holding only such links, is replaced by the link without a backup: a skill directory of file links becomes one link into a clone.

**Links into a clone.** A module's `git` recipe can name `links`, a map from a path under `~/` to a file in its clone: `{"~/.config/opencode/AGENTS.md": "AGENTS.md"}`, and a file may be a directory: `{"~/.agents/skills/grill": "skills/grill"}`. `link`, `unlink`, `diff` and `doctor` treat each as a file of the module's `home/`, and the recipe's `dest` counts as a checkout, so a link into it is ours. The clone stays free of any othala layout; the module decides where its files go. A path that the module's `home/`, or another module, also places is refused. A file not yet in the clone, before `sync pkg` has run the recipe, is skipped with a warning. Only recipes that apply on this distribution count; on one othala does not know, only those without `distros`. Several modules may name the same clone, each with its own `links`: `sync pkg` clones it once and `update` pulls it once, and two recipes that give the same `dest` different URLs fail the sync.

**Never link a generated file.** Hybrid configs include generated fragments by absolute path under `~/.local/state/othala/generated/`, never a path beside the config. Even if `--no-folding` were dropped, a generated file could not land in a checkout.

**Merged outputs.** An output with `merge = "kconfig"` is read as a KConfig fragment and its keys are set in the existing file, the way a `merge/` file is: keys othala does not set are kept, a missing file is created, and nothing is written when the result equals the file. Without `merge` the output replaces the file. `"kconfig"` is the only value.

**Fallback outputs.** An emitter output may name a `fallback`, a static file in its emitter directory (`fallback = "foot.ini"` beside `path` and `template` in `emit.toml`; loading fails when the file is missing). `link`, and `module add` while no preset is active, write each enabled module's fallback to its output path when nothing is there yet (a dangling link counts as something), then run that emitter's reload hooks, except the ones that need a theme (`gsettings`, `plasma-wallpaper`). An existing output is never touched, and the next `theme reapply` or `preset use` overwrites the fallback with the rendered file. The output path renders with `paths`, `vars` and `profile` only. This is what lets a module that includes a generated file, such as foot, work on a machine without the `theme` module. `diff` and `doctor` do not show pending fallbacks.

**Merged files.** A module may hold `merge/`, a tree of JSON and KConfig files that mirrors `home/`. For a program that rewrites its own settings file, a link into the checkout would send those writes into the repository. `link`, and so `module add` and `setup`, read the real file in `$HOME` (missing counts as `{}`), set each value of the module's file in it, and keep every other key and their order, appending new keys at the end. The merge is deep: an object in the module's file is walked into, so `{"daemon": {"listen": "…"}}` sets `daemon.listen` and leaves the other keys the program keeps under `daemon` (a password hash, say) alone; anything else, an array included, is one value that replaces the file's whole. An object where the file has a non-object replaces it. The file is written as 2-space JSON through the transaction, with a backup, and only when that changes something, so a second `link` writes nothing. A target that is not a JSON object, or is a link, is refused with a hint. A file whose name ends in `.toml` is merged the same way, tables walked into like objects, through `tomlkit`: the target's comments, layout and other tables stay, a changed key keeps its place, and new keys are added after the existing top-level keys or as new tables at the end. A target that does not parse as TOML is refused. Any other name is a KConfig fragment (the rc files of Plasma): every `key=value` it sets goes into the same group of the target, with the value as written (escapes are carried, not interpreted); everything else in the target, comments and blank lines included, stays as it is. A changed value keeps its line and the target's spacing around `=`, a new key goes at the end of its group, a new group at the end of the file. A fragment may hold groups `[Group]` and `[Group][Sub]`, comments and `key=value` lines, and nothing else: `$` flags (`[$i]`, `key[$e]`), localised keys (`key[fr]`) and keys outside a group are refused with the file and line. The target may hold them, and they are carried; only a `$i` on the group or key the fragment sets is refused, naming the file and key, since KConfig would ignore the write. A missing target counts as empty. `unlink` leaves the file. `diff` shows a pending merge and `doctor` warns about it under links.

**Hand edits of merged keys.** othala records the value it last wrote for each key of a `merge/` file in `~/.local/state/othala/merged.json`: a KConfig key as `[Group][Sub] key`, a JSON or TOML key by its path, `daemon.listen` (or, when a part holds a dot, the path as a compact JSON array such as `["models","a/b.c"]`, the same name `[merge.keep]` takes), with its compact JSON value. When the file holds a value that differs from both that record and the module's, or the recorded key is gone (System Settings deletes a key reset to its default), the key was changed by hand. `link`, `module add`, `setup` and `update` then ask, per key, in a terminal:

```text
~/.config/kglobalshortcutsrc [services][foot.desktop] _launch was changed by hand
> keep yours: Meta+Shift+T
  keep yours always
  take ours: Meta+Shift+Return
```

"keep yours" leaves the key this run and asks again on the next. "keep yours always" adds it to `local.toml`, and the key is never written or asked about again; delete the entry to hand it back to the module:

```toml
[merge.keep]
".config/kglobalshortcutsrc" = ["[services][foot.desktop] _launch"]
```

"take ours" writes the module's value. Without a terminal, or with `--yes`, the hand edit is kept with a warning, since keeping loses nothing. A key with no record yet takes the module's value without a question, so the first run after the record was introduced only fills it. `diff` lists each hand-edited key with both values, `doctor` warns about it under links. Emitter outputs with `merge = "kconfig"` (the theme's fonts, icons and cursor) are not asked about, as applying a preset means taking its look, but a key in `[merge.keep]` is left alone there too.

**Capturing System Settings changes.** `othala kde capture` reads each KConfig file the enabled modules merge (JSON targets are skipped) and prints, per file, the keys a module's fragment should learn about, in the file's order under their `[Group]` headers. A key the fragment names and the file holds with another value is always printed with the file's value, preceded by a `# fragment: <value>` line. A key no fragment names is printed when it is news:

- `~/.config/kglobalshortcutsrc`: the key's value is `current,default,label`, split on the first two commas that are not escaped, and the key is printed when `current` is not `default`. A value of another shape, such as `_k_friendly_name`, is never printed.
- Every other file: the key is new, or its value changed, since the copy `link` kept of the file (see State files). A key removed since then is not printed. A file with no copy yet prints one line, `# <path>: no copy from a link yet; run othala link first`, and no keys.

```text
# ~/.config/kwinrc

[Windows]
# fragment: true
FocusPolicy=false
BorderSnapZone=10
```

A file with nothing to report prints nothing. Copy the lines you want into the module's `merge/` file and drop the `# fragment:` comments. `$` flags are dropped from the printed keys, and localised keys (`key[fr]`) and keys outside a group are skipped, since a fragment cannot hold them. A key a fragment sets and the file lacks is not listed, and `[merge.keep]` is ignored. The command writes nothing.

### Conflicts and backups

`othala link` plans every package before it changes anything. Any target path that already exists and is not a symlink into a checkout is moved to `~/.local/state/othala/backup/<timestamp>/`, preserving its relative path, with a rename rather than a copy. Each link is written under a temporary name and renamed into place, so a path is never missing in between. The whole run is one transaction: if a step fails, the links already made are removed and the backups moved back.

The backup directory is never pruned automatically. To restore a file, copy it back and run `othala link` again, which backs it up again.

## State files

The binary writes these under `<state>` (`~/.local/state/othala`); emitters and the prompt read them.

`theme.json` (`State`, `src/theme/model.rs`) is the resolved look, pretty JSON and a trailing newline (`State::to_bytes`):

| Field | Type |
|---|---|
| `preset` | PresetName: the shipped preset the look is based on |
| `name` | string |
| `scheme` | SchemeName |
| `variant` | `"dark"` or `"light"` |
| `wallpaper` | `{id: string?, path: string?, override: bool, mode: "duplicate"\|"split", screens: {monitor: file}}` (`Wallpaper`) |
| `colors` | role -> `#rrggbb`, 34 roles (`ROLES`): base surface surface_alt overlay on_surface on_surface_dim primary on_primary secondary on_secondary tertiary accent success warning error on_error border border_active ansi0..ansi15 |
| `shape` | `{radius:u32, gap:u32, border:u32, blur:bool, opacity:number}` (`Shape`) |
| `fonts` | `{ui:string, mono:string, size:number}` (`Fonts`) |
| `applied_at` | string (UTC stamp); absent in catalogue entries |
| `schema` | int, currently 2 (`theme::model::SCHEMA`); separate from the checkout schema. 0 or absent in a file written before it existed |

`themes.json` is the catalogue, described next. Its top level is `schema` (the same constant), `generated_at`, `presets[]`, `schemes[]`, `wallpapers[]`, `broken[]` and `overrides{}`; a user preset's `preset` is its own name, and shipped presets come first, sorted, then the user's. A user scheme (in `~/.config/othala/schemes/`) has `user` true.

`merged/<path>` is a copy of each merged KConfig target (`merged/.config/kwinrc` for `~/.config/kwinrc`) as it stood right after the last `link`, `module add`, `setup` or `update` merged into it, with the module keys and everything else in the file. It is written through the same transaction as `merged.json`, so a dry run leaves it alone, and `othala kde capture` compares the live file with it.

## The catalogue

Showing what every preset would look like before any is applied must not mean resolving each one on the spot. The reconciliation is a file. `othala theme index` resolves every preset, shipped and the user's, and writes `~/.local/state/othala/themes.json`, so a preview can read it rather than run a subprocess. The entries are these:

```jsonc
{
  "schema": 2,
  "generated_at": "2026-09-23T11:04:12Z",
  "schemes":    [ { "scheme": "nocturne-dark", "variant": "dark", "user": false,
                    "palette": { "night": "#0e1119" },     // key -> #rrggbb, for a role editor
                    "colors": { } } ],                       // role -> #rrggbb, resolved
  "wallpapers": [ { "id": "wallhaven-ml9g38", "path": "…", "thumb": "…",
                    "themes": ["nocturne"], "attribution": "…",
                    "tags": ["clouds", "scenery"] } ],      // the manifest's, from wallhaven
  "presets":    [ /* each preset exactly as theme.json would hold it, minus applied_at and schema and
                     plus wallpaper.thumb, so an entry can be previewed unchanged. "preset" is the
                     entry's own name (a user preset's, not its base) and "shipped" says which kind */ ],
  "broken":     [ { "preset": "aurora", "error": "…is not on this machine" },
                  { "preset": "evening", "error": "…" } ],
  "overrides":  { /* the [overrides] sections of local.toml */ }
}
```

A preset that does not resolve is listed in `broken` rather than aborting the build: one unusable preset must not cost the others. The catalogue is derived data, so every apply rebuilds it when anything it derives from (`presets/`, `schemes/`, `assets/wallpapers.json`, `local.toml`, `~/.config/othala/presets/`, `~/.config/othala/schemes/`, or the installed wallpapers) is newer, and `othala theme index` rebuilds it by hand.

Wallpaper images are not analysed: othala downloads them, checks they start like a PNG, JPEG, GIF or WebP, and gives them to KDE. `othala wallpaper list orange` matches the id and the tags. Catalogues written before this may still carry `colors` and `color_names`; the next rebuild drops them, and until then `list` still matches on `color_names`.

### Thumbnails

The Rust CLI writes `~/.cache/othala/thumbs/<wallpaper id>.png`, a 480×270 centre crop, using the `image` crate without ImageMagick. It uses the thumbnail to work out the colours without processing the original each time, and rebuilds it only when the source is newer. A thumbnail that cannot be made is not an error.

Choose wallpapers in KDE System Settings. The Python CLI therefore does not generate thumbnails or write `thumb` fields in `themes.json`. Nor does it extract colours from the image, so `themes.json` has no `colors` or `color_names` on a wallpaper. The catalogue still records the original image `path`. Older catalogues may contain `thumb` fields; the next Python rebuild omits them and leaves existing thumbnail cache files alone.

## Assets

| Command | Contract |
|---|---|
| `othala assets fetch [id…]` | Install what is missing as a wallpaper package, verify every checksum, report the fonts. A file from the old `~/.local/share/othala/wallpapers/` whose checksum matches is moved into its package instead of downloaded again, and the old directory goes once it is empty. Defaults to the whole manifest. Re-runnable; called by `othala setup`. |
| `othala assets verify [id…]` | Change nothing. Report what is missing, corrupt or unrenderable. Non-zero exit on problems. |
| `othala assets prune [--yes]` | Delete files left in the old wallpaper directory that no manifest entry describes, and thumbnails whose wallpaper is gone. Packages are never listed: their directory is System Settings' too. |
| `othala wallpaper add <url> [--id <id>]` | Download an image, check it decodes, record it in the manifest with its checksum and install it as a package, then rebuild the catalogue. A wallhaven page (`wallhaven.cc/w/<id>`, `whvn.cc/<id>`) or full-size link resolves through wallhaven's API, which also gives the id and the tags; any other https link must end in `.png`, `.jpg` or `.webp` and is named after its file. Refuses an id already recorded. |
| `othala wallpaper rm <id>…` | Remove from the manifest, the machine (its package) and the thumbnail cache, then rebuild the catalogue. Refuses a wallpaper a theme names, or the one on screen. |
| `othala wallpaper tag [id…]` | Fetch wallhaven's tags into the manifest. Defaults to every wallhaven entry. |
| `othala wallpaper list [word…] [--json]` | The wallpapers on this machine with their tags, only those matching every word: a word matches the start of one of the id's or the tags' words. |

Each wallpaper is a KDE wallpaper package in `~/.local/share/wallpapers/`, the directory System Settings lists, so it shows in Plasma's wallpaper page:

```text
~/.local/share/wallpapers/<id>/
├── metadata.json            # KPlugin Id, Name, Authors [{Name: attribution}]
└── contents/images/<W>x<H>.<ext>
```

`Name` is the manifest entry's optional `name`, else its first two tags title-cased and joined with `, `, else the id. The size in the file name is read from the PNG, JPEG, GIF or WebP header, without decoding; an image whose size cannot be read is refused. The theme's wallpaper path is the image inside the package; the `plasma-wallpaper` reload hook takes no argument and runs `plasma-apply-wallpaperimage` on the package directory of the theme's wallpaper (the image itself when it is a file of the user's own, nothing when there is none).

The manifest format and the fonts file are specified in the config repository's SPECS.md section 5. `add`, `rm` and `tag` change `assets/wallpapers.json` in the config checkout, which is tracked: commit it, or the next `othala repo pull` brings back the old one.

A download lands in `contents/images/download.<ext>` and is named and kept only once its checksum matches, so an interrupted fetch leaves nothing that looks installed. A local file that is present but does not match is never silently replaced: `fetch` stops and says so. `prune` deletes data that may exist nowhere else, so it lists every file first and asks; with no terminal to ask it refuses rather than assuming, and `--yes` is how a script means it.

`assets fetch`, `wallpaper add` and `wallpaper tag` are the only commands allowed to reach the network, apart from the self update, the checkouts and package installs. Resolving a theme and applying one work offline, by construction.

## Snapshots

`othala snapshot <command…>` brackets a command with a snapper `pre`/`post` pair, both created with `--cleanup-algorithm number` so `snapper-cleanup.timer` can expire them under `NUMBER_LIMIT`. It is an adaptation of the widely circulated `snp` script, and exists as an othala command so that it inherits the logging, `--dry-run`, the usage text and doctor.

- **The command's exit status is the command's.** A failed command still gets its post snapshot, because that pair is exactly the diff worth reading, and then `othala snapshot` exits with the status the command produced.
- **The command is run, not evaluated.** `"$@"` directly, never `eval "$*"`, so quoting and arguments containing spaces survive.
- **Everything after `snapshot` belongs to the command.** `othala snapshot make -n` passes `-n` to make, so othala's own options come first: `othala --dry-run snapshot make install`. This is the one place where "options may trail" does not hold.

`EMPTY_PRE_POST_CLEANUP="yes"` in the tracked snapper config means a command that changed nothing leaves no pair behind, which is what makes the `snp` alias cheap enough to use reflexively. `pacman` is the one thing not worth wrapping: snap-pac already snapshots every pacman transaction, the AUR helpers included, so wrapping `-Syu` would only create a redundant second pair. That is also why `othala update` has no snapshot around it.

## The maintenance loop

`othala update` is the maintenance loop of the config repository's `docs/90-maintenance.md` as one command, and is composition only: every step is a command that exists on its own. The order matters in six places:

- Python updates the CLI, config and agents together in one pull. The running process uses its current code; re-run `othala update` from the new checkout if the new config schema requires it. Rust updates the binary first, then hands off to it before pulling the separate config checkout;
- the `[modules]` migration (see Modules) follows the checkout compatibility check, so later steps act on the enabled modules;
- the upgrade (`-Syu` through the AUR helper or pacman on Arch, `dnf upgrade` on Fedora) comes before `sync pkg`, so a newly declared package installs against current databases rather than a stale `-Sy`, and `hardware` comes after it for the same reason;
- recipe updates come after `sync pkg`: `sync` reinstalls a `release` at the publisher's latest version, which prunes the old one, but leaves an installed `npm` or `git` recipe alone, so this step runs `npm update` and `git pull --ff-only` for the enabled modules' recipes that apply here;
- `link` comes before the theme, because fragments are only read through configs that are already linked;
- `doctor` is last and its status is the command's: an update that leaves the machine in a state doctor calls a problem has not succeeded.

## Bootstrap, installer and releases

The one-line install, and what the user sees, is in the config repository's SPECS.md section 10 and `docs/01-bootstrap.md`. The mechanics:

The repository-root [`install.sh`](../install.sh) is kept small enough to read before piping it to `sh`; it is the one piece of othala that runs unverified. It installs the Python CLI in a managed checkout and cuts a Rust install over to it, in the steps and with the guarantees described in [`cutover.md`](cutover.md). `OTHALA_SOURCE` and `OTHALA_REF` select the Git source and an explicit ref; the published default is one marked block in the script. Then run `othala bootstrap` on Arch, and `othala setup` on Arch or Fedora.

[`install-source.sh`](../install-source.sh) is the staging step on its own: it clones, builds the locked runtime venv, and self-tests a candidate without touching the launcher or the legacy clones.

### Bootstrap

`othala bootstrap` takes an Arch machine to one ready for `setup`: the system layer, which needs no module. It refuses other distributions (`othala bootstrap provisions Arch (this is fedora)`) and a machine without sudo. It runs five steps, each a command that exists on its own, and on a terminal lists them and asks `run these steps?` first (`--yes` skips the question):

| Step | Does |
|---|---|
| `base` | `pacman -S --needed base-devel git`. |
| `helper` | Builds `paru` from source with `makepkg -si`, unless an AUR helper is installed and runs. A helper that is installed and will not run (a libalpm soname bump under it) counts as absent, which makes this step the rebuild as well. |
| `checkout` | Clone or fast-forward the managed checkout in Python, or the config checkout in Rust, then check compatibility. |
| `hardware` | `othala hardware`. |
| `system` | `othala system`. |

It ends with `next: othala setup`. Progress is kept in `~/.local/state/othala/bootstrap.json`, so running bootstrap again resumes at the first step that has not finished; `--from <step>` and `--only <step>` override that. The file records the version that wrote it, and another version discards it, since its steps are not these steps. Installing Arch itself, from the ISO to the first boot, stays manual (the config repository's `docs/00-arch-install.md`).

### Setup

`othala setup` runs on Arch and Fedora. It takes a bootstrapped machine (or, on Fedora, a bare one) to the desktop its modules make. It runs ten steps in this order, each a command that exists on its own:

| Step | Runs only while enabled | Does |
|---|---|---|
| `checkout` | always | As bootstrap's. The modules are listed in the checkout, so it comes first. |
| `modules` | always | The picker, then `module add` for the choice. |
| `assets` | `theme` | `assets fetch`. The wallpaper is part of the look the theme applies, so it comes before the theme. |
| `index` | `theme` | `theme index`. |
| `layout` | `plasma` | Copies the plasma module's `look-and-feel/dev.othala.desktop` into `~/.local/share/plasma/look-and-feel/` with `kpackagetool6 -t Plasma/LookAndFeel` (`-i`, or `-u` once installed), then runs `plasma-apply-lookandfeel -a dev.othala.desktop --resetLayout`. The package is copied, not linked, because Plasma refuses package files that resolve outside the package. Applying replaces the panels, so the step runs once: only a success is recorded. It needs a running Plasma session (`plasmashell`); from a TTY, without `kpackagetool6` or `plasma-apply-lookandfeel`, or when either command fails, it warns, `run othala setup again from a Plasma session`, and the step stays unfinished so the next plain `othala setup` retries it. Before `theme`, because the look-and-feel's defaults override colours. `othala setup --only layout` installs and applies it again. |
| `theme` | `theme` | Applies a preset, keeping the overrides a re-run should keep (not `preset use`, which clears them). |
| `plugins` | `nvim` | `sync plugins`. |
| `services` | `plasma` | Enables the user units the desktop needs (`foot-server.socket`, `pipewire.socket`, `pipewire-pulse.socket`, `wireplumber.service`, `gpg-agent.socket`) that this machine has. Enabled, not started. |
| `defaults` | `plasma` | Default applications for pictures and video in `mimeapps.list`: `org.kde.gwenview.desktop` for pictures, `mpv.desktop` for video. |
| `login-shell` | `zsh` | `chsh` to zsh, last, so a failure never leaves an account with an unusable shell. |

A step whose module is not enabled is skipped and counts as done. `--only <step>` runs the step whatever is enabled.

`--modules a,b` sets the desired modules and includes their prerequisites. Without it, the terminal picker lists modules that run on this machine with all their prerequisites and ticks the enabled ones. Without a terminal setup keeps the enabled list. Setup keeps prerequisites of checked modules enabled and reports those implied choices. The preview shows what each new module does before asking `go ahead?` (default yes).

```text
theme  install   pkg (dnf): google-noto-sans-cjk-fonts …
nvim   install   pkg (dnf): clang clang-tools-extra golang gopls … uv
       link      12 files
       requires  theme
```

`install` rows match the ones in `module show`. `requires` lists prerequisites to enable. Setup disables modules outside the desired set and its prerequisites. Their packages stay installed. On a machine with no `[modules]` table, setup writes an empty list first so it installs and links every selected module.

`--preset` (`OTHALA_PRESET`) names the preset for the `theme` step; without it the preset in `local.toml`, else a choice on a terminal, else `nocturne` with a warning.

Progress is kept in `~/.local/state/othala/setup.json`, the same shape as `bootstrap.json` and handled the same way: a re-run resumes at the first unfinished step, `--from` and `--only` override, and a file another version wrote is discarded. It ends with `setup complete; othala doctor checks the result`.

**Self update.** The Python CLI fetches the managed checkout's upstream and checks the target's compatibility. `--to X.Y.Z` selects a release tag. Python refuses the Rust journal operation `self_replace`; use the Rust CLI to roll back a standalone binary replacement. The Rust CLI checks the release checksum and runs a self-test before replacing its binary. A binary pacman owns is never replaced. In the managed checkout the venv moves with the commit: when `cli/uv.lock` or `cli/pyproject.toml` changes, `uv sync --locked --no-dev` builds the target's venv at `cli/.venv.new`, which must run the new code before the link transaction runs, and is renamed over `cli/.venv` only after it. A failure at any step leaves the old commit and its venv; after the swap the command re-executes the new venv's Python, which prints the new version.

**Migrating from the bash CLI.** A machine set up before the Rust CLI has `~/.local/bin/othala` as a link into the checkout's old `bin/`, which no longer exists. Running `install.sh` once replaces the link with the binary; `othala doctor` reports a leftover link.

## Using the binary from the data repositories

The config repository's checks drive the binary rather than copying its rules: `.ci/check-themes.sh` runs `othala theme check`, and `.ci/render-themes.sh` runs `othala preset use` for every shipped preset in a throwaway `HOME`. Both take the binary from `OTHALA_BIN`, else `PATH`; neither builds one. The `othala` on `PATH` must be a version the checkout's `othala.toml` accepts.

## Conventions

Python 3.13, checked by `ruff check`, `ruff format --check` and `ty check`; run them with the tests from `cli/` (see the README). Everything that touches the OS goes through a transaction op.

Naming: kebab-case files, `OTHALA_*` environment prefix. Commits: conventional-commit prefixes.
