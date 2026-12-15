# Agents

Six coding-agent harnesses, each in its own opt-in module, and Paseo to run them side by side:

| Module | Harness | Models | Install |
|---|---|---|---|
| `claude` | Claude Code | Claude (Opus 5.5, 1M) | Anthropic's signed release |
| `codex` | Codex CLI | GPT (GPT-6.2-Sol) | GitHub release, digest checked |
| `pi` | Pi | GitHub Copilot, OpenCode Go, Ollama | GitHub release, digest checked |
| `vibe` | Mistral Vibe | Mistral (Medium 3.5) | `uv tool install mistral-vibe` |
| `antigravity` | Antigravity CLI (`agy`) | Gemini | the updater's manifest, sha512 checked |
| `opencode` | OpenCode | OpenCode free models | Arch `extra` (`opencode`) |
| `paseo` | Paseo | runs the six above | GitHub release, digest checked |

Each requires `agents`, the shared base. The rest comes from the
[agents repository](https://github.com/brewcoua/agents): the working rules (`AGENTS.md`) and the
skills, which every harness shares, and what each harness has on its own: harness notes loaded
beside the rules, subagents, commands or prompts, Pi's extensions
([`harnesses.md`](https://github.com/brewcoua/agents/blob/master/docs/harnesses.md#what-each-harness-adds)).
Each module links what its harness reads. Each harness rewrites its own settings file, so the settings are never linked: a module's
`merge/` sets its keys in the file and leaves the harness's own keys alone (see
[Merged files](https://github.com/brewcoua/othala/blob/master/docs/cli.md#modules) in the CLI
specification). A key changed by hand is asked about at the next `othala link`.

Three choices run through every harness:

- **Compaction at 300k tokens.** Past that, a long session gets expensive and returns less. Claude:
  `autoCompactWindow`. Codex: `model_auto_compact_token_limit`. Pi: `compaction.modelOverrides`,
  a reserve of the window minus 300k per model. Vibe: `auto_compact_threshold`, at 200k for
  Medium 3.5's 256k window. Antigravity has no
  setting; `/compact` by hand. OpenCode enables auto compaction (`keep.tokens: 15000`).
- **An auto mode that asks only when it should.** Claude's `auto` mode and its classifier; Codex's
  `auto_review` reviewer; Pi's `guardrails` extension, written for it in the agents repository;
  Antigravity's `auto` mode in its terminal sandbox; Vibe's `smart-approve` policy; OpenCode's
  `permissions` ruleset. Every harness refuses the same things: force-pushes and
  history rewrites, `sudo`, branches other than master, and a commit message that names an
  assistant (the commit rule in `AGENTS.md`).
- **Code mode where it is built in.** Pi's `codemode` tool, which lets the model call tools from a
  script instead of one call at a time, is on. Codex's is experimental and stays off.

## The shared base

The `agents` module clones the agents repository to `~/.local/share/othala/agents` (`othala update`
fast-forwards it), links each skill to `~/.agents/skills/<name>`, and installs the command-line
tools agents call (`ast-grep`, `difftastic`, `ruff`, `uv`…). Codex, Pi, Vibe and OpenCode read
`~/.agents/skills`, Claude Code `~/.claude/skills` and Antigravity `~/.gemini/config/skills`.
Each of the three modules links its directory with one glob, `"<dir>/*": "skills/*"`, which gives
one link per skill directory of the clone
([glob links](https://github.com/brewcoua/othala/blob/master/docs/cli.md#the-linker)). The
directories stay real, so a skill installed there by hand, Claude Code's `synced/` or the Paseo
daemon's `paseo-*` stays beside the linked ones. To add a skill, add its directory to the agents
repository: the next `othala link` links it everywhere, and a skill deleted from the repository
loses its links.

The harness modules each name the same clone in a `git` recipe with their own links; it is cloned
once.

**Documents.** The `documents` skill tells an agent which tool to use for a file that is not text
([`skills.md`](https://github.com/brewcoua/agents/blob/master/docs/skills.md#documents)). The tools
come with the opt-in `documents` module.

## Claude Code

The `release` recipe downloads Anthropic's own build and checks its
sha256 against a manifest Anthropic signs; the module pins the signing key's fingerprint, and gpg
verifies in a temporary keyring. `othala update` installs the latest and removes the previous one.

```
~/.claude/CLAUDE.md  -> claude/CLAUDE.md   imports AGENTS.md, then Claude's harness notes
~/.claude/skills/<name>  -> skills/<name>, one link per skill (glob)
~/.claude/agents     -> claude/agents/     review (Opus), implement and verify-claims (Sonnet), precedent (Haiku)
~/.claude/commands   -> claude/commands/   /simplify, /writing-skills
```

`merge/.claude/settings.json` sets `model: "opus"` (Opus 5.5 with its 1M window), `effortLevel:
"high"`, `autoCompactWindow: 300000`, empty commit and PR `attribution`, `permissions.defaultMode:
"auto"` with a deny list, and `autoMode` rules that add this machine's habits to Claude's defaults
(`"$defaults"`): commits and pushes to master are expected, `othala link` and package installs are
asked, history rewrites and other branches are refused. Claude honours `defaultMode: "auto"` only
in `~/.claude/settings.json`, which is the file merged.

## Codex

The release is `codex-package-<target>.tar.gz` from `openai/codex`, checked against the digest
GitHub records; `~/.local/bin/codex` points at `bin/codex` inside, beside `bin/codex-code-mode-host`.
`~/.codex/AGENTS.md` links the rules and `~/.codex/agents` the subagents (`review` on
GPT-6.2-Astra, `implement` and `verify-claims` on Sol, `precedent` on Luna).

`merge/.codex/config.toml`: `gpt-6.2-sol` at `high` effort, compaction at 300000 (its window is
500k), `approval_policy = "on-request"` in the `workspace-write` sandbox, and
`approvals_reviewer = "auto_review"` with an `[auto_review] policy` in the same terms as the other
harnesses. `developer_instructions` holds Codex's harness notes: Codex reads one `AGENTS.md`, so
they cannot sit in a file beside it. `features.code_mode` stays off.

## Pi

Pi replaces OpenCode: one harness for GitHub Copilot, OpenCode Go and Ollama. The release is
`pi-linux-<arch>.tar.gz` from `earendil-works/pi`; `~/.local/bin/pi` points at `pi/pi` inside.

```
~/.pi/agent/AGENTS.md              -> AGENTS.md
~/.pi/agent/APPEND_SYSTEM.md       -> pi/APPEND_SYSTEM.md   Pi's harness notes
~/.pi/agent/prompts                -> pi/prompts/        /simplify, /writing-skills
~/.pi/agent/extensions/guardrails  -> pi/extensions/guardrails/
~/.pi/agent/extensions/failover    -> pi/extensions/failover/
```

The merged files under `~/.pi/agent/`:

- `settings.json`: Copilot's GPT-6 Luna at start, the models `Ctrl+P` cycles through, code
  mode (`"defaultTools": ["+codemode"]`), and a compaction reserve per model so each compacts at
  300k tokens.
- `models.json`: the Ollama provider at `http://localhost:11434/v1` with the models pulled here.
  They are `:cloud` models, which ollama.com serves: not private, not offline.
- `guardrails.json`: Pi has no auto mode. The `guardrails` extension is one: rules first (deny
  lists, read before edit, the commit rule, a read-only fast path), then a decision model
  (Copilot's `gpt-6-luna-decisions`, OpenCode's `jev-1.13`) for what the rules leave open, then the
  user. Its [README](https://github.com/brewcoua/agents/blob/master/pi/extensions/guardrails/README.md)
  has the details.
- `failover.json`: chains of equivalent models on different providers. When a run stops on a usage
  limit, the `failover` extension switches to the next model of the chain and continues the
  session ([README](https://github.com/brewcoua/agents/blob/master/pi/extensions/failover/README.md)).

Sign in once with `/login` for GitHub Copilot and OpenCode Go.

## Mistral Vibe

A `uv` recipe installs `mistral-vibe` with Python 3.14 into `~/.local/share/uv/tools`; `vibe` and
`vibe-acp` land in `~/.local/bin`, and `othala update` runs `uv tool upgrade`.
`~/.vibe/AGENTS.md` links the rules and `~/.vibe/agents` Vibe's agents: `othala`, the main agent,
which adds the harness notes to Vibe's own prompt, and the four subagents.
`merge/.vibe/config.toml`: `mistral-medium-latest` (Medium 3.5, the model this account offers),
`othala` as the default agent, the `smart-approve` policy (a classifier, still behind
`smart_approve_available`), compaction at 200000 (its window is 256k),
`outside_workdir = "ask"`, telemetry off, and a `[tools.bash]` deny list. A 1M model added later
can take 300000 as its own `auto_compact_threshold` in its `[[models]]` entry.

## Antigravity

No GitHub release: the CLI's updater publishes a manifest per platform with the version, the
download and its sha512. The `release` recipe reads it (`{"manifest": …}`) and checks the sha512,
which comes unsigned from the same host, so it catches a broken download rather than a malicious
one; othala says so when it installs. `~/.local/bin/agy` points at the `antigravity` binary.

`~/.gemini/AGENTS.md` links the rules, `~/.gemini/GEMINI.md` the harness notes (Antigravity loads
both) and `~/.gemini/config/skills/<name>` each skill.
`merge/.gemini/antigravity-cli/settings.json`: `agentMode: "auto"` with `enableTerminalSandbox`
(auto mode needs the sandbox), no access outside the workspace, and `permissions` deny and ask lists.
The model is the one picked with `/model`; the file stores its label, so it is not set here.
Paseo's Antigravity profiles start it on `gemini-4-hydrogen` in its `auto` mode, not Paseo's
default of full access.

## OpenCode

Installed from Arch's `extra` repository (`opencode`), solely to use OpenCode's built-in free
models under Paseo without configuring any other provider or paid API key.

```
~/.config/opencode/AGENTS.md    -> AGENTS.md
~/.config/opencode/OPENCODE.md  -> opencode/OPENCODE.md   OpenCode's harness notes
```

Skills are read directly from `~/.agents/skills`. `merge/.config/opencode/opencode.json` sets
`autoupdate: false` (pacman manages upgrades), `enabled_providers: ["opencode"]` so only OpenCode's
own provider is loaded, `instructions` pointing at `~/.config/opencode/OPENCODE.md`, auto compaction
(`keep.tokens: 15000`), and the shared `permissions` deny/ask rules. Because the free model lineup
rotates, `model` is left unset in both `opencode.json` and Paseo's `explore · opencode` profile:
pick a live free model with `/models` or Paseo's `list_models`.

## Paseo

Paseo runs agents from every harness in one place, and lets one agent start others on any provider:
an Opus orchestrator hands an implementation to Codex and a review to Pi. The release is the
desktop app's `Paseo-<version>-x64.tar.gz` (x86_64 only), which bundles the `paseo` CLI and daemon:

```
~/.local/bin/paseo           -> resources/bin/paseo in the release
~/.local/bin/paseo-desktop   -> Paseo, the desktop app
~/.local/share/icons/hicolor/512x512/apps/paseo.png

modules/tools/paseo/home/
├── .config/systemd/user/paseo.service      # paseo daemon run, through zsh for PATH
└── .local/share/applications/paseo.desktop
```

`module add paseo` enables `paseo.service`, which runs the daemon in the graphical session on
`127.0.0.1:6767`. After `othala update` installs a new release, `systemctl --user restart paseo`
moves the daemon to it.

`merge/.paseo/config.json` enables the MCP server, sets each harness as a provider (Vibe over ACP
with `vibe-acp`, Antigravity through Paseo's plugin, OpenCode as a native provider), and defines the agent profiles.
There is one profile per role and provider, named `<role> · <provider>`: `orchestrate`,
`implement`, `review`, `explore` and `local`. Each role lists its providers in order of
preference. The `dispatch` skill tells an agent to pick a role, check `paseo usage`, and take the
first profile whose provider has quota left. When a provider runs out mid-task, it hands the work
to the next profile with `paseo-handoff`. Pi sessions move along their own chain without a new
agent. The profiles are one array: a profile added in the app is replaced at the next
`othala link`, after the hand-edit question. To keep one, add it to the module.

The daemon installs its own `paseo-*` skills into `~/.agents/skills`, `~/.claude/skills` and
`~/.gemini/config/skills`, and keeps them at its version. The merged config sets
`agents.skills.selection` to `paseo`, `paseo-advisor`, `paseo-committee`, `paseo-handoff` and
`paseo-help`. `paseo-plugin` is left out, because the agents repository keeps its own copy, made
user-invoked, and links it like any other skill. Paseo's settings screen therefore reports
`paseo-plugin` as drift. Confirming the removal there deletes the links, and the next
`othala link` puts them back. Plugins are
installed from the app or with `paseo plugin add`; none is declared here.

```sh
othala module status paseo          # systemctl --user status paseo.service
paseo daemon status
journalctl --user -u paseo
```

## Removed: OpenChamber

The `agents` module no longer installs OpenChamber; Paseo replaces the web UI (OpenCode itself
returned as the opt-in `opencode` module for its free models). `othala update` removes
`~/.local/bin/openchamber` and the `openchamber.service` file. Neither the unit's state nor what
was installed goes away by itself:

```sh
systemctl --user disable --now openchamber.service
rm -rf ~/.local/share/openchamber
sudo pacman -Rns pnpm                # if nothing else needs pnpm
```

A Paseo installed from the AUR (`paseo-bin`) ships its own `paseo.service` in
`/usr/lib/systemd/user`; the module's unit in `~/.config/systemd/user` takes precedence. Remove the
package once the module's release is installed.

## Removed modules

`agents-common` became part of `claude`; `othala update` rewrites a `local.toml` that names it.
`pi` and `opencode` are modules again: a `local.toml` that still names either enables it instead of
renaming or dropping it.
