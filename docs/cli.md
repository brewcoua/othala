# The othala CLI

How the `othala` binary behaves: its commands, output and exit codes, transactions, modules, the linker, the maintenance loop, the installer and self update, and how it decides a checkout is compatible. For the interface between the binary and the shell, see [contract.md](contract.md); this page does not repeat it.

The data the binary applies lives in the [config repository](https://gitlab.com/futharkd/othala/config) ([SPECS.md](https://gitlab.com/futharkd/othala/config/-/blob/master/SPECS.md): layout, presets, emitters, assets, packages, system files). The Quickshell desktop lives in the [shell repository](https://gitlab.com/futharkd/othala/shell) ([docs/astral.md](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md)).

One statically linked Rust binary, installed at `~/.local/bin/othala` with `oth` as a link to it. It never lives in a checkout and reads two of them.

## Checkouts and environment

| Checkout | Variable | Default | Clone URL (override) |
|---|---|---|---|
| config | `OTHALA_ROOT` | `~/.local/share/othala/config` | `https://gitlab.com/futharkd/othala/config.git` (`OTHALA_REPO`) |
| shell | `OTHALA_SHELL_ROOT` | `~/.local/share/othala/shell` | `https://gitlab.com/futharkd/othala/shell.git` (`OTHALA_SHELL_REPO`) |

Releases come from `https://gitlab.com/futharkd/othala/cli` (`OTHALA_RELEASES`). The other paths, and the variables exported to emitters and hooks, are in [contract.md](contract.md) section 1. `othala root` prints the config checkout's path, and `othala cd` is a zsh function in the config repository's `40-alias.zsh` that changes into it, since a program cannot change its parent shell's directory.

`othala bootstrap` clones both checkouts over https, so no key is needed, and prints the `git remote set-url` line that switches each to ssh for pushing. `othala repo pull` fetches and fast-forwards both and never merges; a dirty tree or diverged history stops it. `othala repo status` reports HEAD, upstream, uncommitted changes and compatibility for each.

### Migrating from `~/.local/share/othala/repo`

Before the split, one checkout at `~/.local/share/othala/repo` held everything. The first `othala update` after upgrading moves a machine off it, in the `repo` step and one transaction:

1. clone the config and shell checkouts, if they are not there;
2. check both against the binary (see below);
3. unlink every package linked from the old checkout, then link the same packages from the new ones, and rewrite `generated/hypr-shell.lua` for the active backend.

It runs while `repo` exists, so an update that stopped halfway is finished by the next one. It does not delete `repo`: that checkout may hold commits that were never pushed, and removing a git checkout is not something a transaction can undo. It ends with `info: the old checkout is still at ~/.local/share/othala/repo; delete it once othala doctor passes`. A machine with `OTHALA_ROOT` or `OTHALA_SHELL_ROOT` pointing at `repo` is left alone.

### Compatibility

The binary and the checkouts update separately, the binary from releases and the checkouts from git, so either can be ahead. Each checkout has an `othala.toml` at its root:

```toml
cli = ">=0.11.0"  # a semver requirement on the binary
schema = 5        # the layout of this checkout's data
```

The binary knows one schema per kind of checkout (`CONFIG_SCHEMA = 5`, `SHELL_SCHEMA = 2` in `src/compat.rs`), and every command checks both checkouts first. A binary that does not meet `cli`, or reads an older schema than the checkout has, says `run othala self update`. A checkout whose schema is older than the binary reads says `run othala repo pull`. A checkout without an `othala.toml` is accepted. Raise `cli` in a data repository when it starts relying on something a release added, and `schema` (with the constant) when a data format changes in a way an older binary would misread.

`schema` here is the layout of a data repository. Config schema 5 is the module layout (see Modules): `modules/<layer>/<name>/` replaces `stow/`, `emit/` and `packages/`, and `local.toml` may carry `[modules]`. A binary that reads 4 or older cannot find the dotfiles, emitters or package lists in a schema 5 checkout. The separate `schema` field inside `theme.json` and `themes.json` (both `2`) versions the state files; see [contract.md](contract.md) section 4.

## Commands

| Command | Contract |
|---|---|
| `othala bootstrap [--preset P] [--shell B] [--from S\|--only S]` | From an installed binary to a working desktop. Composition only; see Bootstrap below. |
| `othala module [list [--json]]` | Every module by layer; `*` marks the enabled ones, and a layer that does not run on this machine is labelled. Alias `mod`. See Modules. |
| `othala module show <name>` | A module's description, status, requirements, service, emitters, packages and the files it would link. |
| `othala module add <name>…` | Enable modules and what they require, one transaction per module: write `[modules] enabled`, install the packages, link `home/`, render the emitters. Refuses a module whose layer does not run here. |
| `othala module rm <name>…` | Disable modules and unlink their `home/`. Packages stay installed. Refuses a module an enabled module still requires. |
| `othala module start\|stop\|status\|enable\|disable <name>` | `systemctl --user` on the module's `service` unit. An error for a module with none. |
| `othala link [module…]` | Link modules' `home/` into `$HOME`, backing up whatever is in the way. Defaults to the enabled modules. See The linker. |
| `othala unlink <module…>\|--all` | Remove the modules' links; `--all` is every enabled module. Leaves generated files and state alone. |
| `othala diff [--json]` | What `link` and `theme reapply` would change: links and generated files. Changes nothing. |
| `othala theme show [--json]` | Print the resolved state: the current look. |
| `othala theme wallpaper <path> [--screen <monitor>]` | Set the wallpaper without changing preset; re-derives colours when the preset matches them to its wallpaper. Survives `reapply`. `--screen` sets one monitor under `split`. |
| `othala theme wallpaper --own` | Drop the wallpaper set by hand for the base preset's own; the overrides stay. |
| `othala theme reapply` | Re-run the enabled modules' emitters against the current state. Use after editing a scheme. |
| `othala theme set <key> <value>…` | Write `[overrides…]` into `local.toml`, then apply. Keys are dotted: `scheme`, `match_wallpaper`, `wallpaper_mode`, `stretch.fit`, `shape.radius`, `colors.primary`. `layout.*` is refused: the layout belongs to the shell. A value is read as JSON where it parses and as a string otherwise. Takes any number of pairs. |
| `othala theme unset <key>…\|--all` | Drop overrides, then apply. |
| `othala theme index` | Rebuild the catalogue (see The catalogue). |
| `othala theme check` | Shipped presets, schemes and the wallpaper manifest agree. |
| `othala preset list [--json]` | Every preset: the shipped ones (`presets/` in the config repository, read-only) and the user's (`~/.config/othala/presets/`). `*` marks the base preset in force and a user preset whose look is the current one. |
| `othala preset save <name>` | Save the base preset, the `[overrides]` and the wallpapers as they are now as a user preset, replacing one of that name. Refuses the name of a shipped preset. |
| `othala preset use <name>` | Apply a preset in one transaction. A shipped one sets `preset = "<name>"` in `local.toml`, clears `[overrides]` and takes its own wallpaper. A user one sets its base and brings back its overrides and wallpapers; a picture no longer on this machine is dropped with a warning, and the base's own wallpaper stands in. This is what the Settings app's Appearance page calls. |
| `othala preset rm <name>` | Delete a user preset. Refuses the name of a shipped preset. |
| `othala scheme list [--json]` | Every scheme: the shipped ones (`schemes/` in the config repository, read-only) and the user's (`~/.config/othala/schemes/<name>.json`, the same shape). `*` marks the one in use; `--json` is an array of `{scheme, name, variant, description, active, user}`. A user file is read before a shipped one of the same name. |
| `othala scheme copy <src> <new>` | Copy a shipped or user scheme to a user scheme, with `name` set to `<new>`. Refuses a name that is already a scheme, shipped or the user's. |
| `othala scheme set <name> <role> <value>…` | Edit a user scheme: `<role>` is one of the 34 roles, `<value>` a `#rrggbb` or a key of the scheme's own palette. Nothing is written unless every pair is good. Reapplies the look when it is the scheme in use. Refuses a shipped scheme. |
| `othala scheme rm <name>` | Delete a user scheme. Refuses a shipped scheme, the one in use, and one a saved preset uses. |
| `othala desktop show [--json]` | The `[input]` and `[idle]` settings that are set in `local.toml`; `--json` is `{"input": {…}, "idle": {…}}` with touchpad's keys under `input.touchpad`. |
| `othala desktop set <key> <value>…` | Write `[input]`/`[idle]` keys into `local.toml`, then regenerate `generated/hypr-input.lua` and `generated/hypridle.conf`. See Desktop settings. |
| `othala desktop unset <key>…` | Drop keys from `local.toml`, back to Hyprland's default or, for a timeout, to never; regenerate the same two files. |
| `othala emit <app> [--stdout [--stdin]]` | Render one emitter, found in any module whether or not it is enabled, against the current look, or with `--stdin` against a state read from stdin, which is how the shell previews Hyprland. |
| `othala assets fetch\|verify\|prune` | Install, check and tidy the wallpaper collection; report the presets' fonts. See Assets. |
| `othala wallpaper add <url>\|rm <id>…\|tag\|list [word…]` | Grow, shrink and search the wallpaper collection. See Assets. |
| `othala shell list\|use <name>\|show\|restart\|stop` | Shell backends, read from the shell checkout. `use` unlinks the old backend, links the new one (and its `lib`), installs its inline packages, regenerates `generated/hypr-shell.lua`, `hypr-input.lua` and `hypridle.conf` (the idle config locks with the backend's `lock` program), reloads Hyprland and runs `start`. Profile format: [contract.md](contract.md) section 3. |
| `othala system` | Copy the config checkout's `system/` into `/` with sudo, backing up anything that differs, and enable the system units. The files and units are specified in the config repository's SPECS.md section 2.4. |
| `othala hardware` | Detect the CPU and GPU, install the matching groups of `modules/system/hardware/hardware.json`, install the two generated `/etc` drop-ins and regenerate what reads them, and write `generated/hypr-hardware.lua`. |
| `othala display save [--icc <output>=<path>]… [--unbind <ws>]\|reset` | Write the monitor layout Hyprland is running now (`hyprctl monitors all -j`) to `generated/hypr-monitors.lua`, or remove it. `--icc` records an ICC profile for one output, `--unbind` leaves a workspace's monitor binding out. `save` reapplies the theme under a `split` or `stretch` wallpaper. |
| `othala display primary <output>` | Record the primary monitor in `display.json`. |
| `othala sync [pkg\|plugins\|all] [module…]` | Reconcile declared against installed. `pkg` installs the Arch `pkg` packages of the named modules and what they require, plus `[packages] extra`; with no names, of every enabled module, plus the active backend's inline packages. It never removes. |
| `othala snapshot <command…>` | Take a snapper `pre` snapshot, run the command, take the `post` snapshot, exit with the command's status. Aliased to `snp`. See Snapshots. |
| `othala update` | `self update` → `repo` (pull, and the migration above) → the `[modules]` migration (see Modules) → system upgrade → `sync pkg` → `hardware` → `link` → `theme reapply` → `system` → `doctor`. See The maintenance loop. |
| `othala doctor [--json]` | Verify the binary, both checkouts, links, dependencies, services, fragments and unfinished transactions. Non-zero exit on problems; warnings do not count. |
| `othala self version` | Print `othala <version>`. |
| `othala self update [--check] [--to X.Y.Z]` | Install the latest release over this binary. `--check` only asks. |
| `othala repo pull\|status` | See Checkouts and environment. |
| `othala txn list\|show <id>\|rollback <id>` | What othala changed, and undoing it. `othala history` is `txn list`. |
| `othala heal` | Rolls back every unfinished transaction without asking, for a machine where nothing can prompt. |
| `othala root` | Print the config checkout's path. |
| `othala cd` | A zsh function; see Checkouts and environment. |
| `othala completions <shell>` | Print shell completions. |

Global options: `-n`/`--dry-run` (every mutating command: print the plan, change nothing), `-v`/`-q`, `--color auto|always|never`, `-y`/`--yes` (answer confirmations) and `--no-input` (never prompt). They may trail the command, except after `snapshot`.

`local.toml` names the base look with `preset = "<name>"`, above the `[overrides]` sections. Themes are no longer a concept: the old looks are shipped, read-only presets. A file from before reads the same without a migration step: `theme = "<name>"` is accepted as `preset` (in user presets too) and is rewritten as `preset` by the next command that writes the file, and `[overrides.layout]` is dropped with one warning (`othala theme unset layout` removes it), because the bar and its layout are the shell's own settings now.

## Output, prompts and exit codes

Results go to stdout; everything else goes to stderr. Stderr is coloured and carries glyphs when it is a terminal, `NO_COLOR` is unset and `TERM` is not `dumb`; `OTHALA_COLOR=always|never` (or `--color`) overrides that, as do `CLICOLOR_FORCE` and `FORCE_COLOR`. Everywhere else it is one `info:`, `warn:` or `error:` line per message. The shell shows the last `error: ` line of a failed command, so an error's first line is always the human reason; a `hint: run othala …` line may follow it. The scripts under `.ci/` in the config repository print the same prefixes. `bootstrap` and `update` also keep a plain log of each run under `~/.local/state/othala/logs/`, the last ten of each, and name it when they fail.

Exit codes: 0 success, 1 failure, 2 a usage error. `snapshot` exits with its command's status.

The CLI prompts only when stdin and stderr are both terminals and neither `--no-input` nor `CI` is set. Otherwise a question with a default takes it, and a confirmation that guards something destructive fails and asks for `--yes`.

Every command except `root` and `self version` refuses to run as root. Privilege is `sudo --` with an argv, for pacman, `othala system` and snapper, and nothing else. No command runs through a shell, and every name from the command line or a data file is validated before it reaches a path.

The commands the shell calls, and the `error: ` line format it relies on, are frozen in [contract.md](contract.md) section 5.

## Transactions

Every change othala makes is planned before anything changes, then applied in a transaction: each change is recorded in a journal under `~/.local/state/othala/txn/<id>/` before it is made, checked after, and undone in reverse order when a later one fails. A file that is replaced or removed is kept until the transaction commits, so an undo restores the bytes that were there. Each command is one transaction, and `bootstrap` and `update` one per step, since undoing a whole bootstrap is neither possible nor wanted.

Some changes cannot be undone and are ordered last within their step: a package transaction, which snap-pac brackets with a snapshot pair instead, and reload hooks, which only ever warn. A transaction left unfinished by a crash or a kill is found by the next command, which offers to roll it back on a terminal and otherwise refuses to change anything until `othala txn rollback <id>` has run. `doctor` reports one too. The newest 20 transactions are kept for `othala txn list`.

Mutating commands take an exclusive lock on `~/.local/state/othala/othala.lock`, so a click in the Settings app and a command in a terminal run one after the other.

## Modules

A module is the unit `othala` links, installs and themes. The config repository holds one directory per module, grouped by layer:

```text
modules/<layer>/<name>/
├── module.json   # the manifest, required
├── home/         # linked into $HOME
└── emit/<app>/   # emitters, each an emit.toml and its templates
```

A directory under a layer without a `module.json` is not a module. A module may hold other data beside these: `modules/system/hardware/` also holds `hardware.json`, which `othala hardware` reads.

**Layers.** The layer is the directory, not a manifest field. `system`, `desktop` and `tools` are the only layers; another name is an error. A layer decides where its modules run. Arch is the only supported distribution, so all three layers run on Arch and none elsewhere (`Layer::runs_here`). The module's name is its id across layers (`othala module add nvim`), and the same name in two layers is an error.

**Manifest.** `module.json`, with unknown fields refused:

| Field | Type | Meaning |
|---|---|---|
| `label` | string | Required. A few words, shown by `module list`. |
| `description` | string | Required. Shown by `module show`. |
| `requires` | [module name] | Enabling a module enables what it requires, and `module rm` refuses to remove one that an enabled module requires. A cycle or an unknown name is an error. |
| `install` | [recipe] | Today one kind: `{"kind": "pkg", "arch": [...]}`. An entry is a package name, or `{"name": "...", "aur": true}`. The first `pkg` recipe that lists any packages is the module's list. |
| `emit` | [emitter name] | The emitters in the module's `emit/`. The list must match the directories there that hold an `emit.toml`, or loading fails. An emitter name in two modules is an error. |
| `service` | string or null | A user unit, which the `start`, `stop`, `status`, `enable` and `disable` verbs pass to `systemctl --user`. `module add` never starts or enables it. |

**Enabled modules.** `local.toml` holds the choice:

```toml
[modules]
enabled = ["zsh", "nvim"]
```

Every command that acts on modules uses the enabled list plus what it requires, transitively, each module after the ones it requires. With no `[modules]` table, the enabled list is every module whose layer runs on this machine, so a machine that never chose gets everything on Arch and nothing elsewhere. An `enabled = []` is an explicit empty list. `module add` and `module rm` rewrite the list in place, leaving the rest of the file and its comments alone; the first `rm` on a machine with no table writes the default list less the module. The commands that read the list are `link`, `unlink`, `sync pkg`, `theme reapply` (through the emitters), `doctor`, `diff` and `update`.

**Migration.** The first `othala update` after the pull that brings schema 5 runs once, right after the checkout compatibility check. A machine with no `[modules]` table gets `enabled` set to the modules it has links for, the modules with no `home/` that run here (they leave no link to find, and their packages and emitters were in use), and what they all require, so nothing it uses is dropped. A module counts as linked when a link at one of its `home/` paths points into that `home/` or, for a pull that has just deleted `stow/<package>/`, into the old stow package of that name (`hyprland` was `hypr`). The same transaction relinks those modules from `home/`, and removes links into the old `stow/` whose target no longer exists and which no module replaces. A machine with no such links keeps the default and no table is written. Writing the table is what makes the next run a no-op; a machine that already has one is left alone.

## The linker

`othala link` is a native linker with the semantics of `stow --target "$HOME" --no-folding --restow`, so a tree stow linked is already in the state it plans. A package is a directory whose contents mirror `$HOME`. In the config checkout a module's `home/` is its package, named after the module, and a module without a `home/` has nothing to link; there is no `stow/` directory. A backend of the shell checkout is still a stow directory, `<shell_root>/shells/<name>/stow`, each directory in it a package, and the backend's `lib` is linked per file the same way. No package is named in the code. `link` and `unlink` with no module name act on the enabled modules; a name that is not a module is an error. Four constraints apply, each because the alternative causes a specific failure.

**Never fold.** Stow's default "tree folding" replaces a missing target directory with a single symlink, so `~/.config/hypr` becomes a link into the checkout. Anything written into that directory afterwards, including a generated fragment, lands inside the working tree and shows up as an untracked file. The linker creates real directories and links individual files, with a relative link computed from the link's own directory, exactly as stow wrote them. Stow's default ignore list is honoured and nothing else: version-control names and editor backups anywhere, `README*`, `LICENSE*` and `COPYING` at a package's top level.

**Never adopt.** Stow's `--adopt` resolves a conflict by moving the user's existing file into the checkout, silently overwriting tracked content with whatever was on the machine. The linker has no such mode; a conflict is backed up instead.

**Re-linking is a no-op; `unlink` removes.** A link already in place is skipped, which is what makes `othala link` idempotent. `othala unlink <package>` removes exactly the links that point into that package, which is what makes a shell backend swap clean. A link counts as ours only when it resolves into a checkout, and a symlinked parent directory is never followed out of `$HOME`.

**Never link a generated file.** Hybrid configs include generated fragments by absolute path under `~/.local/state/othala/generated/`, never a path beside the config. Even if `--no-folding` were dropped, a generated file could not land in a checkout.

### Conflicts and backups

`othala link` plans every package before it changes anything. Any target path that already exists and is not a symlink into a checkout is moved to `~/.local/state/othala/backup/<timestamp>/`, preserving its relative path, with a rename rather than a copy. Each link is written under a temporary name and renamed into place, so a path is never missing in between. The whole run is one transaction: if a step fails, the links already made are removed and the backups moved back.

The backup directory is never pruned automatically. To restore a file, copy it back and run `othala link` again, which backs it up again.

## Desktop settings

`desktop set` keeps keyboard, pointer, touchpad and idle settings in `local.toml`, under `[input]`, `[input.touchpad]` and `[idle]`, edited in place with the rest of the file and its comments left alone. Keys are dotted on the command line (`desktop set input.kb_layout fr idle.lock 5`) and nothing outside this list is accepted:

| Key | Value |
|---|---|
| `input.kb_layout`, `input.kb_variant`, `input.kb_options` | text |
| `input.repeat_rate`, `input.repeat_delay` | whole number, 0 or more |
| `input.sensitivity` | number, -1 to 1 |
| `input.accel_profile` | `flat` or `adaptive` |
| `input.natural_scroll` | `true` or `false` |
| `input.touchpad.natural_scroll`, `.tap_to_click`, `.disable_while_typing` | `true` or `false` |
| `input.touchpad.scroll_factor` | number above 0 |
| `idle.lock`, `idle.screen_off`, `idle.suspend` | minutes, whole number; 0 is never |

Two files are rendered from them in the same transaction as `local.toml`:

- `generated/hypr-input.lua`, an `hl.config({ input = … })` of only the keys that are set, required after `conf.d/30-input.lua` and before `local.lua`. It is written even when empty, so the require never fails. `hyprctl reload` runs when it changed.
- `generated/hypridle.conf`, always written: `general` with `lock_cmd` set to the active backend's `lock` program (`hyprlock` when there is none), `before_sleep_cmd = loginctl lock-session` and `after_sleep_cmd = hyprctl dispatch dpms on`, then one `listener` per non-zero timeout: `lock` runs `loginctl lock-session`, `screen_off` turns the screens off and back on, `suspend` runs `systemctl suspend`. When it changed, hypridle is restarted (`pkill -x hypridle; setsid -f hypridle -c <path>`).

Both reloads are skipped outside a Hyprland session. `shell use` writes the two files too, because `lock_cmd` follows the backend, and restarts hypridle if its config changed.

## The catalogue

The shell must not resolve a preset, yet it shows what every preset would look like before any is applied. The reconciliation is a file. `othala theme index` resolves every preset, shipped and the user's, and writes `~/.local/state/othala/themes.json`, which the shell watches the way it watches `theme.json`, so a hover preview is a binding rather than a subprocess. The file's top-level shape is in [contract.md](contract.md) section 4; the entries are these:

```jsonc
{
  "schema": 2,
  "generated_at": "2026-09-23T11:04:12Z",
  "schemes":    [ { "scheme": "nocturne-dark", "variant": "dark", "user": false,
                    "palette": { "night": "#0e1119" },     // key -> #rrggbb, for a role editor
                    "colors": { } } ],                       // role -> #rrggbb, resolved
  "wallpapers": [ { "id": "wallhaven-ml9g38", "path": "…", "thumb": "…",
                    "themes": ["nocturne"], "attribution": "…",
                    "tags": ["clouds", "scenery"],          // the manifest's, from wallhaven
                    "colors": ["#2a4f8c", "#e9eef5"],       // the main colours of the thumbnail
                    "color_names": ["blue", "white", "light"] } ],
  "presets":    [ /* each preset exactly as theme.json would hold it, minus applied_at and schema and
                     plus wallpaper.thumb, so an entry can be previewed unchanged. "preset" is the
                     entry's own name (a user preset's, not its base) and "shipped" says which kind */ ],
  "broken":     [ { "preset": "aurora", "error": "…is not on this machine" },
                  { "preset": "evening", "error": "…" } ],
  "overrides":  { /* the [overrides] sections of local.toml, for the Appearance page's tweaks */ }
}
```

A preset that does not resolve is listed in `broken` rather than aborting the build: one unusable preset must not cost the Appearance page the others. The catalogue is derived data, so every apply rebuilds it when anything it derives from (`presets/`, `schemes/`, `assets/wallpapers.json`, `local.toml`, `~/.config/othala/presets/`, `~/.config/othala/schemes/`, or the installed wallpapers) is newer, and `othala theme index` rebuilds it by hand. A shell that finds no catalogue builds one, once.

`colors` and `color_names` are worked out from the thumbnail as the catalogue is built: every pixel falls into one of twelve families (red, orange, yellow, green, teal, blue, purple, pink, brown, black, grey, white) by hue, or by lightness for a neutral one. A family covering at least 8% of the picture names it, the most first, and `dark` or `light` follows for a picture that is mostly either. The average of each of the five biggest is a swatch. That is what `othala wallpaper list orange dark` matches, along with the id and the tags.

### Thumbnails

`~/.cache/othala/thumbs/<wallpaper id>.png`, 480×270, cropped from the centre, written by the CLI itself (the `image` crate), so there is no ImageMagick dependency. The collection runs to hundreds of megabytes, so the wallpaper gallery must not decode originals at open time. Thumbnails are built as the catalogue is built, and only when the source is newer than the thumbnail. A thumbnail that cannot be made is not an error: the Appearance page falls back to the full-size image.

Resolving a theme that matches its wallpaper runs matugen, which is far too slow to repeat for every theme on every catalogue build, so matugen output is cached under `~/.cache/othala/matugen/`, keyed by the image path, its mtime and size, and the variant.

## Assets

| Command | Contract |
|---|---|
| `othala assets fetch [id…]` | Download what is missing, verify every checksum, report the fonts. Defaults to the whole manifest. Re-runnable; called by `othala bootstrap`. |
| `othala assets verify [id…]` | Change nothing. Report what is missing, corrupt or unrenderable. Non-zero exit on problems. |
| `othala assets prune [--yes]` | Delete local wallpapers no manifest entry describes, and thumbnails whose wallpaper is gone. |
| `othala wallpaper add <url> [--id <id>]` | Download an image, check it decodes, record it in the manifest with its checksum and install it, then rebuild the catalogue. A wallhaven page (`wallhaven.cc/w/<id>`, `whvn.cc/<id>`) or full-size link resolves through wallhaven's API, which also gives the id and the tags; any other https link must end in `.png`, `.jpg` or `.webp` and is named after its file. Refuses an id already recorded. |
| `othala wallpaper rm <id>…` | Remove from the manifest, the machine and the thumbnail cache, then rebuild the catalogue. Refuses a wallpaper a theme names, or the one on screen. |
| `othala wallpaper tag [id…]` | Fetch wallhaven's tags into the manifest. Defaults to every wallhaven entry. |
| `othala wallpaper list [word…] [--json]` | The wallpapers on this machine with their colour names and tags, only those matching every word: a word matches the start of one of the id's, the tags' or the colour names' words. |

The manifest format and the fonts file are specified in the config repository's SPECS.md section 5. `add`, `rm` and `tag` change `assets/wallpapers.json` in the config checkout, which is tracked: commit it, or the next `othala repo pull` brings back the old one.

A download lands in a `.part` file and is moved into place only once its checksum matches, so an interrupted fetch leaves nothing that looks installed. A local file that is present but does not match is never silently replaced: `fetch` stops and says so. `prune` deletes data that may exist nowhere else, so it lists every file first and asks; with no terminal to ask it refuses rather than assuming, and `--yes` is how a script means it.

`assets fetch`, `wallpaper add` and `wallpaper tag` are the only commands allowed to reach the network, apart from the self update, the checkouts and package installs. Resolving a theme, applying one and opening the Settings app work offline, by construction.

## Snapshots

`othala snapshot <command…>` brackets a command with a snapper `pre`/`post` pair, both created with `--cleanup-algorithm number` so `snapper-cleanup.timer` can expire them under `NUMBER_LIMIT`. It is an adaptation of the widely circulated `snp` script, and exists as an othala command so that it inherits the logging, `--dry-run`, the usage text and doctor.

- **The command's exit status is the command's.** A failed command still gets its post snapshot, because that pair is exactly the diff worth reading, and then `othala snapshot` exits with the status the command produced.
- **The command is run, not evaluated.** `"$@"` directly, never `eval "$*"`, so quoting and arguments containing spaces survive.
- **Everything after `snapshot` belongs to the command.** `othala snapshot make -n` passes `-n` to make, so othala's own options come first: `othala --dry-run snapshot make install`. This is the one place where "options may trail" does not hold.

`EMPTY_PRE_POST_CLEANUP="yes"` in the tracked snapper config means a command that changed nothing leaves no pair behind, which is what makes the `snp` alias cheap enough to use reflexively. `pacman` is the one thing not worth wrapping: snap-pac already snapshots every pacman transaction, the AUR helpers included, so wrapping `-Syu` would only create a redundant second pair. That is also why `othala update` has no snapshot around it.

## The maintenance loop

`othala update` is the maintenance loop of the config repository's `docs/90-maintenance.md` as one command, and is composition only: every step is a command that exists on its own. The order matters in five places:

- the binary updates first and then execs the new one, guarded by `OTHALA_UPDATE_RESUMED` so it cannot loop, so every later step runs the code the release shipped;
- the pull comes next, because everything after it acts on what it brought; the migration above runs here, both checkouts' `othala.toml` are checked against the binary right after, and the `[modules]` migration (see Modules) follows, so every later step acts on the enabled modules;
- the upgrade comes before `sync pkg`, so a newly declared package installs against current databases rather than a stale `-Sy`, and `hardware` comes after it for the same reason;
- `link` comes before the theme, because fragments are only read through configs that are already linked;
- `doctor` is last and its status is the command's: an update that leaves the machine in a state doctor calls a problem has not succeeded.

## Bootstrap, installer and releases

The one-line install, and what the user sees, is in the config repository's SPECS.md section 10 and `docs/01-bootstrap.md`. The mechanics:

`install.sh` installs one file and is kept small enough to read before piping it to `sh`; it is the one piece of othala that runs unverified. It:

1. refuses to run as root, on a non-Arch system, or without sudo;
2. runs `pacman -S --needed git`;
3. downloads the latest release (or `OTHALA_VERSION`): the binary and `SHA256SUMS`, over https only;
4. checks the binary against `SHA256SUMS`, and runs the downloaded binary's `self version`, which must name the same release;
5. installs it at `~/.local/bin/othala`, with `oth` a link to it, by a rename in that directory, refusing a path pacman owns;
6. offers to run `othala bootstrap` when there is a terminal to ask on, and otherwise says to.

`othala bootstrap` runs fifteen steps, each a command that exists on its own: `base`, `helper`, `checkout` (clone both checkouts, or fast-forward them), `packages`, `hardware`, `assets`, `links`, `plugins`, `index`, `theme`, `shell`, `system`, `services`, `defaults` and `login-shell`. The `links` step first writes `[modules] enabled` to `local.toml` when there is no `[modules]` table, as every module whose layer runs here plus what they require, so the choice is explicit from then on, and then runs `link`. The `packages` step, before it, installs the same default. Progress is kept in `~/.local/state/othala/bootstrap.json`, so running bootstrap again resumes at the first step that has not finished; `--from <step>` and `--only <step>` override that. The file records the version that wrote it, and another version discards it, since its steps are not these steps.

**Releases.** A `vX.Y.Z` tag builds `othala-x86_64-linux-musl` and `SHA256SUMS` in CI and publishes them as a GitLab release. `SHA256SUMS` comes from the same release as the binary, so it catches a corrupted or half-published download, not a tampered one: the binary is trusted as far as the GitLab release is.

**Self update.** `othala self update` applies the same checks as `install.sh`: the checksum, a version newer than the running one (unless `--to` names one), and a self-test of the new binary before it is renamed over the old. A binary pacman owns is never replaced.

**Migrating from the bash CLI.** A machine set up before the Rust CLI has `~/.local/bin/othala` as a link into the checkout's old `bin/`, which no longer exists. Running `install.sh` once replaces the link with the binary; `othala doctor` reports a leftover link.

## Using the binary from the data repositories

The config repository's checks drive the binary rather than copying its rules: `.ci/check-themes.sh` runs `othala theme check`, and `.ci/render-themes.sh` runs `othala preset use` for every shipped preset in a throwaway `HOME`. Both take the binary from `OTHALA_BIN`, else `PATH`; neither builds one. A released binary or `cargo install --git https://gitlab.com/futharkd/othala/cli` provides it, at a version the checkout's `othala.toml` accepts.

## Conventions

Rust: edition 2024 on the pinned toolchain, `cargo fmt`, `cargo clippy --all-targets -- -D warnings` with `pedantic`, no `unsafe`, and no `unwrap` in library code. `clippy.toml` bans `std::fs`, `std::process::Command` and their kin outside `src/sys/`, the only module that touches the OS; everything else plans changes and hands them to `txn`. `cargo deny` checks advisories, licences and sources, and `Cargo.lock` is committed. The gate is `cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked && cargo deny --locked check`.

Naming: kebab-case files, `OTHALA_*` environment prefix. Commits: conventional-commit prefixes.
