# CLI <-> shell contract

Between the `othala` binary (this repository), the config checkout (`OTHALA_ROOT`) and the shell checkout (`OTHALA_SHELL_ROOT`). Rust references are to `src/...` in this repository, by symbol, so they survive edits (`grep` the name); QML services are named, not located, because the shell repository restructures them; `modules/` and `presets/` are in the config repository.

## 1. Checkouts and env

| Thing | Value | Source |
|---|---|---|
| `OTHALA_ROOT` | config repo; default `$XDG_DATA_HOME/othala/config` | `Paths::from_env`, `src/paths.rs` |
| `OTHALA_SHELL_ROOT` | shell repo; default `$XDG_DATA_HOME/othala/shell` (`Paths.shell_root`) | `Paths::from_env` |
| data dir | `$XDG_DATA_HOME/othala` (`~/.local/share/othala`) | `Paths::from_env` |
| config dir | `$XDG_CONFIG_HOME/othala`, holds `local.toml`, `presets/` and `schemes/` | `Paths::from_env`, `Paths::local_toml` |
| state dir | `$XDG_STATE_HOME/othala` (`~/.local/state/othala`) | `Paths::from_env` |
| cache dir | `$XDG_CACHE_HOME/othala` | `Paths::from_env` |
| bin dir | `~/.local/bin` | `Paths::from_env` |
| generated | `<state>/generated`; backup `<state>/backup` | `Paths::generated`, `Paths::backup` |
| modules dir | `<OTHALA_ROOT>/modules`, holding `<layer>/<name>/{module.json,home,emit}` (cli.md, Modules) | `module::all`, `src/module.rs` |
| exported to emitters/hooks | `OTHALA_ROOT OTHALA_SHELL_ROOT OTHALA_CONFIG_DIR OTHALA_STATE_DIR OTHALA_DATA_DIR OTHALA_CACHE_DIR OTHALA_GENERATED_DIR OTHALA_BACKUP_DIR` | `Paths::exported` |
| clone URLs | config: `OTHALA_REPO` or `https://gitlab.com/futharkd/othala/config.git`; shell: `OTHALA_SHELL_REPO` or `https://gitlab.com/futharkd/othala/shell.git` | `Checkout::url`, `src/repo.rs` |

Rules
- Env is read once, in `Paths::from_env`; nothing else reads `OTHALA_*` except the clone URLs (`Checkout::url` callers) and the options of `setup` (`OTHALA_PRESET`, `OTHALA_SHELL_BACKEND`).
- A relative `OTHALA_*_ROOT` is made absolute against cwd (`absolute`, `src/paths.rs`).
- Migration (`migrate`, `src/cmd/update.rs`): while `<data>/repo` exists, `othala update` clones the missing config and shell checkouts, unlinks every package linked from `<data>/repo`, links the new ones (one transaction). The old checkout is left for the user to delete; there is no `repo` compat symlink.
- The config checkout has no stow dir: a module's `home/` is linked (`StowDir::modules`, `src/link/mod.rs`). The shell stow dir is still `<shell_root>/shells/<name>/stow` (`shell::stow_dir`).

## 2. Compat

`othala.toml` at the root of each checkout, parsed with `deny_unknown_fields` (`Manifest`, `src/compat.rs`):

| Key | Type | Meaning |
|---|---|---|
| `cli` | semver req, e.g. `">=0.6.0"` | binaries the checkout works with |
| `schema` | int | data layout the checkout has |

- The binary has one const per kind of checkout: `CONFIG_SCHEMA` (6) and `SHELL_SCHEMA` (2), in `src/compat.rs`.
- Check (`check_manifest`), per checkout: `cli` does not match, or checkout `schema` > binary's -> "run othala self update"; checkout `schema` < binary's -> "run othala repo pull".
- Config schema 6 is the manifest format of `module.json`: `fedora` package lists, the `npm`, `git`, `repo` and `release` recipe kinds, and `distros` on a recipe (cli.md, Recipes). A 0.11 binary at schema 5 refuses a schema 6 checkout ("run othala self update"), because it would misread those manifests, and a binary at 6 refuses a schema 5 one ("run othala repo pull").
- Config schema 5 was the module layout: `modules/<layer>/<name>/` with `module.json`, `home/` and `emit/`, in place of `stow/`, `emit/` and `packages/`; `packages/hardware.json` is `modules/system/hardware/hardware.json`; `[modules] enabled` in `local.toml` names the enabled modules. Schema 6 keeps that layout. Shell schema stays 2.
- A checkout without `othala.toml` is accepted, with a debug log (`compat::require`).
- `schema` here is the checkout layout. The `schema` inside `theme.json`/`themes.json` (section 4, `theme::model::SCHEMA`) is the state-file format. Different numbers.
- No migration step for `local.toml`: `theme = "<n>"` reads as `preset` (also in `~/.config/othala/presets/<n>.toml`) and any write of the file stores `preset`; `[overrides.layout]` is dropped at resolve with one warning; `theme set layout.*` is an error (the layout is the shell's). `setup` takes `--preset` (env `OTHALA_PRESET`), which was `--theme` on `bootstrap`.

## 3. Shell profile: `<shell_root>/shells/<name>/profile.json`

Parsed by `Profile` (`src/shell.rs`), `deny_unknown_fields`; `check()` validates it. The CLI names no shell: the backend is whichever `shells/<name>/` the user picks, the active one in `<state>/shell`, or the only one there is.

| Field | Type | Notes |
|---|---|---|
| `name` | string | required |
| `description` | string? | |
| `components` | [string] | informational |
| `packages` | `[Package]`: a name, or `{"name":..,"aur":true}` | installed by `othala shell use`; same shape as the `pkg` recipe in a module's `module.json` |
| `stow` | [PackageName] | empty = every dir in the backend's `stow/` (`shell::packages`) |
| `image_apps` | [string] | desktop entries of the shell's own image viewers; `setup`'s `defaults` step puts them before `swayimg.desktop` in `mimeapps.list` |
| `lib` | string? | path relative to `$HOME`; the CLI links every file under `<shell_root>/lib/` there, per file (`shell::links`), so hot reload works |
| `start` / `stop` / `reload` | [Step] | argv, no shell. `Step` = `["a","b"]` or `{"run":[...],"may_fail":bool}` (`Step`). First element must be non-empty |
| `programs` | map name -> command line | keys `[a-z_][a-z0-9_]*`; becomes `othala.<k> = "..."` in `generated/hypr-shell.lua`; the config repository uses `settings` (SUPER+o opens the Settings app) and `lock` (also hypridle's `lock_cmd`) |
| `layer_rules` | [{name, match, effects}] | effects: string/number/bool; keys lowercase+`_` |
| `replaces` | [string] | |

Placeholders
- `{bin}` (absolute path of the running `othala`) and `{shell_root}` are substituted in every `start`/`stop`/`reload` argument and in `programs` (`Vars`, `Step::expand`; `shell::hook_ops`, `shell::render`). Any other `{lowercase_name}` is an error at `check()` (`check_placeholders`). No escape syntax.
- `start` passes `OTHALA_BIN={bin}` via `env`; the shell reads `OTHALA_BIN` from its environment.

Hooks
- `othala shell use` runs, in one transaction: package install, unlink of the previous backend, link of the new one (stow packages, then `lib`), write `generated/hypr-shell.lua` and `<state>/shell`; then, after the files, the previous backend's `stop`, `hyprctl reload`, and the new backend's `start` (switching) or `reload` (already active).
- Nothing else runs. Anything a backend needs after its links are in place, such as refreshing the desktop-entry cache with `update-desktop-database`, is a step in its `start` and `reload`.

## 4. State files: CLI writes, shell reads

All under `<state>` (`~/.local/state/othala`). Shell watches them.

### theme.json (`State`, `src/theme/model.rs`)
Pretty JSON + trailing newline (`State::to_bytes`).

| Field | Type |
|---|---|
| `preset` | PresetName (id): the shipped preset the look is based on |
| `name` | string |
| `scheme` | SchemeName |
| `variant` | `"dark"` or `"light"` |
| `match_wallpaper` | bool |
| `wallpaper` | `{id: string?, path: string?, override: bool, mode: "duplicate"\|"split"\|"stretch", screens: {monitor: file}}` (`Wallpaper`) |
| `colors` | role -> `#rrggbb`, 34 roles (`ROLES`): base surface surface_alt overlay on_surface on_surface_dim primary on_primary secondary on_secondary tertiary accent success warning error on_error border border_active ansi0..ansi15 |
| `shape` | `{radius:u32, gap:u32, border:u32, blur:bool, opacity:number}` (`Shape`) |
| `fonts` | `{ui:string, mono:string, size:number}` (`Fonts`) |
| `applied_at` | string (UTC stamp); absent in catalogue entries |
| `schema` | int, top-level, currently 2 (`theme::model::SCHEMA`); separate from the checkout schemas of section 2. 0 or absent in a file written before it existed |

Read by the shell's `Theme` service.

### themes.json (`index::build`, `src/theme/index.rs`; path `theme::index_loc`)
Top level: `schema` (same const as theme.json), `generated_at`, `presets[]`, `schemes[]`, `wallpapers[]`, `broken[]`, `overrides{}`.

| Array | Entry |
|---|---|
| `presets[]` | a `State` without `applied_at` and `schema`; `wallpaper.thumb` (path or null) added (`index::entry`); `shipped: bool`. `preset` is the entry's own name: for a user preset its name, not its base's. Shipped ones first, sorted, then the user's |
| `schemes[]` | `{scheme, variant, user, palette, colors}`: `user` is true for a scheme in `~/.config/othala/schemes/`, `palette` is key -> `#rrggbb`, `colors` is role -> `#rrggbb` resolved. Shipped ones and the user's are in one list, sorted by name |
| `wallpapers[]` | `{id, path, thumb, themes[], attribution, tags[], colors, color_names}` (`index::build`) |
| `broken[]` | `{preset, error, shipped}`: a preset that does not resolve; only a user one (`shipped` false) can be removed |
| `overrides` | merged `local.toml` overrides (the Appearance page's tweaks live here) |

Rebuilt by `othala theme index` and after every preset/override change. Read by the shell's `Appearance` service.

### display.json (`screens::display_loc`, `src/theme/screens.rs`)
`{"primary": "<output name>"}`; written by `display primary`, read by the CLI (`screens::primary`) and the shell's `Monitors` service.

### generated/hypr-theme.lua
Output of emitter `hypr` (`modules/desktop/hyprland/emit/hypr/emit.toml` in the config repository, template `hypr-theme.lua.j2`) at `<generated>/hypr-theme.lua`. Shell runs it with `hyprctl eval "do\n<file>\nend"` (the `Appearance` service); the `do ... end` wrap is required because hyprctl reads a leading `--` as a flag. Other generated files the shell does not read: `hypr-shell.lua` (`shell::fragment_loc`), `hypr-monitors.lua` (`display::fragment_loc`), `hypr-hardware.lua`, `hypr-input.lua` and `hypridle.conf` (`desktop::input_loc`, `desktop::idle_loc`; written by `desktop set|unset` and `shell use`).

### `<state>/shell`
Plain text: active backend name (`shell::active`, `shell::record`). CLI-owned; the shell should not read it. Only the `shell` module touches it.

## 5. Commands the shell invokes

The shell calls the binary named by `OTHALA_BIN` in its environment (set by the profile's `start` step from `{bin}`).

| Action | argv (after the binary) | Caller service (shell repository) |
|---|---|---|
| Appearance.wallpaper | `theme wallpaper <path> [--screen <monitor>]` | `Appearance` |
| Appearance.ownWallpaper | `theme wallpaper --own`: the base preset's own wallpaper again; the overrides stay | `Appearance` |
| Appearance.set | `theme set <key> <value>` | `Appearance` |
| Appearance.use | `preset use <n>`: shipped, sets `preset = n` and clears `[overrides]`; user, its base and its overrides | `Appearance` |
| preset save/rm | `preset save <n>` / `preset rm <n>`; both refuse a shipped name | `Appearance` |
| copy / edit / delete a scheme | `scheme copy <src> <new>`, `scheme set <n> <role> <hex\|palette-key>...`, `scheme rm <n>`; user schemes only, `set` reapplies when `<n>` is in use, `rm` refuses the one in use and one a saved preset uses | `Appearance` |
| read input/idle | `desktop show --json`: `{"input": {kb_layout?, kb_variant?, kb_options?, repeat_rate?, repeat_delay?, sensitivity?, accel_profile?, natural_scroll?, touchpad: {natural_scroll?, tap_to_click?, disable_while_typing?, scroll_factor?}}, "idle": {lock?, screen_off?, suspend?}}`; only keys that are set | `Desktop` |
| set / unset input and idle | `desktop set <key> <value>...`, `desktop unset <key>...`; keys dotted and whitelisted (`docs/cli.md#desktop-settings`); regenerates `generated/hypr-input.lua` and `generated/hypridle.conf` and reloads what changed | `Desktop` |
| rebuild catalogue | `theme index` (also when `themes.json` is missing) | `Appearance` |
| Hypr preview | `emit hypr --stdout --stdin` with theme-shaped JSON on stdin; stdout is Lua | `Appearance`; `Command::Emit`, `src/cli.rs` |
| health | `doctor --json` | About page (`lib/settings/pages/AboutPage.qml`) |
| update check | `self update --check --json` | About page |
| set primary | `display primary <output>` | `Monitors` |
| save layout | `display save [--icc=<output>=<path>]...` | `Monitors`; `DisplayCmd`, `src/cli.rs` |
| unbind workspace | `display save --unbind <ws>` then `hyprctl reload` | `Monitors`; `DisplayCmd`, `src/cli.rs` |

Rules
- Argv only, no shell interpolation of user values.
- One CLI process at a time (the shell's exec queue); the lib `Othala` singleton keeps this.
- Errors: exit code != 0, and CLI logs to stderr as `level: message`; the shell shows the last stderr line starting with `error: ` (`Othala.qml`), falling back to `othala exited <code>`. The format is byte-stable by design (module docs of `src/ui/log.rs`); with a TTY the glyph form differs, but QML pipes are not TTYs. `Mark::Error|Failed|Blocked|RevertFailed` all render as `error` (`Mark::plain`, `src/ui/style.rs`).
- `--json` exists on: `theme show` (state file as written), `preset list`, `scheme list`, `desktop show`, `wallpaper list`, `diff`, `doctor`, `history`, `txn list`, `txn show`, `self update --check` (`json` flags in `src/cli.rs`). The shell calls `desktop show --json` (the `Desktop` service), `doctor --json` and `self update --check --json` (the About page), and otherwise reads state files. Frozen list: the table above plus these.
- Hyprland is driven by the shell with `hyprctl`, not through the CLI (not part of the contract).

## 6. Shell-owned state (CLI never touches)

| File | Writer (shell repository) |
|---|---|
| `<state>/astral.json` | `Notifs` (`dnd` only) |
| `<state>/clipboard.json` | `Clipboard` |
| `<state>/capture.json` | `Capture` |

Rule: shell files live in `<state>` but are named for the shell; CLI-owned files are the ones in section 4. The shell's own settings (bar, density, clock, notification limits, night light) are `~/.config/othala/<shell>.json`, written by the shell's `Settings` singleton and never read or written by the CLI. The lib `Othala` singleton owns `stateDir`.

## 7. Import mechanism

Decided: per-file symlinks of `<shell_root>/lib/` into the path named by the profile's `lib` field, imported as `import qs.lib`. Hot reload: in-place writes reload; write-by-rename does not (same as astral).

## 8. Non-goals (this phase)

- Layout in the CLI: the bar and its layout are the shell's own settings, so no preset, override or state file carries them.
- Any new shell->CLI command beyond section 5.
- `minimal` backend (dropped).
- Changing the 34-role vocabulary.
