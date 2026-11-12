# Tasks: modules, portable setup, and Pi

The work of [plan-modules.md](plan-modules.md), cut into tasks. A task names the repository and the
files it may touch, its dependencies, how it is verified and when it is accepted. Tasks in one wave
have disjoint files and run in parallel, each in its own worktree; the parent checks each diff,
cherry-picks it onto `master`, and starts the next wave. Phase 1 is cut in full; later phases are cut
when the phase before them lands, since what they touch depends on it.

The CLI gate, for every CLI task: `cargo fmt --check && cargo clippy --all-targets --locked -- -D
warnings && cargo test --locked`. The config gate: `.ci/check.sh` with `OTHALA_BIN` set to a binary
built from the CLI at the same step.

## Phase 1: modules (Arch only)

Status: landed, released as 0.11.0.

Decisions taken for this phase, beyond the plan:

- A `pkg` recipe's per-distribution list holds the same entries as `packages/*.json` today: a name,
  or `{"name": …, "aur": true}`. An AUR package that sits beside repository packages needs no
  separate recipe; the `aur` kind is for a module that has nothing but AUR packages.
- No `[modules]` table in `local.toml` means every module this platform can run is enabled, which is
  what a machine has today. The migration writes the table; `module add` and `module rm` write it.
- The `system` and `desktop` layers run on Arch; `tools` on any supported distribution, which in
  this phase is Arch.
- `system/` (root-owned files) stays at the top of the config repository; phase 2 decides its place.
- `stow/agents` moves whole into one `tools/agents` module; phase 4 splits it.
- Emitters render only for enabled modules from this phase on.

### Wave 1a (parallel)

Status: landed (1.1, 1.2).

**1.1 Config repository into modules** (config)
- Files: `stow/`, `emit/`, `packages/`, `modules/`, `.ci/`, `othala.toml`.
- `git mv` every stow package to `modules/<layer>/<name>/home/` and every emitter to
  `modules/<layer>/<owner>/emit/<emitter>/`; split `packages/*.json` into each module's
  `module.json` (`install: [{"kind": "pkg", "arch": [...]}]`); `packages/hardware.json` becomes
  `modules/system/hardware/hardware.json`. `othala.toml`: `schema = 5`, `cli = ">=0.11.0"`.
- Mapping:

  | Module | home from | emitters | packages |
  |---|---|---|---|
  | system/base | | | boot, filesystem and security packages of `base.json` |
  | system/snapper | | | snapper, snap-pac, grub-btrfs |
  | system/greeter | | | greetd, greetd-tuigreet |
  | system/hardware | | | `hardware.json` |
  | desktop/hyprland | `stow/hypr` | hypr hyprlock hyprpaper mako fuzzel gtk qt | the session part of `desktop.json` |
  | desktop/wireplumber | `stow/wireplumber` | | pipewire, wireplumber and the audio packages |
  | desktop/shell | | | none; the shell checkout is linked by `othala shell use` |
  | tools/theme | | | matugen and the fonts |
  | tools/zsh | `stow/zsh` | | zsh, its plugins and the CLI toolbelt of `base.json` |
  | tools/<app> | `stow/<app>` | `emit/<app>` | its own package |

  `tools/<app>` covers starship tmux git nvim bat task mpv foot librewolf; `tools/btop` and
  `tools/yazi` have no `home/`; `tools/agents` is `stow/agents` with the agents and LSP servers of
  `dev.json`, `tools/nvim` gets the rest of `dev.json`. A module with emitters requires `theme`.
- Verify: `.ci/check.sh` once 1.2 to 1.5 have landed; until then, every file of `stow/`, `emit/` and
  `packages/` has exactly one new home (`git status` shows renames only, plus the manifests).
- Accept: no `stow/`, `emit/` or `packages/` left; every package of the old sets is in exactly one
  manifest.

**1.2 Module model** (cli)
- Files: `src/module.rs` (new), `src/lib.rs`, `src/names.rs`, `src/platform.rs`.
- `ModuleName`; `Manifest` (`label`, `description`, `requires`, `install`, `emit`, `service`,
  `deny_unknown_fields`); `Recipe` with the `pkg` kind only; `Layer` (`system`, `desktop`, `tools`)
  and whether this platform runs it; `all(sys)` discovers `modules/<layer>/<name>/module.json` and
  fails on a name in two layers; `closure(names)` adds what they require, and fails on an unknown or
  cyclic requirement; `enabled(sys)` reads `[modules] enabled` from `local.toml` (absent: every
  runnable module); `Module::home()`, `Module::emit_dir()`, `Module::packages(distro)`.
- Verify: `cargo test module::`.
- Accept: unit tests cover discovery, a duplicate name, an unknown and a cyclic requirement, the
  absent table and an explicit one.

### Wave 1b, after 1.2 (parallel)

Status: landed (1.3 to 1.5).

**1.3 Link per module** (cli)
- Files: `src/link/`, `src/cmd/link.rs`, `src/paths.rs`, `src/doctor/checks.rs`.
- A module's `home/` is one package. `othala link [module…]` and `unlink` take module names and
  default to the enabled modules. `OTHALA_STOW_DIR` goes; doctor's check of uncommitted changes
  looks at every `modules/*/*/home`.
- Verify: `cargo test link::` and the doctor tests.
- Accept: linking a module links its `home/` exactly as a stow package was linked.

**1.4 Packages per module** (cli)
- Files: `src/pkg.rs`, `src/cmd/sync.rs`, `src/cmd/hardware.rs`, `src/hardware.rs`, `src/cli.rs`
  (the `sync` arguments only).
- `othala sync pkg [module…]` installs the enabled modules' `pkg` recipes for Arch, plus the active
  backend's packages and `[packages] extra`. `othala hardware` reads
  `modules/system/hardware/hardware.json`. `SetName` and `packages/` go.
- Verify: `cargo test pkg:: hardware::`.
- Accept: the installed list for the enabled modules matches what the old sets declared.

**1.5 Emitters per module** (cli)
- Files: `src/emit/`, `src/cmd/theme.rs` (only where it lists emitters).
- Emitters are found in `modules/*/*/emit/<name>/`; `all` returns those of enabled modules, `find`
  finds any by name. An emitter name in two modules is an error.
- Verify: `cargo test emit:: theme::`.
- Accept: `theme reapply` renders the enabled modules' emitters and no others.

### Wave 1c, after 1.3 to 1.5 (parallel)

Status: landed (1.6, 1.7).

**1.6 `othala module`** (cli)
- Files: `src/cli.rs` (the `Module` command, alias `mod`), `src/cmd/mod.rs`, `src/cmd/module.rs`
  (new), `tests/cli.rs`.
- `list [--json]`, `show <name>`, `add <name>…`, `rm <name>…`, as the plan's table; `add` is one
  transaction per module: write `[modules] enabled`, install, link, emit. `rm` refuses a module an
  enabled one requires. `start|stop|status|enable|disable` wait for a module with a service.
- Verify: `cargo test module` and `tests/cli.rs`.
- Accept: `module add nvim` on a sandbox enables `nvim` and `theme`, links both, renders the nvim
  emitter.

**1.7 Migration, schema 5, bootstrap and update** (cli)
- Files: `src/cmd/update.rs`, `src/compat.rs`, `src/cmd/bootstrap.rs`.
- `CONFIG_SCHEMA = 5`. The first `update` with no `[modules]` table writes `enabled` as every module
  with a link into its `home/` now, plus what they require. Bootstrap's `packages`, `links` and
  `theme` steps act on the enabled modules.
- Verify: `cargo test update:: bootstrap:: compat::`.
- Accept: a sandbox linked from the old `stow/` layout gets `[modules] enabled` naming exactly the
  linked packages and loses no link.

### Wave 1d, after 1.6 and 1.7

Status: landed in both repositories.

**1.8 Documentation** (cli, config)
- Files: `docs/cli.md`, `docs/contract.md`, `docs/plan-modules.md`, `README.md`; in config
  `SPECS.md`, `docs/02-stow.md` and the docs that name `stow/`, `emit/` or `packages/`.
- Accept: no document names `stow/`, `emit/` or `packages/` as current; section 1 leaves the plan
  for cli.md.

**1.9 Integration** (parent)
- Build the binary; against the real config checkout in a throwaway `HOME`, run `module list`,
  `module show nvim`, `--dry-run link` and `--dry-run sync pkg`; run the config gate.
- Release: version 0.11.0.

Status: done. All four commands behaved against the real checkout and the config gate passed.

## Phase 2: portable setup

`bootstrap` limited to the system layer; `install.sh` on any distribution; the dnf backend; `release`
recipes with verification; `GuardFiles`; `othala heal`. Cut when phase 1 lands.

## Phase 3: the picker and `othala setup`

## Phase 4: the agents split and the theme off Hyprland

## Phase 5: Pi

Configuration, the bridge, guardrails, then the other extensions, `tasks` last.

## Phase 6: SearXNG and the `web` extension
