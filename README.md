# agents

Rules, skills, agents, commands and plugins for coding agents, for [OpenCode](https://opencode.ai)
used through OpenChamber.

```text
AGENTS.md   # the working rules
skills/     # one directory per skill; docs/skills.md lists them
agents/     # OpenCode agent files: explore, review, implement, precedent, verify-claims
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

`commands/` does not exist yet; the installer links it once it does.
