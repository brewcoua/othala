# Plan: modules, portable setup, and Pi

Status: planned, nothing implemented. This page records the decisions taken so far and what is still
open or unverified. It spans all three repositories; when a part lands, its contract moves to
[cli.md](cli.md), [contract.md](contract.md) or the config repository's SPECS.md, and the part is
removed from here.

Goals:

1. Use part of othala on a machine othala did not provision, for example a Fedora laptop running
   KDE that only wants the zsh, nvim and agent configuration.
2. Install only what a selected piece of configuration needs: the opencode config brings opencode,
   the nvim config brings neovim.
3. A full Pi configuration, with our own extensions and skills, on Claude (through Claude Code),
   Codex, Gemini and ollama.

## 1. Modules

A module is the unit a user selects. It owns its packages, its dotfiles, its emitters, its install
recipes and its services. Today these are separate and unrelated: every directory in `stow/` is
linked, every set in `packages/` is installed, and `dev.json` installs opencode, claude-code and the
LSP servers whether or not `stow/agents` or `stow/nvim` is linked.

### Layout

One self-contained directory per module, grouped by layer, in the config repository:

```text
config/modules/
├── system/    base  aur-helper  hardware  greeter  snapper     # Arch only
├── desktop/   hyprland  shell                                  # Arch + Hyprland
└── tools/     zsh starship tmux git nvim bat yazi librewolf theme
               agents-common opencode claude pi searxng          # any supported distro
    └── <name>/
        ├── module.json
        ├── home/       # linked into $HOME, the current stow semantics
        ├── emit/       # emitters, rendered only while the module is enabled
        └── install/    # recipe data: keys, unit files, settings templates
```

The layer is a directory, not a field, and decides the platforms a module can run on. The module's
name is its id across layers: `othala module add nvim`, not `tools/nvim`. Two modules with the same
name in different layers are an error. `stow/`, `emit/` and `packages/*.json` are folded into
modules; `packages/hardware.json` moves into `system/hardware`.

The `shell` module points at the shell repository; the shell checkout and its profiles stay as they
are (contract.md section 3).

### Manifest

```json
{
  "label": "Text editor",
  "description": "Neovim with LSP and treesitter, themed by othala.",
  "requires": ["theme"],
  "install": [
    { "kind": "pkg", "arch": ["neovim", "ripgrep"], "fedora": ["neovim", "ripgrep"] }
  ],
  "emit": ["nvim"],
  "service": null
}
```

- `label` is a few words, shown next to the name in the picker.
- `description` is shown by `othala module show` and in the confirmation summary.
- `requires` names other modules. Selecting a module selects what it requires.
- `install` is tried in order; see section 3.
- `service` names a user unit the module ships; see section 1.3.

The selection is stored in `local.toml`:

```toml
[modules]
enabled = ["zsh", "nvim", "theme", "agents-common", "pi"]
```

### Commands

`othala module`, with the alias `mod` (so `oth mod add nvim`):

| Command | Does |
|---|---|
| `othala module list [--json]` | every module, by layer, with its label; `*` marks enabled ones, and modules this platform cannot run are listed as such |
| `othala module show <name>` | description, requirements, what would be installed and how, which files would be linked |
| `othala module add <name>…` | enable, install, link, emit, in one transaction per module |
| `othala module rm <name>…` | unlink and disable; packages stay installed |
| `othala module start\|stop\|status <name>` | the module's user service, through `systemctl --user` |
| `othala module enable\|disable <name>` | start the service at login, or not |
| `othala setup` | the picker (section 2), then `module add` for the selection |

Existing commands act on enabled modules only: `link`, `sync pkg`, `theme reapply`, `update`,
`doctor`.

`bootstrap` becomes the system layer only: base packages, the AUR helper, hardware, `system/`,
services, the greeter and the login shell. It ends with `next: othala setup`. Installing Arch itself
(from the ISO to the first boot) stays manual, in the config repository's `docs/00-arch-install.md`.

`install.sh` drops its Arch check, needs only `git`, `curl` and `sha256sum`, installs `git` through
the distribution's package manager, and offers `othala bootstrap` on Arch and `othala setup`
elsewhere.

### Services

A module with `service` gets the `start`, `stop`, `status`, `enable` and `disable` commands above.
othala never starts a service from `module add`; it enables it only when the module says so.

### Migration

The first `othala update` on an existing machine writes `[modules] enabled` as every module whose
files are linked now, so nothing is unlinked. `CONFIG_SCHEMA` goes from 4 to 5, and contract.md
section 2 records it.

## 2. The picker

`inquire::MultiSelect`, already a dependency: scrolling, filtering by typing, space to toggle,
enabled modules preselected. inquire renders each option through its `Display`, so a row is the name
and the dimmed label in an aligned column:

```text
  [x] zsh          Shell
  [x] nvim         Text editor
  [ ] opencode     Coding agent
> [x] pi           Coding agent
```

After the selection, a summary before anything changes:

```text
pi        install  npm: @earendil-works/pi-coding-agent@<version>
          link     ~/.pi/agent/…
requires  agents-common, claude
claude    install  release: claude <version>, gpg-verified manifest
```

Modules a platform cannot run are not offered.

## 3. Installing

### Distributions

| Distribution | Backend | Sources |
|---|---|---|
| Arch | pacman, paru | official repositories and the AUR |
| Fedora | dnf | official repositories only |
| Debian, Ubuntu | apt | later; official repositories only |

Third-party repositories are not used: each is one more party trusted with root.

### Recipes

A module's `install` list is tried in order, and the first recipe that applies on this platform is
used.

| Kind | Example | Verified by |
|---|---|---|
| `pkg` | neovim | the package manager |
| `aur` | an AUR-only package on Arch | paru and the PKGBUILD |
| `npm`, `cargo` | pi | the registry, at a pinned version |
| `release` | a release binary placed under `~/.local` | a signature or checksum, see below |

There is no recipe that runs an upstream install script. If a module ever has no other way, the kind
is added then.

`release` takes a `verify` block. In order of preference:

1. a gpg or minisign signature, checked against a fingerprint pinned in the module;
2. a sha256 read from a signed manifest;
3. a sha256 pinned in the module;
4. none, which needs `--yes` and prints a warning.

gpg runs with a temporary `GNUPGHOME`, so the user's keyring is never touched. Before anything is
downloaded, othala prints the origin, the version, the verification method and the fingerprint, and
after the check its result.

Claude Code is the first `release` module, on Arch and Fedora alike: Anthropic signs `manifest.json`
for releases from 2.1.89 onward (fingerprint in the official installation docs) and the manifest
holds each platform's sha256. `othala update` updates it through the same recipe, so the module sets
`DISABLE_AUTOUPDATER=1` in Claude Code's `settings.json`; Claude Code's own updater would replace the
binary without the check.

### Protecting rc files

Installers append to shell rc files, and here those files are links into the config checkout, so a
write lands in the repository. Every non-`pkg` recipe runs inside a `GuardFiles` operation:

1. Before: record the bytes and hash of `~/.zshrc`, `~/.zshenv`, `~/.bashrc`, `~/.profile`,
   `~/.bash_profile` and `~/.config/fish/`, following links to their real files.
2. Run the recipe, with the opt-out flags it declares (`--no-modify-path`, `PROFILE=/dev/null`,
   `SHELL=/bin/sh`).
3. After: restore the recorded bytes, and log what the installer tried to add, so a needed line can
   go into the module's own zsh fragment.

### Interruption and recovery

The guard and the recipe's install prefix (for example `~/.local/share/claude`) are journalled
before the recipe runs.

- Ctrl+C: the transaction rolls back. The rc files are restored and the prefix removed.
- Killed: the next othala command finds the unfinished transaction and offers to roll it back, as
  every transaction already does (cli.md, Transactions). `othala doctor` reports it.
- `othala heal` rolls back every unfinished transaction, for a machine where nothing can prompt.

## 4. The theme off Hyprland

`nvim`, `foot`, `starship`, `tmux` and `bat` read colour files the theme engine generates under
`~/.local/state/othala/generated/`. `theme` becomes a module in the tools layer, so the laptop gets
the same palette. It renders only the emitters of enabled modules. Matching colours to the wallpaper
needs matugen; without it, a preset that matches its wallpaper is refused. Each emitting module also
ships a static fallback colour file, used when `theme` is not enabled, so an include never points at
nothing.

## 5. Coding agents

`stow/agents` splits into four modules:

| Module | Holds |
|---|---|
| `agents-common` | `AGENTS.md`, the shared skills (grill, handoff, docs-writing, terse-output), the commit rules |
| `opencode` | the current opencode configuration |
| `claude` | Claude Code's settings, subagents, the signed `release` recipe |
| `pi` | section 6 |

The three tool modules require `agents-common`. Every tool lists the futhark gateway as a disabled
provider, kept for when it comes back; none uses it by default.

Cleanup in the same move:

- Remove the `honey@greenpt` and `caveman@caveman` plugins and their marketplaces from Claude Code's
  `settings.json`. Our own skills replace them.
- Remove the `rtk` lines from the config repository's `docs/24-agents.md`; the hook itself is already
  gone from `settings.json`.
- Keep or drop `rust-analyzer-lsp` and `lua-lsp`: open. They start the language servers on PATH and
  send nothing new off the machine. Note that rust-analyzer runs `build.rs` and proc macros when it
  opens a project, so opening an untrusted repository runs its code.

Commit rule, for every agent: no attribution. No `Co-Authored-By`, no "Generated with", no mention of
Claude, Pi or AI in a commit message. It is written in `AGENTS.md`, set in Claude Code's
`attribution`, and enforced by the Pi guardrails extension, which refuses such a `git commit`.

## 6. Pi

Configuration lives in `modules/tools/pi/home/.pi/agent/`: `settings.json`, `models.json`,
`AGENTS.md` (a link to `agents-common`'s), `skills/`, `prompts/`, `themes/`, `extensions/`.

### Built into Pi

From Pi's documentation: context compaction (automatic and `/compact`, configured under
`compaction`), pasting images (`ctrl+v`), usage and cost in the footer and `/session`, and MCP
(`.pi/mcp.json`, `pi.registerMcpServer()`). Absent by design: subagents, plan mode, permissions, a
todo list, an ask-the-user tool, web access and LSP.

### Providers

| Provider | How |
|---|---|
| Claude | [pi-claude-bridge](https://github.com/elidickinson/pi-claude-bridge) (MIT) runs Claude through the Agent SDK inside the real `claude` binary; requires the `claude` module and `claude auth login` |
| Codex, Gemini | Pi's own `/login` |
| ollama | `models.json`, `openai-completions` at `http://localhost:11434/v1` |

Through the bridge, Pi executes the tools, and the bridge's README says permissions belong on the Pi
side, so our guardrails apply. Images reach Claude, compaction works, and usage is recorded in Pi's
messages. Hooks in `~/.claude/settings.json` also fire inside bridge turns, so that file stays lean.
The bridge's `strictMcpConfig` stays on: it stops the Claude child from loading Claude Code's own MCP
servers; ours are Pi's, and reach every provider.

### Third-party packages

Pinned in `settings.json` (`"packages": ["npm:<name>@<version>"]`) and installed by the module:

- `pi-claude-bridge`
- `@juicesharp/rpiv-ask-user-question`: the question UI; no network, MIT. Replaceable later.

Considered and not used: billion-context (proxies all model traffic, polls for updates every three
minutes; Pi already compacts), context-mode (Elastic-2.0, runs code on the host), openwiki (telemetry
on by default), browser-loop (needs Kernel's cloud), pi-pretty (patches non-public Pi API), vision
(Pi already pastes images), pi-usage (reads undocumented endpoints with `auth.json` credentials,
which do not hold the bridge's login), plannotator (browser UI, a release check with no opt-out).

### Our extensions

| Extension | Does | Ideas from |
|---|---|---|
| `guardrails` | allow, ask, deny rules for bash, paths and tools, ported from `opencode.json`; refuses unparseable bash; hides denied tools; caps large tool output; the commit rule; confines a task's edits to its `files` | pi-permission-system, cc-safety-net |
| `lsp` | diagnostics after edits, from language servers on PATH only | pi-lens |
| `memory` | markdown memory, written before compaction; no LLM call on exit | pi-memory |
| `web` | `web_search` against the local SearXNG, `web_fetch` to markdown; registered only when the `searxng` module is enabled | pi-web-access |
| `btw` | a side session while the main one runs | pi-btw |
| `simplify` | the simplicity skill plus a `/simplify` command over `git diff` | ponytail, pi-simplify |
| `tasks` | plan, review and the task scheduler below | pi-subagents, gentle-pi, rpiv-todo |
| `models-discovery`, `budget` | ports of the opencode plugins | |

A `pi` emitter writes a Pi theme from the othala palette into `themes/`.

### Workflow

```text
request
  1 PLAN      plan-tier model, read-only (guardrails refuse edits)
              read-only scouts on the small tier, in parallel
              questions through ask_user_question
              writes .pi/plans/<slug>.md
  2 REVIEW    the user comments, the agent revises, until approved
  3 COMPILE   the plan becomes .pi/plans/<slug>.json, the task tree
  4 EXECUTE   ready = tasks whose deps are done
              batch = ready tasks with disjoint files, up to maxConcurrent
              each: a child pi process on its tier's model, in its own worktree,
                    fresh context with only the task; edits, runs verify, commits there
  5 CHECK     the parent reads the diff and the verify output
              pass: step 6
              fail: back to the child with notes; after two failures to the large tier, then the user
  6 LAND      the parent cherry-picks onto the current branch, one task at a time,
              then removes the worktree and its branch
  7 FINISH    the full test suite, a summary, the plan marked done
```

A task:

```json
{ "id": "3.1", "parent": "3", "title": "dnf backend", "deps": ["2"],
  "files": ["src/pkg.rs"], "tier": "small",
  "verify": "cargo test pkg::", "accept": "dnf installs the listed packages",
  "status": "pending" }
```

`status` is one of `pending`, `running`, `review`, `done`, `failed`.

- Tiers are named in `settings.json`, for example `plan` Opus, `large` Sonnet, `small` Haiku, all
  through the bridge, or ollama models. A `large` task may split itself into `small` subtasks, two
  levels deep at most.
- `files` is enforced: the land step refuses a diff that touches anything else.
- Worktrees live in `.pi/worktrees/<task>`. Their branches exist only because git needs one per
  worktree, and are deleted once the task lands; the commits end up on the current branch. Disjoint
  `files` mean the cherry-picks do not conflict.
- Build caches: Go, pnpm and uv share theirs across worktrees. Cargo keeps `target/` per worktree,
  so the Rust modules set `RUSTC_WRAPPER=sccache`; a shared `CARGO_TARGET_DIR` would serialise the
  builds on Cargo's lock.
- The task file is the state. After an interruption, `running` tasks go back to `pending`, and their
  worktrees are shown to the user, never deleted unasked.
- A small change skips steps 3 to 6: plan, approve, done in one session.
- The children are our own runner, `pi` processes the parent starts and reads.

`.pi/plans/` and `.pi/worktrees/` are in the `git` module's global ignore
(`~/.config/git/ignore`), so no project's `.gitignore` changes.

### Reviewing a plan

In the terminal. The plan opens in `$EDITOR`. A comment is a line starting with `>>` under the text
it is about; in nvim, a visual-mode mapping wraps the selected lines as a quote with a comment under
them. On save, the extension sends each comment with the lines it quotes. An in-Pi view (`j`/`k`,
`v` to select, `c` to comment, `a` to approve) comes later, if leaving Pi gets in the way.

## 7. SearXNG

`modules/tools/searxng`, a Podman quadlet run as a systemd user service. Podman is in the official
repositories of Arch and Fedora, so the module behaves the same on both.

- Image `docker.io/searxng/searxng`, pinned by digest.
- Bound to `127.0.0.1` only. Limiter and Valkey off: one local user.
- `settings.yml` in the module: `use_default_settings: true`, the engines kept under
  `engines: keep_only`, and `search.formats: [html, json]`, since the agent reads JSON.

It starts when used and stops when idle, through socket activation, so no client tracks it and any
number of Pi sessions can share it:

```text
searxng.socket          ListenStream=127.0.0.1:8888, always on
searxng-proxy.service   systemd-socket-proxyd --exit-idle-time=15min 127.0.0.1:8889
                        Requires= and After=searxng.service
searxng.service         the container on 127.0.0.1:8889, StopWhenUnneeded=yes
```

The first search after an idle stop waits for the container to start, so the `web` extension's
timeout covers it. `othala module stop searxng` stops the socket too.

## 8. Order of work

1. Module manifests, `othala module` and its alias, `link` and `sync pkg` per module, the
   migration, schema 5. Arch only.
2. Split `bootstrap` from `setup`; `install.sh` on any distribution; the dnf backend; `release`
   recipes with verification, `GuardFiles`, `othala heal`.
3. The picker and `othala setup`.
4. The agents split and cleanup; the `theme` module off Hyprland.
5. Pi: configuration, bridge, guardrails, then the other extensions, `tasks` last.
6. SearXNG and the `web` extension.

## 9. Open and unverified

- inquire's `MultiSelect` has no hook for the focused option, so the label column replaces a
  description pane. Not checked against the 0.9 source.
- Whether pi-claude-bridge passes tools registered by extensions, such as MCP tools, to Claude, and
  whether Pi's `tool_call` hooks fire for bridged calls. The source suggests both; test before
  relying on the guardrails.
- Whether Pi reads `~/.claude/skills`. If not, `agents-common` links the skills into Pi's `skills/`
  too.
- Pi's headless or RPC flags for the child runner.
- SearXNG's memory use at idle and its cold start time.
- Whether SearXNG is packaged for Fedora; the container makes it irrelevant for now.
- The Agent SDK billing change Anthropic announced and reportedly withdrew; today bridge usage counts
  against the Claude subscription.
- Keep or drop the two LSP plugins in Claude Code.
