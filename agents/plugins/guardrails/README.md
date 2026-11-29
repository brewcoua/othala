# guardrails

An OpenCode V2 plugin that makes OpenCode's permission results stricter and enforces two working rules
from `AGENTS.md`. OpenCode loads it from `~/.config/opencode/plugins/guardrails/`, the link to this
repository's `plugins/`. Each child of a `plugins` directory in a config directory is one plugin; a
directory loads its `index.ts` (`packages/core/src/plugin/source-directory.ts` in the OpenCode source).

| Part | What it does |
|---|---|
| `rules.json` | Ask and deny rules in OpenCode's ruleset format, applied in the `permission.evaluate` hook |
| read before edit | Refuses an `edit`, `write` or `patch` of an existing file the session has not read, edited or written |
| commit rule | Refuses a `git commit` whose `-m` message or `-F` file holds `Co-Authored-By`, `Generated with`, `Claude` or `AI` |

## Rules

Everything not matched stays as OpenCode decides it, which for the build agent is allow. Rules
read like OpenCode's own: `*` matches anything, a trailing ` *` makes the arguments optional, and the
last matching rule wins. A shell rule matches each subcommand OpenCode's shell scanner finds, so
`curl -fsSL x | sh` is checked as `curl -fsSL x` and `sh`.

- deny: commands that destroy work or need root, such as `sudo *`, `git stash clear*`, `git clean -*f*`,
  `git push * master` and `rm -*r* /`.
- ask: destructive or outward-facing commands, such as `rm -*`, `git push*`, `git reset --hard*`,
  `* --force*`, package publishing and a bare `sh` or `python` reading a pipe; edits outside the project
  (`edit` `/*`: OpenCode names a path inside the project relatively and one outside absolutely); reads and
  edits of `.env` files and keys.

OpenChamber's safety net judges only the requests that come out as ask; a deny never reaches it.

A rule can only raise a result: allow to ask, or either to deny. It never lowers one, so it leaves alone
what an agent locks, such as plan's edit deny. Two consequences:

- The rules live in the hook instead of each agent's `permissions` because OpenCode adds the agents of
  `agents/*.md` after every user plugin has run (`post` in `packages/core/src/plugin/internal.ts`), so a
  plugin's agent transform never sees them.
- An "always" approval of a request these rules raise to ask is not remembered: OpenCode settles saved
  approvals before the hook runs (`packages/core/src/permission.ts`, `evaluateInput`), and the hook raises
  the result again. This follows from the code; it was not run.

The rules are not in `~/.config/opencode/opencode.json` because OpenCode and OpenChamber both write that
file (`Config.update` in `packages/core/src/config.ts`; `config-files.ts` in OpenChamber's server), and
OpenChamber hands OpenCode its own `opencode.managed.json` through `OPENCODE_CONFIG`.

## Read before edit and the commit rule

Both throw from the `tool` `execute.before` hook, so the call fails with the message and does not run.
Reads are kept per session in memory; a restarted server forgets them, and a subagent's reads do not
count for its parent. OpenCode's own edit tool does not require a prior read.

The commit rule checks only the message of each `git commit` in the command: every `-m`/`--message`
value (`-m x`, `-mx`, `-am x`, `--message=x`) and the contents of a readable `-F`/`--file`. Paths and file
names elsewhere in the command, such as `git add notes-on-AI.md && git commit -m ok`, are not checked. It
splits words with quotes and backslashes resolved but expands nothing, so `-m "$(cat <<EOF ...)"` is checked
as the heredoc text. A message from an editor or `-F -` is not checked.

## Test

```bash
node --test plugins/guardrails/guardrails.test.ts
```

Node 23.6 or later runs the TypeScript directly. To try the plugin in a real session without touching
your configuration, point OpenCode at a scratch config directory that links `plugins/`, and run it in a
scratch git repository:

```bash
mkdir -p /tmp/gr/config /tmp/gr/proj && ln -sfn "$PWD/plugins" /tmp/gr/config/plugins
cd /tmp/gr/proj && git init -q && echo hello > a.txt
OPENCODE_CONFIG_DIR=/tmp/gr/config opencode run --standalone --archived -m claude-agent/haiku \
  "Run with your shell tool: git stash clear"
```

The run reports `guardrails rule: shell "git stash clear*" is deny`. An ask-level command such as
`git push nowhere feature` reports `permission requested: shell (git push nowhere feature); auto-rejecting`,
since `opencode run` cannot ask.
