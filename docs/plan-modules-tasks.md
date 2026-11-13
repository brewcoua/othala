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

## Phases 2 and 3: portable setup, the picker and `othala setup`

The two phases land as one release: a `bootstrap` cut down to the system layer leaves a fresh
machine without a desktop until `othala setup` exists.

Decisions taken, beyond the plan:

- `platform::Distro` is `arch` or `fedora`, from `ID` in `/etc/os-release` (`OTHALA_OS_ID` still
  overrides). `system` and `desktop` run on Arch, `tools` on both.
- A `pkg` recipe holds one list per distribution, `arch` and `fedora`. An entry flagged `aur` is
  Arch only. A module with no list for this distribution and no other recipe that applies cannot run
  here, and is not offered.
- `bootstrap` keeps the steps a machine needs before any module: `base`, `helper`, `checkout`,
  `hardware`, `system`. `setup` runs the rest, each only while the module it serves is enabled:
  `checkout` (always), the picker, `module add` for the selection, then `assets`, `index` and
  `theme` (`theme`), `plugins` (`nvim`), `shell` (`shell`), `services` and `defaults` (`hyprland`),
  `login-shell` (`zsh`). Its progress is kept like bootstrap's, in `setup.json`.
- `release` recipes ship in phase 2 with one real user: a new `tools/claude` module, Claude Code's
  `~/.claude` files moved out of `tools/agents` and installed from Anthropic's signed release.
  The rest of the agents split stays in phase 4.
- `CONFIG_SCHEMA` goes to 6: a 0.11 binary would refuse a manifest with `fedora` or `release`.
- The packages Fedora's repositories lack are installed by other recipes rather than left out
  (plan section 3): every applicable recipe runs, not the first; new kinds `npm`, `git` and
  `repo`; `release` gains GitHub's latest release, checksum files and archives. Nothing is pinned
  in a module, so `verify: {"sha256": …}` from 2.3 goes. LibreWolf comes from its own repository
  on Fedora.

### Wave 2a (parallel)

Status: landed.

**2.1 Distributions** (cli)
- Files: `src/platform.rs`, `src/module.rs`.
- `Distro`; `Layer::runs_here` per the decision; `Recipe::Pkg { arch, fedora }`; `Module::packages`
  takes the distro; a module whose recipes give nothing on this distro does not run here
  (`Module::runs_here`).
- Verify: `cargo test platform:: module::`.
- Accept: a tools module with only an `arch` list does not run on Fedora; one with `fedora` does.

**2.4 `GuardFiles` and `othala heal`** (cli)
- Files: `src/txn/ops/guard.rs` (new), `src/txn/ops/mod.rs`, `src/txn/op.rs`, `src/cli.rs` (the
  `Heal` command), `src/cmd/mod.rs`, `src/cmd/txn.rs`.
- `GuardFiles` records the bytes of `~/.zshrc`, `~/.zshenv`, `~/.bashrc`, `~/.profile`,
  `~/.bash_profile` and every file under `~/.config/fish/`, following links to the real file; after
  the guarded ops it restores what changed and logs the lines that were added; on undo it restores
  too. `othala heal` rolls back every unfinished transaction without prompting.
- Verify: `cargo test guard heal txn::`.
- Accept: a fake installer that appends to `~/.zshrc` (a link into the checkout) leaves the
  checkout's file byte-identical and the added line in the log.

**2.7 `install.sh` on any distribution** (cli)
- Files: `install.sh`.
- No Arch check; needs `curl` and `sha256sum` (fails naming the missing one); installs `git` with
  `pacman` or `dnf` when missing; offers `othala bootstrap` on Arch and `othala setup` elsewhere.
- Verify: `sh -n install.sh`, `shellcheck` and `shfmt -d` if present; a run with `OTHALA_OS_ID=fedora`
  and a fake `PATH` that stops before the download.
- Accept: no `arch`-only refusal left; the offered command follows the distribution.

### Wave 2b, after 2.1 (parallel)

Status: landed.

**2.2 dnf backend** (cli)
- Files: `src/pkg.rs`, `src/txn/ops/pkg.rs`, `src/cmd/sync.rs`.
- `Tool::Dnf` (`sudo dnf install --assumeyes` under `--noconfirm`, else interactive); installed
  check with `rpm -q`; `sync pkg` picks the backend from the distro; AUR entries and the helper only
  on Arch; the system upgrade step in `update` uses `dnf upgrade` on Fedora.
- Verify: `cargo test pkg:: sync`.
- Accept: on a sandbox with `OTHALA_OS_ID=fedora`, `sync pkg` runs `sudo dnf install` with the
  modules' `fedora` lists and never calls pacman or paru.

**2.3 `release` recipes** (cli)
- Files: `src/release.rs` (new), `src/txn/ops/release.rs` (new), `src/txn/ops/mod.rs`,
  `src/module.rs` (the `Release` variant only).
- The recipe, as `tools/claude` will use it (URLs, fingerprint and manifest shape checked against
  Anthropic's servers on 2026-11-12: `stable` is a bare version, `manifest.json` has
  `platforms.<platform>.{binary,checksum,size}`, `manifest.json.sig` is a detached gpg signature):

  ```json
  { "kind": "release",
    "version": "https://downloads.claude.ai/claude-code-releases/stable",
    "url": "https://downloads.claude.ai/claude-code-releases/{version}/{platform}/claude",
    "platforms": { "x86_64": "linux-x64", "aarch64": "linux-arm64" },
    "dest": "~/.local/share/claude/versions/{version}",
    "link": "~/.local/bin/claude",
    "verify": { "manifest": {
      "url": "https://downloads.claude.ai/claude-code-releases/{version}/manifest.json",
      "signature": "https://downloads.claude.ai/claude-code-releases/{version}/manifest.json.sig",
      "key": "https://downloads.claude.ai/keys/claude-code.asc",
      "fingerprint": "31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE",
      "checksum": "platforms.{platform}.checksum" } } }
  ```

  `verify` is one of `manifest` (above), `sha256` (a pinned hex digest, which needs a pinned
  version: `version` is then a literal, not a URL) or `none`. A signature on the binary itself waits
  for a module that has one. `release::plan(sys, module)` returns the ops: download to a `.part` file in
  the cache, verify, place under the module's prefix, link the binary into `~/.local/bin`; before
  downloading, print origin, version, method and fingerprint; after, the result. gpg runs with a
  temporary `GNUPGHOME`. No verification needs `--yes`.
- Verify: `cargo test release` against local fixtures (a test key, a signed manifest), no network.
- Accept: a manifest signed by another key, or a binary whose sha256 differs, installs nothing.

### Wave 2b', after 2.3 (parallel, beside 2.2)

Status: landed.

**2.11 `release`: GitHub, checksum files, archives** (cli)
- Files: `src/release.rs`, `src/release/tests.rs`, `src/txn/ops/release.rs`, `src/module.rs` (the
  `Release` variant and `Verify` only), `Cargo.toml`, `Cargo.lock`.
- `version` is a URL or `{"github": "owner/repo"}` (`/repos/{repo}/releases/latest`; `{tag}` is
  `tag_name`, `{version}` the tag without a leading `v`). `url` names the asset; for GitHub it may
  instead be `asset`, an asset name template looked up in the release. Archives (`.tar.gz`,
  `.tar.xz`, `.zip`) unpack into the version directory, refusing absolute paths, `..` and links
  that leave it; a plain file is placed as is. `link` becomes `links`, a map from a path under `~/`
  to a path inside the version directory (`{dir}`), so one release can link several binaries or
  a font directory. `verify`: `manifest` (2.3), `{"checksums": "<url>"}` (a `SHA256SUMS`-style
  file, or one with a bare digest), or absent: then a GitHub asset's `digest` (`sha256:…`) is used
  when present, else a warning and the install goes on. `{"sha256": …}` and `"none"` go. Missing
  manifest, signature or checksum file, or no line for the asset: ask, default no, `--yes` does not
  answer, no terminal refuses. Bad signature or sha256 mismatch: refuse. After a newer version is
  linked, the previous version directory is removed.
- Verify: `cargo test release` with local fixtures (no network): a tarball, a zip with `..`, a
  checksum file with and without the asset, a GitHub API response with and without `digest`.
- Accept: a mismatching sha256 installs nothing; a missing checksum file prompts and refuses
  without a terminal; an archive entry escaping the directory installs nothing.

**2.12 Recipes add up; `npm`, `git`, `repo`** (cli)
- Files: `src/module.rs` (the `Recipe` enum apart from `Release`, `runs_here`), `src/recipe.rs`
  (new), `src/txn/ops/recipe.rs` (new), `src/txn/ops/mod.rs`, `src/txn/op.rs`.
- Every applicable recipe runs, in order; non-`pkg` kinds take an optional `distros` list.
  `Module::runs_here` is true when any recipe applies (fixes 2.3's note: a module with an empty
  `pkg` list here and a `release` recipe runs). `npm`: `{"kind": "npm", "packages": [...]}`,
  `npm install --global --prefix ~/.local`; skipped when every package is already under
  `~/.local/lib/node_modules`. `git`: `{"kind": "git", "url": "https://…", "dest": "~/…"}`, a shallow
  clone, skipped when `dest` is a clone of that URL. `repo`: `{"kind": "repo", "fedora": "<url of a
  .repo file>"}`; fetch the file, print its URL, `baseurl` and `gpgkey`, and ask (plan section 3);
  skipped when a repository with the same section id or `baseurl` exists in any
  `/etc/yum.repos.d/*.repo`; added with `sudo dnf config-manager addrepo --from-repofile=<url>`.
  `recipe::plan(sys, module, assume_yes)` returns the ops of all applicable recipes in order, `pkg`
  excluded (2.2 batches those across modules), and calls `release::plan` for `release`.
- Verify: `cargo test recipe module::`.
- Accept: a sandbox with a `librewolf` section already in `/etc/yum.repos.d/` plans no `repo` op;
  a module with `pkg` for Arch and `npm` with `distros: ["fedora"]` plans npm only on Fedora.

### Wave 2c, after 2.2, 2.11 and 2.12 (parallel)

Status: 2.5, 2.6, 2.8 and 2.13 landed, with bare `.gz` assets for taplo; 2.9 landed; 2.10 open.

**2.5 `bootstrap`, `setup` and the picker** (cli)
- Files: `src/cmd/bootstrap.rs`, `src/cmd/bootstrap/`, `src/cmd/setup.rs` (new), `src/cli.rs` (the
  `Setup` command), `src/cmd/mod.rs`, `src/ui/prompt.rs` (a multi-select, if it has none).
- As decided above. The picker is `inquire::MultiSelect`, rows `name  label` with the label dimmed,
  enabled modules preselected, only modules that run here; then the summary of plan section 2
  (install method per recipe, links count, what is required) and one confirmation. With no terminal,
  `setup` takes `--modules a,b,…` or the enabled list.
- Verify: `cargo test bootstrap setup`.
- Accept: bootstrap's step list is the five steps and ends with `next: othala setup`; setup on a
  sandbox with `--modules nvim` enables `nvim` and `theme` and runs only the steps they gate.

**2.6 Recipes in sync, module add and update** (cli)
- Files: `src/cmd/sync.rs`, `src/cmd/module.rs`, `src/cmd/update.rs`.
- `sync pkg` and `module add` run every applicable recipe of each module, in order (2.12's
  `recipe::plan`), non-`pkg` ones inside one `GuardFiles`; `update` reinstalls a `release` when a
  newer version is published, and runs `npm update` and `git pull` for those kinds; `module show`
  prints each applicable recipe with its method (and fingerprint for a manifest).
- Verify: `cargo test sync module update`.
- Accept: `module add claude` on a sandbox plans the release install inside a guard; `module show
  claude` names the method and the fingerprint; on `OTHALA_OS_ID=fedora` a module with `pkg` and
  `npm` recipes plans both, in order.

**2.8 Config: Fedora lists and `tools/claude`** (config)
- Files: `modules/tools/*/module.json`, `modules/tools/claude/` (new), `modules/tools/agents/`,
  `othala.toml`.
- `fedora` lists for the tools modules whose packages Fedora's official repositories carry;
  `tools/claude` with `home/.claude/` (moved from `tools/agents`), the `release` recipe, and
  `"env": {"DISABLE_AUTOUPDATER": "1"}` in its `settings.json`; `claude-code` leaves `tools/agents`.
  `schema = 6`, `cli = ">=0.12.0"`.
- Verify: the config gate with a binary from 2.6.
- Accept: every Fedora package name checked against Fedora's repositories (`dnf info` or
  packages.fedoraproject.org), the result in the commit message.

**2.13 Config: recipes for what Fedora lacks** (config), after 2.11 and 2.12
- Files: `modules/tools/*/module.json`, `modules/desktop/*/module.json` where needed,
  `modules/tools/zsh/` (the `fpath` for zsh-completions), `modules/tools/claude/module.json`
  (`link` becomes `links`).
- On Fedora: npm for pyright, typescript-language-server, yaml-language-server,
  svelte-language-server and opencode-ai (with `nodejs-npm` in the `pkg` list); `release` from
  GitHub for lua-language-server, taplo, fnm, croc, starship, yazi (and `ya`), the JetBrains Mono
  Nerd Font and uosc (check the asset names and whether each publishes checksums); `git` for
  zsh-completions; `repo` plus `pkg` for librewolf. Check whether a link into `~/.config/mpv` would
  land inside the checkout before choosing where uosc goes.
- Verify: the config gate with a binary from 2.11 and 2.12.
- Accept: each recipe's asset URL, checksum source and digest presence checked against the live
  release, recorded in the commit message.

### Wave 2d

Status: 2.9 done; 2.10 open.

**2.9 Documentation** (cli, config): cli.md (setup, bootstrap, recipes, distributions, guard,
heal, schema 6), contract.md, plan-modules.md trimmed, the config repository's SPECS.md and
`docs/01-bootstrap.md`.

**2.10 Integration** (parent): the binary against the real checkout in a throwaway `HOME` with
`OTHALA_OS_ID=arch` and `fedora`; `module show claude`; the config gate; release 0.12.0.

## Phase 4: the agents split and the theme off Hyprland

Decisions taken, beyond the plan:

- The theme engine already runs without Hyprland or the shell: every reload hook skips when its
  program or session is absent, and `preset use` refuses a wallpaper-matched preset without
  matugen. What is missing is the fallback colour files and dropping `requires: ["theme"]` from the
  `tools` modules.
- An emitter output may name a `fallback`, a static file beside the template. When an enabled
  module's output does not exist, `link` (and so `module add` and `setup`) writes the fallback there
  and runs the emitter's reload hooks; `theme reapply` overwrites it with the rendered file. Fallbacks
  for `foot` (a missing include is an error), `task`, `mpv` and `bat`; `nvim`, `tmux` and
  `starship` already guard their include.
- `agents` splits into `agents-common` (`AGENTS.md` at `~/.config/agents/AGENTS.md`, linked as
  `~/.config/opencode/AGENTS.md` and `~/.claude/CLAUDE.md`, and the shared skills) and `opencode`;
  `claude` requires `agents-common`. A machine whose `[modules] enabled` names `agents` gets
  `agents-common` and `opencode` in its place: a table of renamed modules in the binary, applied by
  `othala update` and by `module` commands, since a name the checkout no longer has would stop
  every command.
- opencode keeps `futhark` as a provider in `disabled_providers`, and sets no default model. Claude
  Code drops every plugin and marketplace: `honey`, `caveman`, `rust-analyzer-lsp`, `lua-lsp`.
- Config requires cli 0.13.0; the schema stays 6 (no format an older binary would misread, beyond
  `fallback`, which 0.12 refuses as an unknown field, so the `cli` requirement covers it).

### Wave 4a (parallel)

**4.1 Emitter fallbacks** (cli)
- Files: `src/emit/` (the `[[output]]` table gains `fallback`), `src/link/` or `src/cmd/link.rs`
  (planning the writes), tests.
- `fallback` names a file in the emitter directory; it must exist. For each enabled module's
  emitter output whose path does not exist, `link` plans a write of the fallback (mode 0644) and that
  emitter's reload hooks; an existing output is never touched. `--dry-run` shows it.
- Verify: `cargo test emit link`.
- Accept: with no active theme, `module add foot` on a sandbox writes the fallback to
  `generated/foot.ini`; with a rendered file present it leaves it alone.

**4.2 Renamed modules** (cli)
- Files: `src/module.rs` (a `RENAMED: &[(&str, &[&str])]` table, first entry `agents` to
  `agents-common`, `opencode`), `src/cmd/update.rs`, `src/cmd/module.rs`.
- `module::enabled` maps a renamed name to its successors that exist in the checkout; `othala
  update` (after the pull) and any `module` command that writes the list write the mapped list back
  and log it. A name neither known nor renamed stays an error.
- Verify: `cargo test module update`.
- Accept: `enabled = ["agents", "zsh"]` with a checkout that has `agents-common` and `opencode`
  reads as those three after closure, and `update` rewrites `local.toml`.

**4.3 Config: the agents split** (config)
- Files: `modules/tools/agents/` (becomes `agents-common/` and `opencode/`), `modules/tools/claude/`,
  `docs/24-agents.md`, SPECS.md where it names `agents`, `othala.toml` (`cli = ">=0.13.0"`).
- As decided above; the commit rule (no `Co-Authored-By`, no "Generated with", no mention of
  Claude, Pi or AI in a commit message) goes into `AGENTS.md`; Claude Code's `attribution` already
  empties both. Remove the `rtk` mentions left in the docs.
- Verify: the config gate with a binary from 4.1 and 4.2.
- Accept: `module show agents-common`, `opencode`, `claude` list the expected links; no link target
  changes path except `AGENTS.md`'s real file.

### Wave 4b, after 4.1

**4.4 Config: theme off Hyprland** (config)
- Files: `modules/tools/{bat,btop,foot,librewolf,mpv,nvim,starship,task,tmux}/module.json` (drop
  `requires: ["theme"]`), `emit.toml` and a fallback file for `foot`, `task`, `mpv`, `bat`, SPECS.md
  (theme section).
- Fallback colours: the default preset's, rendered once and committed, so a machine without the
  theme module looks like a fresh one with it.
- Verify: the config gate; `module add foot` in a throwaway HOME with no theme writes the fallback.

### Wave 4c

**4.5 Docs, integration and release 0.13.0** (parent): cli.md (fallback, renamed modules),
plan-modules.md sections 4 and 5 trimmed to pointers, the config gate, a throwaway-HOME run of
`update` on a `local.toml` that names `agents`; release, then push config.

## Phase 5: Pi

Done in 0.14.0. Decisions taken, beyond the plan:

- Pi is `@earendil-works/pi-coding-agent` (1.5.x, Node 22.19 or later); `@mariozechner/pi-coding-agent`
  is deprecated, and the bridge and rpiv do not load on it. MCP is built in (`~/.pi/agent/mcp.json`).
- Pi rewrites `~/.pi/agent/settings.json` as it runs (`defaultModel` on `/model`, `deviceId`,
  `lastChangelogVersion`), through a symlink into the checkout. So a module may hold `merge/`, a tree
  of JSON files mirroring `home/`: `link` sets each top-level key of the module's file in the real file
  in `$HOME` and keeps every other key. The repository leaves out the keys Pi owns.
- No unrequested network traffic. Pi runs with `PI_OFFLINE=1`, `PI_SKIP_VERSION_CHECK=1` and
  `PI_TELEMETRY=0`, plus `enableInstallTelemetry: false` and `enableAnalytics: false`. It cannot then
  install its own packages, so the module installs Pi, `pi-claude-bridge` and
  `@juicesharp/rpiv-ask-user-question` in one npm recipe under `~/.local/share/pi` (Pi satisfies the
  bridge's peer dependency) and lists them in `packages` as local paths. `fd` and `ripgrep` come from
  the distribution, so Pi never downloads them. `~/.local/bin/pi` is a script in the module that sets
  the environment and runs that install, so the switches hold however Pi is started. The Claude Code
  child also gets `DISABLE_TELEMETRY=1` and `DISABLE_ERROR_REPORTING=1`; the bridge already sets
  `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`.
- No provider named futhark exists in Pi and Pi cannot disable one; nothing to list.
- Pi reads `~/.agents/skills` and `~/.pi/agent/AGENTS.md`, not `~/.claude/`.
- The bridge hands Pi's active tools to Claude and Pi runs every call, so `tool_call` hooks fire for
  bridged calls (from its source; confirmed in 5.3). A guardrail must use `tool_call`, since
  codemode scripts can call tools outside the active set.

### Wave 5a (parallel)

**5.1 Merged JSON files** (cli)
- Files: a new `src/merge.rs`, `src/cmd/link.rs`, `src/cmd/module.rs` (`show`), `src/cmd/diff.rs`,
  `src/doctor/checks.rs` (links section), `docs/cli.md`.
- `modules/<layer>/<name>/merge/<path>.json`: `link`, and so `module add` and `setup`, read the target
  `~/<path>.json` (missing is `{}`), set every top-level key of the module's file, and write it back
  when that changes anything, through the transaction with a backup. A target that is not a JSON
  object, or is a symlink, is refused with a hint. `unlink` leaves the file. `diff` shows pending
  merges; doctor warns about them under links.
- Verify: `cargo test merge link`.
- Accept: a target with `defaultModel` keeps it after `link`; a changed key in the module is written;
  a second `link` changes nothing.

**5.2 npm prefix** (cli)
- Files: `src/module.rs` (`Recipe::Npm`), `src/recipe.rs`, `src/txn/ops/recipe.rs`, `src/cmd/update.rs`,
  `src/cmd/module.rs` (`show`), `docs/cli.md`.
- An optional `prefix`, a path under `~/` with no `..`, default `~/.local`. Install, the
  already-installed check and update use it.
- Verify: `cargo test recipe npm`.
- Accept: `prefix = "~/.local/share/pi"` runs `npm install --global --prefix <home>/.local/share/pi`
  and checks `<prefix>/lib/node_modules/<name>`.

### Wave 5b, after 5.1 and 5.2

**5.3 Config: the pi module** (config)
- Files: `modules/tools/pi/`, `modules/tools/claude/home/.claude/settings.json` (`env`),
  `modules/tools/git/` (global ignore: `.pi/plans/`, `.pi/worktrees/`), `docs/25-pi.md`, SPECS.md,
  README, `othala.toml` (`cli` requirement).
- `requires: ["agents-common", "claude"]`. Packages: Node, npm, `fd`, `ripgrep`. The npm recipe and
  the wrapper above. `merge/.pi/agent/settings.json` (telemetry off, `packages`, `skills`, `theme`,
  `compaction`), `models.json` with ollama, `AGENTS.md` linked to `agents-common`'s, and a `pi`
  emitter for the theme, with a fallback.
- Verify: the config gate; in a throwaway HOME, `module add pi` with stubs, then the real install
  and `pi -p` under `strace -f -e trace=connect` with no provider, showing no connection.
- Accept: no outbound connection at start; the bridge and rpiv load; `/model` leaves the checkout
  clean.

### Wave 5c, after 5.3

**5.4 Config: the guardrails extension.** As the plan's table, rules ported from `opencode.json`.
Tests run under `node --test` from the config gate.

### Wave 5d, after 5.4 (parallel)

`lsp`, `memory`, `btw`, `simplify`, `models-discovery` and `budget`, one task each, cut when 5.4
lands.

### Wave 5e

`tasks`, then the release.

## Phase 6: SearXNG and the `web` extension

Done in 0.15.0, with the `documents` module beside it. See the config repository's
`docs/26-searxng.md` and `docs/25-pi.md` (web). Decisions taken, beyond the plan:

- Image `2026.10.30-ffa88e3ba`, pinned by digest, two weeks old when chosen. Port 8080 in the
  container (granian). The secret is `SEARXNG_SECRET`, new at each start, written by `ExecStartPre`
  to `%t/searxng.env` and read through `EnvironmentFile=`; none is committed.
- Only `settings.yml` is mounted: the entrypoint runs `chown -R` on a mounted `/etc/searxng`.
- `[Quadlet] DefaultDependencies=false`. Quadlet otherwise orders the service after
  `podman-user-wait-network-online.service`, which timed out here and held every cold start for
  up to 90 seconds.
- The proxy's `ExecStartPre` waits for `/healthz`: the container counts as started before granian
  listens, and the first connection would fail. `PartOf=searxng.socket` makes `module stop` stop
  the proxy and so the container.
- `module start` and `enable` run `systemctl --user daemon-reload` first, so a linked unit or a
  quadlet is found without a manual reload.
- Engines: startpage and mojeek are `inactive` upstream (proof-of-work captchas), so they are out;
  bing, crates.io and npm are off by default and turned on.
- `web`: `web_search`, `web_fetch` (HTML to Markdown-like text in 20000-character windows; binaries
  saved under `/tmp/pi-web-*` for the `documents` skill) and `web_render` (headless chromium, text or
  screenshot), registered only when `chromium` is on PATH. No interactive browsing.
- `documents`: one skill with a short router `SKILL.md` and a reference per format, in
  `agents-common` so Pi's existing `~/.agents/skills` link reaches it. Moving `~/.agents/skills` to
  per-skill links would have stopped `othala link` on every machine with Pi ("a link into the
  checkout (a folded stow directory)") until the old link was removed by hand. The module installs
  the tools only. python-pptx and pdfplumber are not in Arch's official repositories; the skill
  uses pandoc, LibreOffice and the raw XML instead.

Measured: cold start about 1.1 s with the image present, warm search about 1 s, 170 MB while
running, nothing while stopped.
