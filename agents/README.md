# agents

Rules, skills, subagents, prompts and Pi extensions for the coding agents othala installs: Claude
Code, Codex, Pi, Mistral Vibe and Antigravity, orchestrated by [Paseo](https://paseo.sh).

```text
AGENTS.md          # the working rules, shared by every harness
skills/            # one directory per skill, shared; docs/skills.md lists them
claude/agents/     # Claude Code subagents: review, implement, precedent, verify-claims
claude/commands/   # Claude Code commands: /simplify, /writing-skills
pi/extensions/     # guardrails (auto mode) and failover (provider switching)
pi/prompts/        # Pi prompt templates: /simplify, /writing-skills
docs/              # skills.md, harnesses.md
```

[othala config](https://github.com/brewcoua/othala/tree/master/config) clones this repository to
`~/.local/share/othala/agents`. Its `agents` module links each skill into `~/.agents/skills/<id>`,
and each harness module links what that harness reads:

| Here | Linked to |
|---|---|
| `skills/<id>/` | `~/.agents/skills/<id>` (Codex, Pi, Vibe), `~/.claude/skills/<id>` |
| `AGENTS.md` | `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.pi/agent/AGENTS.md`, `~/.gemini/AGENTS.md` |
| `skills/` | `~/.gemini/config/skills` |
| `claude/agents/`, `claude/commands/` | `~/.claude/agents`, `~/.claude/commands` |
| `pi/prompts/` | `~/.pi/agent/prompts` |
| `pi/extensions/<name>/` | `~/.pi/agent/extensions/<name>`, where Pi finds extensions |

Each harness's settings are not here: the config modules merge them into the harness's own settings
file, which the harness also writes. [`docs/harnesses.md`](docs/harnesses.md) says what each one is
set to and why.

```bash
node --test pi/extensions/*/*.test.ts
```
