# agents

Rules, skills and [Pi](https://pi.dev) extensions for coding agents, as one Pi package. Pi loads the
TypeScript as it is; there is no build step.

```text
AGENTS.md      # the working rules
pi/AGENTS.md   # Pi's copy, without the rules guardrails enforce
profiles.json  # the provider profiles: a model per role
skills/        # grill, handoff, docs-writing, terse-output, simplify, documents
extensions/    # the Pi extensions; extensions/lib/ is shared code
test/          # unit tests (*.test.ts) and the load test (load.ts)
agents/        # Pi's agent types: locate, scout, research, review, implement, precedent, verify-claims
claude/agents/ # Claude Code's subagents: locate, scout, review, research, implement, refactor
docs/          # extensions.md, skills.md, workflow.md, harness-design.md
```

[othala config](https://gitlab.com/futharkd/othala/config)'s `pi` module clones this repository to
`~/.local/share/othala/agents`, names the clone in Pi's `packages` setting, and links `AGENTS.md`
where Claude Code reads its rules and `pi/AGENTS.md` where Pi reads them. `package.json`'s `pi` field lists what Pi loads from it;
config's `claude` module links the skills and `claude/agents/` for Claude Code.

## Checks

Node 22.19 or later, then `npm ci`. CI runs the same three commands on every push:

| Command | Checks |
|---|---|
| `npm run lint` | `tsc --noEmit` against the Pi version pinned in `devDependencies` |
| `npm test` | the unit tests, with coverage thresholds; writes `junit.xml` and `lcov.info` |
| `npm run load` | every extension and skill loads into a real Pi session, offline, in a temporary `HOME` |

The pin is what CI tests. The `pi` module installs the latest Pi, so move the pin when Pi updates.
