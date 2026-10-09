# CLI <-> shell contract

Between the `othala` binary (this repository), the config checkout (`OTHALA_ROOT`) and the shell checkout (`OTHALA_SHELL_ROOT`). Rust paths are relative to this repository (`src/...`); `.qml` paths are in the shell repository, under `shells/astral/stow/astral/.config/quickshell/astral/`; `emit/` and `themes/` are in the config repository. Line numbers were taken at the split and may have drifted. OPEN = undecided or unverified.

## 1. Checkouts and env

| Thing | Value | Source |
|---|---|---|
| `OTHALA_ROOT` | config repo; default `$XDG_DATA_HOME/othala/config` (today `.../othala/repo`) | src/paths.rs:76-77 |
| `OTHALA_SHELL_ROOT` | shell repo; default `$XDG_DATA_HOME/othala/shell` (new field `Paths.shell_root`) | new |
| data dir | `$XDG_DATA_HOME/othala` (`~/.local/share/othala`) | src/paths.rs:75 |
| config dir | `$XDG_CONFIG_HOME/othala`, holds `local.toml` | src/paths.rs:80, 112-114 |
| state dir | `$XDG_STATE_HOME/othala` (`~/.local/state/othala`) | src/paths.rs:83 |
| cache dir | `$XDG_CACHE_HOME/othala` | src/paths.rs:84 |
| bin dir | `~/.local/bin` | src/paths.rs:85 |
| generated | `<state>/generated` ; backup `<state>/backup` ; shell state `<state>/shell` | src/paths.rs:107-112, 134 |
| stow dir | `<OTHALA_ROOT>/stow` | src/paths.rs:104 |
| exported to emitters/hooks | `OTHALA_ROOT OTHALA_STOW_DIR OTHALA_CONFIG_DIR OTHALA_STATE_DIR OTHALA_DATA_DIR OTHALA_CACHE_DIR OTHALA_GENERATED_DIR OTHALA_BACKUP_DIR OTHALA_SHELL_STATE` (+ new `OTHALA_SHELL_ROOT`) | src/paths.rs:120-130 |
| clone URL | `OTHALA_REPO` or `DEFAULT_URL` (currently gitlab.com/brewcoua/othala.git); one URL per repo after split | src/repo.rs:16, src/cmd/bootstrap.rs:300 |

Rules
- Env is read once, in `Paths::from_env`; nothing else reads `OTHALA_*`.
- Relative `OTHALA_*_ROOT` is made absolute against cwd (src/paths.rs:155-160).
- Migration: first `othala update` after upgrade: if `<data>/repo` exists and `<data>/config` does not, clone config to `<data>/config` and shell to `<data>/shell`, unlink every package linked from `<data>/repo`, link the new ones (one txn), and delete `<data>/repo` only after `doctor` passes. No `repo` compat symlink.
- Shell stow dir is `<shell_root>/shells/<name>/stow` (today `<root>/shells/<name>/stow`, src/shell.rs:129-131).

## 2. Compat

`othala.toml` at the root of each data repo, parsed with `deny_unknown_fields` (src/compat.rs:19-23):

| Key | Type | Meaning |
|---|---|---|
| `cli` | semver req, e.g. `">=0.6.0"` | binaries the repo works with |
| `schema` | int | data layout; binary has const `SCHEMA = 2` (src/compat.rs:14) |

- Check: `cli` does not match, or repo `schema` > binary -> "run othala self update"; repo `schema` < binary -> "run othala repo pull" (src/compat.rs:70-78).
- Missing file = accepted, debug log only (src/compat.rs:81-84).
- After split: run per root (config and shell). Each repo has its own `schema`; The binary has one const per repo kind (`CONFIG_SCHEMA`, `SHELL_SCHEMA`).
- `schema` here is the repo layout; the new `schema` inside `theme.json`/`themes.json` (section 4) is the state-file format. Different numbers.

## 3. Shell profile: `<shell_root>/shells/<name>/profile.json`

Parsed by `Profile` (src/shell.rs:72-98), `deny_unknown_fields`; `check()` at src/shell.rs:160-186.

| Field | Type today | Notes |
|---|---|---|
| `name` | string | required |
| `description` | string? | |
| `components` | [string] | informational |
| `packages` | [SetName] | today refs `packages/shell-<name>.json` (`{description, pacman[], aur[]}`); special case `shell-*` in src/pkg.rs:149-158 |
| `stow` | [PackageName] | empty = every dir in `stow/` (src/shell.rs:195-200) |
| `start` / `stop` / `reload` | [Step] | argv, no shell. `Step` = `["a","b"]` or `{"run":[...],"may_fail":bool}` (src/shell.rs:33-42). First element must be non-empty |
| `programs` | map name -> command line | keys `[a-z_][a-z0-9_]*`; becomes `othala.<k> = "..."` in `generated/hypr-shell.lua` |
| `layer_rules` | [{name, match, effects}] | effects: string/number/bool; keys lowercase+`_` |
| `replaces` | [string] | |

Planned changes
1. `packages`: inline list of package names (replaces set refs). Drop `packages/shell-astral.json` and the `shell-` prefix filter in `default_sets`. Shape: `{"pacman":[..],"aur":[..]}`, same as set files.
2. Placeholders in `start`/`stop`/`reload` steps and in `programs`: `{shell_root}`, `{bin}` (absolute path of the running `othala`). Substituted at hook-op build time (`hook_ops`, src/shell.rs:205) and in `render` (src/shell.rs:230). Only these two placeholders; any other `{name}` is an error at `check()`. No escape syntax. `start` passes `OTHALA_BIN={bin}` via `env`; the shell reads `OTHALA_BIN` from its environment.
3. New field `lib`: path relative to `$HOME` (e.g. `.config/quickshell/astral/lib`). The CLI links every file under `<shell_root>/lib/` there as per-file symlinks (same linker semantics as stow, so hot reload works). Imported as `qs.lib`.
4. Remove backend-emitter lookup `shells/<b>/emit` (src/emit/mod.rs:45-50) together with `minimal`.

## 4. State files: CLI writes, shell reads

All under `<state>` (`~/.local/state/othala`). Shell watches them.

### theme.json (src/theme/model.rs:192-209, `State`)
Pretty JSON + trailing newline (src/theme/model.rs:213).

| Field | Type |
|---|---|
| `theme` | ThemeName (id) |
| `name` | string |
| `scheme` | SchemeName |
| `variant` | `"dark"` or `"light"` |
| `match_wallpaper` | bool |
| `wallpaper` | `{id: string?, path: string?, override: bool, mode: "duplicate"\|"split"\|"stretch", screens: {monitor: file}}` (src/theme/model.rs:174-190) |
| `colors` | role -> `#rrggbb`, 34 roles (src/theme/model.rs:14-49): base surface surface_alt overlay on_surface on_surface_dim primary on_primary secondary on_secondary tertiary accent success warning error on_error border border_active ansi0..ansi15 |
| `shape` | `{radius:u32, gap:u32, border:u32, blur:bool, opacity:number}` (src/theme/model.rs:62-69) |
| `layout` | `{bar:string, density?:string, dock?:bool, bar_modules?:[string], bar_screens?:"all"\|"primary"}` (src/theme/model.rs:73-84) |
| `fonts` | `{ui:string, mono:string, size:number}` (src/theme/model.rs:88-92) |
| `applied_at` | string (UTC stamp); absent in catalogue entries (src/theme/model.rs:206-208) |
| `schema` (NEW) | int, top-level, starts at 1; CLI-owned const, separate from compat schemas |

Read by shell: `services/Theme.qml:24-27`.

### themes.json (src/theme/index.rs:140-150; path src/theme/mod.rs:50-52)
Top level: `generated_at`, `themes[]`, `presets[]`, `schemes[]`, `wallpapers[]`, `broken[]`, `overrides{}`, plus NEW `schema` int.

| Array | Entry |
|---|---|
| `themes[]` | a `State` without `applied_at`; `wallpaper.thumb` (path or null) added (src/theme/index.rs:158-166) |
| `presets[]` | same as theme entry plus `preset: name` (src/theme/index.rs:92-95) |
| `schemes[]` | `{scheme, variant, colors}` (src/theme/index.rs:111) |
| `wallpapers[]` | `{id, path, thumb, themes[], attribution, tags[], colors, color_names}` (src/theme/index.rs:128-137) |
| `broken[]` | `{theme\|preset, error}` |
| `overrides` | merged `local.toml` overrides (tweak keys live here) |

Rebuilt by `othala theme index` and after every theme/preset/override change. Read at `services/Themes.qml:26`.

### display.json (src/theme/screens.rs:84-87)
`{"primary": "<output name>"}`; written by `display primary`, read by CLI (src/theme/screens.rs:90-92) and `services/Monitors.qml:240`. OPEN: any other keys (only `primary` read by CLI; shell side not checked for others).

### generated/hypr-theme.lua
Output of emitter `emit/hypr` (`emit/hypr/emit.toml:5` in the config repository, template `hypr-theme.lua.j2`) at `<generated>/hypr-theme.lua`. Shell runs it with `hyprctl eval "do\n<file>\nend"` (`Themes.qml:224`); the `do ... end` wrap is required because hyprctl reads a leading `--` as a flag. Other generated files the shell does not read: `hypr-shell.lua` (src/shell.rs:121-123), `hypr-monitors.lua`.

### `<state>/shell`
Plain text: active backend name (src/emit/mod.rs:35-43, src/shell.rs:117-119). CLI-owned; shell should not read it. Owned by the `shell` module.

## 5. Commands the shell invokes

Shell currently calls `$HOME/.local/bin/othala` (Themes.qml:31); target `{bin}` / `OTHALA_BIN`. The shell reads `OTHALA_BIN` from its env (set by the `start` step).

| Caller | argv (after the binary) | Source |
|---|---|---|
| Themes.use | `theme use <id>` | Themes.qml:98 |
| Themes.wallpaper | `theme wallpaper <path> [--screen <monitor>]` | Themes.qml:103 |
| Themes.set | `theme set <key> <value>` | Themes.qml:107 |
| Themes.unset | `theme unset <key>` | Themes.qml:111 |
| batch tweak apply | `theme unset <k>...` then `theme set <k> <v>...` (sequential steps) | Themes.qml:118-120 |
| preset use/save/rm | `preset use <n>` / `preset save <n>` / `preset rm <n>` | Themes.qml:126-134 |
| rebuild catalogue | `theme index` (also when `themes.json` is missing) | Themes.qml:138, 263 |
| Hypr preview | `emit hypr --stdout --stdin` with theme-shaped JSON on stdin; stdout is Lua | Themes.qml:226 ; src/cli.rs:154-162 |
| set primary | `display primary <output>` | Monitors.qml:153 |
| save layout | `display save [--icc=<output>=<path>]...` | Monitors.qml:182 ; src/cli.rs:300-310 |
| unbind workspace | `display save --unbind <ws>` then `hyprctl reload` | Monitors.qml:190 ; src/cli.rs:306-309 |

Rules
- Argv only, no shell interpolation of user values; the `sh -c` forms above pass the binary and values as positional args.
- One CLI process at a time (Themes.qml queue, 141-196); the lib `Othala` singleton keeps this.
- Errors: exit code != 0, and CLI logs to stderr as `level: message`; the shell shows the last stderr line starting with `error: ` (Themes.qml:159-166, 183), falling back to `othala exited <code>`. The format is byte-stable by design (src/ui/log.rs:12-14); with a TTY the glyph form differs, but QML pipes are not TTYs. `Mark::Error|Failed|Blocked|RevertFailed` all render as `error` (src/ui/style.rs:102, 183).
- `--json` exists on: `theme list`, `theme show` (state file as written), `preset list`, `wallpaper list`, `diff`, `doctor`, `history`, `txn list`, `txn show`, `self update --check` (src/cli.rs:168,174,188,197,203,240,268,347,414,420). The shell uses none today; it reads state files. Frozen list: the table above plus these.
- Hyprland is driven by the shell with `hyprctl`, not through the CLI (not part of the contract).

## 6. Shell-owned state (CLI never touches)

| File | Writer | Source |
|---|---|---|
| `<state>/astral.json` | Notifs.qml (and astral settings) | services/Notifs.qml:169 |
| `<state>/clipboard.json` | Clipboard.qml | services/Clipboard.qml:152 |
| `<state>/capture.json` | Capture.qml | services/Capture.qml:132 |

Rule: shell files live in `<state>` but are named for the shell; CLI-owned files are the ones in section 4. OPEN: `astral.json` also holds displays settings added in recent commits (not inspected). These paths are duplicated per service today (state dir computed 5 times); lib `Othala` singleton will own `stateDir`.

## 7. Import mechanism

Decided: per-file symlinks of `<shell_root>/lib/` into the path named by the profile's `lib` field, imported as `import qs.lib`. Hot reload: in-place writes reload; write-by-rename does not (same as astral today).

## 8. Non-goals (this phase)

- Tweaks, schemes, wallpaper-selection overhaul. Tweak keys stay `[overrides]` keys reaching the shell only via `theme.json`/`themes.json`.
- Any new shell->CLI command beyond section 5.
- `minimal` backend (dropped).
- Changing the 34-role vocabulary.
