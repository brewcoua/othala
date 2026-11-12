# Plan: modules, portable setup, and Pi

Status: step 1 of section 8 is implemented; the rest is planned. This page records the decisions taken
so far and what is still open or unverified. It spans all three repositories; when a part lands, its contract moves to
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

Landed: the layout (`modules/<layer>/<name>/{module.json,home,emit}`), the manifest, the
`[modules] enabled` selection, `othala module` (`list`, `show`, `add`, `rm`, and the service verbs),
`link`, `sync pkg`, `theme reapply` and `doctor` acting on enabled modules only, and the migration
with `CONFIG_SCHEMA` 5. [cli.md](cli.md#modules) describes them; contract.md section 2 records the
schema. What is not implemented:

- The layout holds no `install/` directory for recipe data (keys, unit files, settings templates),
  and the modules of later phases are not there: `system/aur-helper`, `agents-common`, `opencode`,
  `claude`, `pi` and `searxng`. `tools/agents` is the whole of the former `stow/agents`.
- The manifest has no per-distribution lists beyond `arch` (`fedora` below), and `install` has the
  `pkg` kind only; the other kinds are section 3.
- `othala setup`, the picker, section 2:

  | Command | Does |
  |---|---|
  | `othala setup` | the picker, then `module add` for the selection |

- `bootstrap` is not yet the system layer only. Today it runs fifteen steps, including the
  desktop's. It becomes: base packages, the AUR helper, hardware, `system/`, services, the greeter
  and the login shell, and ends with `next: othala setup`. Installing Arch itself (from the ISO to
  the first boot) stays manual, in the config repository's `docs/00-arch-install.md`.
- `install.sh` still checks for Arch. It drops that check, needs only `git`, `curl` and
  `sha256sum`, installs `git` through the distribution's package manager, and offers
  `othala bootstrap` on Arch and `othala setup` elsewhere.
- Services: `module add` never starts a service, as planned, but it does not enable one either,
  even when the module says so. A manifest has no field for that yet.
- The Fedora recipe lists, `"fedora": [...]` beside `arch`, and the modules that need them, so the
  layer rule "`tools` runs on any supported distribution" has a second distribution to apply to
  (`Layer::runs_here` asks for Arch in every layer).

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
| Fedora | dnf | official repositories, and a project's own repository when a module declares it |
| Debian, Ubuntu | apt | later; official repositories only |

A repository other than the distribution's is one more party trusted with root, so only a
project's own, official repository is used (LibreWolf's `https://repo.librewolf.net/librewolf.repo`
on Fedora), never a third party's rebuild. A `repo` recipe adds it after printing its URL and gpg
key and asking. Before adding, othala looks for a repository with the same id or `baseurl` under
`/etc/yum.repos.d/`; if one is there, it adds nothing, so re-running never duplicates it.

### Recipes

Every recipe in a module's `install` list that applies on this platform runs, in list order. `pkg`
applies when it has a list for this distribution; every other kind applies everywhere unless it
names `distros`. So `nvim` installs neovim with dnf, then its language servers with npm and
lua-language-server from a release, on Fedora only, while Arch gets all of them from `pkg`.

| Kind | Example | Verified by |
|---|---|---|
| `repo` | LibreWolf's repository on Fedora | dnf, with the repository's gpg key |
| `pkg` | neovim | the package manager |
| `aur` | an AUR-only package on Arch | paru and the PKGBUILD |
| `npm` | pyright, into `~/.local` | the registry's integrity hashes |
| `git` | zsh-completions, a shallow clone | the https origin |
| `release` | a binary or archive from its publisher | a signature or checksum, see below |

Nothing is pinned in the module: `othala update` installs the publisher's latest version, so a new
upstream version needs no commit to the config repository.

There is no recipe that runs an upstream install script. If a module ever has no other way, the kind
is added then.

A `release` resolves its version from a URL whose body is the version (Claude Code's `stable`) or
from GitHub's latest release (`{"github": "owner/repo"}`). It downloads one file, a binary or a
`.tar.gz`, `.tar.xz` or `.zip` archive, and places it under a directory per version. `verify` says
where the sha256 comes from, in order of preference:

1. `manifest`: a manifest with a detached gpg signature, checked against a fingerprint pinned in
   the module, that lists the sha256;
2. `checksums`: a checksum file published with the release (`SHA256SUMS`, or `<asset>.sha256`);
3. for a GitHub release, the `digest` GitHub records for each asset, when the release has one;
4. nothing: othala prints that the download is unverified and installs it.

A module that declares `manifest` or `checksums` expects a sha256. When the manifest, its
signature or the checksum file cannot be downloaded, or does not list the asset, othala stops and
asks whether to install anyway; the default is no, `--yes` does not answer it, and without a
terminal it refuses. Evidence of tampering always refuses: a signature that is bad or made by
another key, or a sha256 that differs from the download.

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
`~/.local/state/othala/generated/`. The `theme` module exists in the tools layer, and `theme reapply`
renders only the emitters of enabled modules (cli.md, Modules). What remains is making the laptop get
the same palette. Matching colours to the wallpaper
needs matugen; without it, a preset that matches its wallpaper is refused. Each emitting module also
ships a static fallback colour file, used when `theme` is not enabled, so an include never points at
nothing.

## 5. Coding agents

`tools/agents` (formerly `stow/agents`) splits into four modules:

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

1. Done: module manifests, `othala module` and its alias, `link` and `sync pkg` per module, the
   migration, schema 5. Arch only. See [cli.md](cli.md#modules).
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
