# agents

Rules, skills, agents, commands and plugins for coding agents, for [OpenCode](https://opencode.ai)
used through OpenChamber.

```text
AGENTS.md   # the working rules
skills/     # grill, handoff, docs-writing, terse-output, simplify, documents
agents/     # OpenCode agent files: locate, scout, research, review, implement, precedent, verify-claims
commands/   # OpenCode commands, one markdown file each
plugins/    # OpenCode plugins
docs/       # skills.md
```

[othala config](https://gitlab.com/futharkd/othala/config) clones this repository to
`~/.local/share/othala/agents` and links:

| Here | Linked to |
|---|---|
| `skills/<id>/` | `~/.agents/skills/<id>` |
| `AGENTS.md` | `~/.config/opencode/AGENTS.md` |
| `agents/*.md` | `~/.config/opencode/agents` |
| `commands/*.md` | `~/.config/opencode/commands` |
| `plugins/` | `~/.config/opencode/plugins` |

`commands/` and `plugins/` do not exist yet; the installer links them once they do.
