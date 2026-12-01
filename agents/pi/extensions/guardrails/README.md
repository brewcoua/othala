# guardrails

Auto mode for Pi. Pi asks before nothing; this extension stands between the model and its tools. Its
design draws on the community packages that do the same (czottmann/pi-automode,
pi-auto-permission-gate, pi-permission-classifier, pi-auto-mode), written here so nothing outside
this repository runs with Pi's permissions.

The config module lists `pi/extensions/guardrails` under `extensions` in `~/.pi/agent/settings.json`.

## The chain

Every `tool_call` goes through, in order:

1. **Commit rule.** A `git commit` whose `-m` or `-F` message holds `Co-Authored-By`, `Generated with`,
   `Claude` or `AI` is refused.
2. **Rules.** `rules.json`, in OpenCode's ruleset format: `*` matches anything, a trailing ` *` makes
   the arguments optional, and the last matching rule per resource wins, then the strictest across
   resources. Shell rules see each simple command of the line, both as written and without leading
   `VAR=x`, `env`, `nohup`, `timeout 5` and the like. Commands inside `$(…)` and backticks, and the
   scripts passed to `sh -c` and `eval`, count as commands too. Read and edit rules see a path relative
   to the working directory inside the project and absolute outside it.
3. **Read before edit.** An `edit` or `write` of an existing file this session has not read, edited or
   written is refused.
4. **Read-only fast path.** A bash line made only of read-only commands (`git status|log|diff|show`,
   `rg`, `fd`, `ls`, `cat`, `find` without `-delete` or `-exec`, `sed` without `-i`…) with no
   redirection into a file runs.
5. **Classifier**, for what the rules left at `ask` (and, with `"classify": "all"`, every other bash
   line that is not read-only). The judge receives the call, why it was flagged, and the user's last
   five messages, and answers allow, ask or deny. A decision model (Pi's `classifier` type, such as
   GitHub Copilot's `gpt-6-luna-decisions` or OpenCode's `jev-1.13`) answers with probabilities. It
   allows only at or above `threshold` and denies when deny leads. Chat models listed under `chat` are
   the fallback. An error, a missing model or an unreadable answer comes out as `ask`, never `allow`.
6. **The user.** `ask` becomes `ctx.ui.confirm`, in the TUI or in Paseo, which shows it as a Yes/No
   question. With no UI (`pi -p`, JSON mode) it is refused, with the reason.

A deny never reaches the classifier or the user. After `maxDenials` classifier denials in a row in a
session, the classifier steps aside and the user decides until they allow something. Each decision
other than a plain pass is appended to `~/.pi/agent/guardrails.log` as one JSON line.

## Settings

`~/.pi/agent/guardrails.json`, written by the config module's merge:

| Key | Default | Meaning |
|---|---|---|
| `automode` | `true` | Use the classifier; `false` sends every `ask` to the user |
| `classify` | `"asks"` | `"all"` also classifies bash lines that are not read-only |
| `threshold` | `0.8` | The probability of allow a decision model must reach |
| `maxDenials` | `3` | Classifier denials in a row before the user takes over |
| `classifier` | Copilot, OpenCode | Decision models, `{provider, id}`, tried in order |
| `chat` | `[]` | Chat models tried after them |
| `log` | `~/.pi/agent/guardrails.log` | The decision log |

`/automode on|off` switches the classifier for the running session; `/automode` shows the state.

## Test

```bash
node --test pi/extensions/guardrails/guardrails.test.ts
```
