# agents

Rules, skills, subagents, prompts and Pi extensions for the coding agents othala installs: Claude
Code, Codex, Pi, Mistral Vibe, Antigravity and OpenCode, orchestrated by [Paseo](https://paseo.sh).

```text
AGENTS.md              # the working rules, shared by every harness
skills/                # one directory per skill, shared; docs/skills.md lists them
claude/CLAUDE.md       # imports AGENTS.md, then Claude Code's harness notes
claude/agents/         # Claude Code subagents: review, implement, precedent, verify-claims
claude/commands/       # Claude Code commands: /simplify, /writing-skills
codex/agents/          # Codex subagents, the same four, written for GPT models
pi/APPEND_SYSTEM.md    # Pi's harness notes
pi/extensions/         # guardrails (auto mode) and failover (provider switching)
pi/prompts/            # Pi prompt templates: /simplify, /writing-skills
vibe/agents/           # Vibe's main agent (its harness notes) and the four subagents
antigravity/GEMINI.md  # Antigravity's harness notes
opencode/OPENCODE.md   # OpenCode's harness notes
docs/              # skills.md, harnesses.md
```

[othala config](https://github.com/brewcoua/othala/tree/master/config) clones this repository to
`~/.local/share/othala/agents`. Its `agents` module links each skill into `~/.agents/skills/<id>`,
and each harness module links what that harness reads:

| Here | Linked to |
|---|---|
| `skills/<id>/` | `~/.agents/skills/<id>` (Codex, Pi, Vibe, OpenCode), `~/.claude/skills/<id>` |
| `AGENTS.md` | `~/.codex/AGENTS.md`, `~/.pi/agent/AGENTS.md`, `~/.gemini/AGENTS.md`, `~/.vibe/AGENTS.md`, `~/.config/opencode/AGENTS.md` |
| `claude/CLAUDE.md` | `~/.claude/CLAUDE.md` |
| `skills/` | `~/.gemini/config/skills` |
| `claude/agents/`, `claude/commands/` | `~/.claude/agents`, `~/.claude/commands` |
| `codex/agents/` | `~/.codex/agents` |
| `pi/APPEND_SYSTEM.md`, `pi/prompts/` | `~/.pi/agent/APPEND_SYSTEM.md`, `~/.pi/agent/prompts` |
| `vibe/agents/` | `~/.vibe/agents` |
| `antigravity/GEMINI.md` | `~/.gemini/GEMINI.md` |
| `opencode/OPENCODE.md` | `~/.config/opencode/OPENCODE.md` |
| `pi/extensions/<name>/` | `~/.pi/agent/extensions/<name>`, where Pi finds extensions |

Codex's harness notes are not here but in its settings (`developer_instructions`): it reads one
`AGENTS.md` and nothing beside it. Each harness's settings are not here: the config modules merge them into the harness's own settings
file, which the harness also writes. [`docs/harnesses.md`](docs/harnesses.md) says what each one is
set to and why.

```bash
node --test pi/extensions/*/*.test.ts
```
