# Workflow

How we work in Pi across providers, what each choice rests on, and the order the changes land in.
[extensions.md](extensions.md) documents what exists; this page is the plan. Each phase says whether
it is done. The kvasir notes it replaces are in `harness-design.md`.

## What the evidence says

| Question | Finding | Source | So we |
|---|---|---|---|
| Does telling an agent to work test-first help? | Asking agents to write tests, or not to, changed solved tasks by 0 to 13 of 500, not significant, over about 5,000 runs | arXiv 2602.07900 | keep TDD opt-in, for bug reproductions |
| Do agents game tests? | Agents edit or special-case tests to pass when the task is impossible | ImpossibleBench; METR reward-hacking reports | check that a change did not weaken or delete existing tests |
| Do agents bloat test suites? | No measurement found; superpowers' answer is a review rule: every test names the break it catches | superpowers `writing-good-tests.md` | put that rule in review and simplify |
| Does planning help? | A scaffold for accuracy on weaker models, a cost saver on strong ones | arXiv 2609.20804 | plan mode on request, not forced |
| Does a different model review better? | 56.7% against 42.7% of issues found, confounded with model strength | arXiv 2610.01471 | run review on another profile, and measure |
| Do AGENTS.md files help? | No general gain, over 20% more cost | arXiv 2602.11988 | shrink AGENTS.md to rules a mechanism cannot enforce |
| What keeps context small? | Masking old tool output cut cost about in half, as well as LLM summaries did | "The Complexity Trap" | elide old tool results by rule |
| Does lint on edit help? | 18.0% against 15.0% solved | SWE-agent | keep the LSP diagnostics on edit |
| Do approval prompts protect? | About 93% are approved; sandboxing cut prompts by 84% | Anthropic's sandboxing report | ask less, score risk, sandbox later |
| Does code instead of tool calls help? | Up to 20% higher success; one workflow went from 150k to 2k tokens | CodeAct; Anthropic's MCP code-execution post | turn codemode on |
| How to judge a shell command's risk? | Static scoring reaches F1 84.99 at 1.82% false positives, 0.34 ms; with an LLM judge on warnings only, F1 85.64 at 0.91% | CARE, arXiv 2607.21642 | port CARE for auto approval |

## Providers

Frontier models are close enough that the provider is a quota choice. The profile order is the
fallback order when a quota runs out ([Profiles](extensions.md#profiles)):

1. `codex`: ChatGPT subscription through Pi's `openai-codex` login. `top` is `gpt-6.2-sol` rather
   than `gpt-6.2-astra`, which Plus allows only a few messages of per 5 hours.
2. `kimi`: Kimi Code through Pi's `kimi-coding` login. Third-party tools count against its 5-hour and
   monthly windows like Kimi's own.
3. `claude`: through pi-claude-bridge, while the subscription lasts. Codemode does not work through
   the bridge; Claude Code's own tool search takes its place.
4. `ollama`: Ollama Cloud models.

`copilot` stays defined but out of the order.

`review` names the profile that `review` agents use, so a different model family checks the work.
It is `claude` for now.

## Modes and approval

Two switches, independent of each other:

| Switch | Values | Key |
|---|---|---|
| Mode | `ask` (read-only, answers), `plan` (read-only, writes `.pi/plans/`), `build` (default) | shift+tab |
| Approval | `always-ask`, `default` (the allow-list in `guardrails/rules.json`), `auto` (CARE scoring) | alt+a, `/approval` |

Pi reserves shift+tab for `app.thinking.cycle`, so thinking moves to alt+t in othala config's
`keybindings.json`.

The modes live in the tasks extension, next to the plan mode they reuse: plan through `shift+tab` is
`/plan` on your next message ([Planning](extensions.md#planning)). The mode's note goes last in the
context, so a switch does not invalidate the cached prefix. Only plan changes the model, to `top`.
Approval lives in guardrails ([Guardrails](extensions.md#guardrails)); in `auto`, whether a warning
asks or denies is the `guardrails.autoWarn` setting.

## Guardrails in auto mode

The allow-list answers "can this run without asking a person". In `auto` mode and in agent sessions
nobody is there to ask, so `risk.ts` scores the command instead, ported from CARE (MIT). How the
score combines with the rules is in [Guardrails](extensions.md#guardrails).

```text
unwrap sh -c, IFS, variables, base64, printf escapes -> cut into simple commands -> structural indicators
  -> lexicon class per command head -> path tier per argument -> rule bank (139 rules)
  -> score = 0.3 semantic + 0.3 path + 0.3 pattern + 0.1 structure
  -> below 0.20 allow, 0.20 to 0.50 warn, 0.50 and above deny
```

CARE parses with bashlex; the port cuts the command itself. CARE ships no dataset, so the port was
measured against the Python reference on 23,973 distinct bash commands from local Pi and Claude Code
sessions, kept out of the repository:

| Measure | Result |
|---|---|
| Same decision as the reference | 99.09% |
| Score within 0.005 of the reference | 82.44% |
| Time per command | 0.11 ms |
| With no UI: asks allowed, denied by score, kept by a git rule; allows turned into denies | 20,315, 1,092, 92; 0 |

Most differences score higher on purpose. CARE's bashlex walk misses `$(...)`, a pipe into
`/bin/bash`, the body of a loop, and the command a decoded payload holds; the port sees them. It also
drops a heredoc body unless a shell reads it, where bashlex fails and CARE scores the whole text as one
command.

Not done: CARE's judge. A warning skips it when a catalogue rule scores 0.80 or more, a secret or
protected path is touched, or a destructive class scores 0.70 or more; any other warning goes to an LLM,
here the `small` role, which answers SAFE or DANGEROUS, and an answer that does not parse denies.
Without it a warning denies. It comes only if it measures better than the static score, which needs a
labelled set of dangerous commands we do not have yet.

CARE scores one command at a time. It does not see file edits, and it cannot follow a multi-step attack or data that
came from `web_fetch`. Those need taint tracking and a bubblewrap sandbox, later.

## Codemode

Pi's built-in `codemode` tool runs model-written JavaScript in a QuickJS sandbox where every session
tool is a function, so a script can call `grep`, filter the result and read five files while only
its output reaches the context. It is on in mode `on`: the model can still call tools directly.
Nested calls pass through the guardrails `tool_call` hook. The output cap skips them, because
rewriting a result's `content` drops the `structuredContent` the script reads.

## Phases

| Phase | Change | Status |
|---|---|---|
| 1 | Profiles: `codex` on GPT-6.2, `kimi`, the new order, the `review` profile; codemode on | done |
| 2 | A test-protection check in tasks; tasks direct by default, `mode: tdd` opt-in; the "names the break" rule in review and simplify | done |
| 2b | `risk.ts`, measured against CARE's reference, wired into sessions with no UI; the `/guardrails` log persisted | done |
| 3 | The mode cycle, the approval switcher, the keybindings | done |
| 4 | Elide old tool results in the `context` event | done |
| 5 | Shrink AGENTS.md: Pi reads `pi/AGENTS.md`, without the read-before-edit and commit rules guardrails enforce | done |
| 6 | Two weeks of use: solved tasks, tokens per task, prompts per session, codemode calls. `/stats` reads them; mark each session with `/solved yes` or `/solved no` | measuring |
| 7 | Research, after phase 6: choose each role's model per provider at run time instead of listing it in `profiles.json` | todo |

Phase 7 asks whether a role (`top`, `large`, `small`) can be filled from what a provider reports:
the models it offers to this login, and Pi's catalog entry for each (context window, output limit,
reasoning, price). The open questions:

- Is there research on routing a task to a model by difficulty that holds for coding agents?
  RouteLLM and FrugalGPT are leads, not yet read.
- Which signal ranks models within one provider: catalog price, a public benchmark, or our own
  phase 6 numbers?
- Does a quota window change the choice, so a cheaper model takes over as a window fills?

## Gaps

What a phase left undone or unverified, filled in after phase 6, or dropped with a reason. A phase
adds its own here as it lands.

| From | Gap |
|---|---|
| 1 | Kimi's quota is not parsed. `/usage` keeps any rate-limit header it sees, so the format will show there after the first Kimi session |
| 1 | No Kimi model has run yet |
| 1 | A print-mode run with codemode on was not confirmed to call tools through codemode |
| 1 | The output cap's skip of nested codemode results has no test: it lives in `guardrails/index.ts`, which the unit tests do not load |
| 2b | CARE's judge is not built ([Guardrails in auto mode](#guardrails-in-auto-mode)): it needs a labelled set of dangerous commands to show it beats the static score |
| 2b | Nothing trims `guardrails.jsonl` |
| 2b | Taint after `web_fetch` and a bubblewrap sandbox: CARE sees one command at a time |
| 3 | No key was pressed in a real terminal: whether shift+tab, alt+a and alt+t reach Pi everywhere is unverified |
| 3 | The mode note last in the context, after a tool result, has not run against a real provider |
| 3 | The mode cycle and the plan arming were checked with a fake Pi in a scratch script, not a committed test |
| 3 | The approval switcher (`alt+a`, `/approval`, the saved choice) was checked with a fake Pi in a scratch script, not a committed test |
| 4 | Eliding has not run against a real provider: whether a model reruns a tool it needs, or loops on it, is unmeasured |
| 4 | The saving was measured on Claude Code transcripts in characters, with a cache that never expires; Pi sessions, tokens and cache expiry are not in it |
| 4 | The cost of rerunning elided tools is not counted, for example a `read` again before an `edit` |
| 5 | `pi/AGENTS.md` is 1,071 words against 1,125: the rest is judgment no mechanism enforces. Rule 7's banned words and length are a lint on the final text that is not built |
| 5 | `pi/AGENTS.md` is a copy: a change to a shared rule is made in both files, and `test/rules-file.test.ts` fails when sections 1 to 9 drift |
| 5 | The read-before-edit guard was checked with a fake Pi in a scratch script, not a committed test; a resumed session forgets what it read |
| 6 | `guardrails.jsonl` lines written before `/stats` existed carry no session id, so their asks count in no session |
| 6 | An agent's tokens count input and output only, from `budget-usage`; the session's own count cache reads and writes |
| 6 | `/solved` and `/stats` were checked by unit tests and the pure function on the local sessions, not in a running Pi |
| - | `extensions/tasks/plan.ts:2` points to `docs/25-pi.md`; the plan file format is in `extensions.md` |

Rejected: oh-my-pi (we stay on upstream Pi), pi-anthropic-auth (it spoofs billing headers),
spec-driven pipelines, mutation testing as a gate, best-of-n sampling.
