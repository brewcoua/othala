# Plan: the agents repository and provider profiles

Status: planned, nothing implemented. This page records the decisions taken and what is still open
or unverified. It spans the cli, the config and a new `agents` repository; when a part lands, its
contract moves to [cli.md](cli.md), the config repository's SPECS.md or the agents repository's
docs, and the part is removed from here. [plan-agents-tasks.md](plan-agents-tasks.md) cuts it into
tasks.

Goals:

1. All agent configuration in its own repository, with its own CI, loaded by othala through a
   recipe. The config repository stays dotfiles.
2. Switch every model the agent uses, the subagents' included, from one provider to another with
   one command when a subscription runs out: Claude (through the bridge), Codex, GitHub Copilot and
   ollama cloud.
3. Reimplement what is worth having from [rpiv-mono](https://github.com/juicesharp/rpiv-mono) and
   depend on none of it.
4. Drop opencode; keep Claude Code to the minimum the bridge needs.

## 1. The agents repository

`github.com/brewcoua/agents`, checked out at `../agents`, `master`. GitHub has no sha256 support, so
this one repository is sha1, unlike the other othala repositories. One Pi package, no build step: Pi
loads the TypeScript as it is, as today.

```text
agents/
├── package.json          # "pi": {"extensions": [...], "skills": ["./skills"]}; Pi pinned as a devDependency
├── extensions/           # today's extensions, moved, and the new ones of sections 2 to 5
├── agents/               # subagent definitions, section 3
├── skills/               # agents-common's skills
├── profiles.json         # section 2
├── prices.json           # ollama cloud prices, section 2
├── AGENTS.md             # agents-common's rules file
├── claude/               # the minimal Claude Code configuration, section 6
├── test/                 # unit tests, the fake Pi API, the load test
├── docs/                 # what config's docs/24-agents.md and docs/25-pi.md say today
└── .github/workflows/ci.yml
```

The files move with their history: `git filter-branch --index-filter` in a scratch clone of config
(`filter-repo` does not handle sha256), then `git fast-export | git fast-import` into the sha1
repository. Commits keep their content, authors and dates under new hashes.

What stays in config, in `modules/tools/pi`: the packages, the npm recipe for Pi and
`pi-claude-bridge`, a `git` recipe that clones the agents repository to
`~/.local/share/othala/agents`, the `~/.local/bin/pi` wrapper, `models.json`, the
`settings.json` merge and the theme emitter. The rule: config keeps what sits at a path Pi reads by
name, or what the theme engine renders; the agents repository holds code, rules, skills, agents
and profiles. The merge's `packages` names `~/.local/share/othala/agents` and the bridge, and no
rpiv package. `agents-common` and `tasks.json` go.

`othala update` already pulls the clone (`git pull --ff-only`); the CLI needs no new recipe kind.

### D1: linking files out of the clone

Pi reads `~/.pi/agent/AGENTS.md` and Claude Code `~/.claude/CLAUDE.md` and
`~/.claude/settings.json`, so those need links into the clone. The linker counts a link as its own
only when it resolves into a checkout ([cli.md](cli.md#the-linker)), and a `git` recipe's `dest` is
not one. Decided (2026-11-13): the `git` recipe takes `links`, a map from a path under `~/` to a file in
the clone, and the linker places them like files of the module's `home/`, with the clone counted
as a checkout ([cli.md](cli.md#the-linker), Links into a clone). The agents repository holds no
othala layout; config's `pi` and `claude` modules say where its files go. Rejected: links in
config's `home/` pointing into the clone (a symlink in a repository cannot know where the clone
is), a `home/` tree in the agents repository, and a third root like the shell's.

### CI

Taken from rpiv's test setup, on `node --test` rather than Vitest:

| Job | Runs |
|---|---|
| `lint` | `tsc --noEmit` against the pinned Pi devDependency (`allowImportingTsExtensions`, `strict`, `skipLibCheck`) |
| `test` | `node --test` with `--experimental-test-coverage` thresholds set at the coverage the move starts with, JUnit and lcov reports as workflow artifacts |
| `load` | every extension loaded into a real Pi session (`DefaultResourceLoader` plus `createAgentSession`), `PI_OFFLINE=1`, a temporary HOME, no model |

A fake Pi extension API (`test/fake-pi.ts`, after rpiv's `createMockPi`) records registered tools,
commands and handlers, so tests reach `execute` and the event handlers and not only the pure logic.
`HOME` points at a temporary directory for every test.

The npm recipe installs the latest Pi while CI tests the pinned one. The `load` job catches drift
only when the pin moves; see section 8.

## 2. Provider profiles and `/provider`

### Roles

`tasks.json`'s three tiers become roles, used everywhere a model is picked:

| Role | Used by |
|---|---|
| `top` | the session after a switch, `/plan`, the `advisor` tool |
| `large` | task children, the research, review and implement agents, the third attempt of a failing task |
| `small` | scouts, the locate, precedent and verify-claims agents, the task judge, small tasks |

### Profiles

`profiles.json` in the agents repository; `maxConcurrent` moves here from `tasks.json`.

| Profile | `top` | `large` | `small` |
|---|---|---|---|
| `claude` | `claude-bridge/claude-opus-5-5` | `claude-bridge/claude-sonnet-5-5` | `claude-bridge/claude-haiku-5-5` |
| `codex` | `openai-codex/gpt-6.1-sol` | `openai-codex/gpt-6.1-terra` | `openai-codex/gpt-6-luna` |
| `copilot` | `github-copilot/gpt-6-luna` | `github-copilot/gpt-5.6-luna` | `github-copilot/mai-code-1.1-flash` |
| `ollama` | `ollama/kimi-k3.1-pro:cloud` | `ollama/glm-5.3:cloud` | `ollama/glm-5.3-flash:cloud` |

The Copilot row comes from `pi --list-models`, which listed five Copilot models on 2026-11-13; that
may not be Copilot's whole catalog. The Codex row (2026-11-13, after `/login`) follows the Claude
row by price: Sol is priced as Sonnet, and Astra as Fable, above Opus, so Sol is `top`. The ollama row is chosen on price: $2.00 / $10.00, $1.40 / $4.40 and $0.15 / $0.50 per
million input and output tokens.

`profiles.json` also holds `order`, the fallback order: `claude`, `codex`, `copilot`, `ollama`.

### The command

`/provider <name>` switches the session model to the profile's `top`, makes every role resolve
against that profile, and stores the active profile name in `~/.pi/agent/othala-profile.json`, a
state file outside both repositories. `/provider` alone shows the active profile, each role's model,
and whether Pi has credentials for it. A role whose model `modelRegistry.find` does not know is
reported, and that role keeps the previous profile's model.

Lessons from rpiv's advisor, to keep:

- Side calls go through `modelRegistry.complete`, which applies OAuth and Copilot's `baseUrl` at
  request time; passing an API key or headers by hand breaks Copilot.
- `getApiKeyAndHeaders` returns no key for an OAuth provider; that is not an error.
- `cleanupSessionResources(sessionId)` at `session_shutdown`, or Codex's pooled websockets keep
  `pi -p` alive.
- `setModel` persists to `settings.json`, so a temporary switch restores the model afterwards.

### Running out

When a request fails with a quota error, the extension offers the next profile in `order` with
`ask_user_question`, and switches only on a yes. How each provider reports an exhausted quota (HTTP
429, a usage-limit message from the bridge) is unverified; phase 3 collects the real errors first.

### ollama

- Nothing pulls models: `/provider` names a role's model ollama does not have, with the `ollama
  pull` line, and the role keeps its model. The three the profile names were pulled already; a
  module recipe would have needed a second copy of the list.
- `prices.json` holds the per-million prices the user gave on 2026-11-13 (input, cached input,
  output). models-discovery sets each discovered model's `cost` from it, so the budget's dollar cap
  counts ollama cloud. Off-peak prices are left out: the extension does not know the clock they
  follow.
- Discovered models get an output cap of 16.4K tokens today (`pi --list-models`), too low for
  coding. models-discovery sets `maxTokens` from what `/api/show` reports, or a higher default.
- The local tag is not always `<name>:cloud`: `gpt-oss:120b` is `gpt-oss:120b-cloud`. Profiles use
  the tag as ollama lists it.

## 3. Subagents

Our own spawner, not `@tintinweb/pi-subagents`, but with its core features: the agents can be seen,
followed, steered, stopped and resumed, as in Claude Code or opencode. Each agent is an in-process
Pi session (`createAgentSession`, as `btw` does today), not a `pi -p` child, since a child process
can be neither watched live nor steered. Scouts and the `/tasks` children become such agents too, so
one view shows everything running.

### Definitions

An agent is `<name>.md` with frontmatter `name`, `description`, `role`, `tools`, `max_turns`,
`isolation` (`off` or `worktree`) and `allowed_agents`, and its prompt as the body. Lookup, first
match wins: `.pi/agents/` in the project, `~/.pi/agent/agents/`, then the package's `agents/`. `role`
resolves against the active profile when the agent starts; nothing is written into the files.

### Tools

| Tool | Does |
|---|---|
| `agent` | starts an agent: `type`, `prompt`, `description`, optional `name` (its handle), `model` or `thinking` overrides, `max_turns`, `background` (default true), `resume` (an agent id), `inherit_context` (starts from a fork of the conversation), `isolation` |
| `agent_result` | an agent's result by id or handle, optionally waiting for it |
| `agent_steer` | a message to a running agent, delivered after its current tool call |

A background agent returns its id at once and its result arrives at the parent's next turn. At
`max_turns` an agent gets one wrap-up message and a few turns of grace, then it is stopped. An agent
parent gets its children's results as its next prompt, never as a follow-up while it streams: a
queued follow-up cannot be withdrawn when `agent_result` returns the same result first.

### UI

| Piece | Does |
|---|---|
| widget, above the editor | each running agent: spinner, current tool, tokens, context % |
| fleet, below the editor | `main` and every agent, nested ones indented under their parent; `↓` on an empty prompt enters it, `Enter` opens one |
| conversation view | the agent's whole transcript, following new output; `Enter` writes a steering message, `x` twice stops it, `b` sends a foreground agent to the background |
| `ctrl+b` | sends the foreground agent to the background |
| `@name message` | at the start of a prompt: steers the agent when it runs, resumes it when it has finished |
| `/agents` | the agent types and where each comes from; `e` opens one in the editor, since `Enter` shows its detail in the list |

### Lifecycle

- Sessions are saved under the parent's session directory, so `/resume` lists them under their
  parent and `resume` reopens one after Pi restarts. Resume is refused when its worktree has
  uncommitted changes.
- `isolation: worktree` runs the agent in `.pi/worktrees/agent-<id>` and commits what it changed to
  a branch when it ends, with `tasks/git.ts`.
- Nesting: `allowed_agents` per type, depth 2 at most. Stopping an agent stops its children.
- Concurrency: `maxConcurrent` from `profiles.json`; agents beyond it wait in a queue.
- Each agent loads guardrails through its resource loader, as `btw` does, and with no UI an `ask`
  verdict is a refusal. `budget` adds up each agent's usage from its session events, children into
  their parents.
- `pdeathsig` no longer applies to agents: they live in Pi's process and die with it. The processes
  their bash calls start are found by the `OTHALA_TASK_TREE` marker, as now.

### Tasks on the spawner

A `/tasks` child becomes an agent of type `task` with `isolation: worktree`, its tier as the role,
its files and verify command handed to that agent's guardrails, and 30 minutes as its limit. The
checks, the land step, `request_files` and the escalation to `large` stay. The fleet replaces the
planned task dock.

### Agents

| Agent | Role | Tools | From |
|---|---|---|---|
| `locate` | small | read, grep, find, ls | ours |
| `scout` | small | read, grep, find, ls, web | ours |
| `research` | large | agent, read | ours; `allowed_agents: scout, locate, precedent`. It splits the question, starts a `small` agent per sub-question and writes only the synthesis, so the reading runs on the cheap model |
| `review` | large | read, grep, find, ls, bash (allowed only) | ours, plus rpiv's diff-auditor rows and claim checks as modes |
| `implement` | large | all | ours |
| `precedent` | small | read, grep, bash (`git log`, `git show`) | rpiv's precedent-locator: past commits on the same code and the fixes that followed |
| `verify-claims` | small | read, grep, bash (`git show`) | rpiv's claim-verifier: Verified, Weakened or Falsified per claim |

## 4. The build pipeline

`/build <request>` takes a request to commits on the current branch, and stops for you only where
a decision is yours. `/plan`, `/plan review`, `/plan approve` and `/tasks run` stay usable on their
own; `/build` chains them with the stages below. Studied from rpiv's skills and its `ship` and
`build` workflows; rpiv has no test-first step, so TDD is ours.

```text
intake -> research -> approaches -> acceptance (red) -> plan -> review loop -> approve
  -> tasks: an agent per task, red -> green -> refactor, subagents for subtasks
  -> checks -> land -> finish (green) -> remediate once -> simplify -> review -> done
```

| Stage | Model | Does | Stops for you |
|---|---|---|---|
| Intake | `top` | Asks the intent first, with no recommended option. Then questions that each cite the code they come from and offer 2 to 4 options stated as tradeoffs ("keeps X, loses Y"). No confirmation questions, no closing "looks good?". Decides whether research runs, and says so | the questions |
| Research | `top`, then agents | Optional (below). Writes `.pi/plans/<slug>.research.md` | no |
| Approaches | `top` | Proposes 2 or 3 approaches from the research, each with what it keeps, what it costs and the findings it rests on. You pick one, combine them, or send research back with a new question. The choice goes to `## Decisions` | yes, the pick |
| Acceptance | `top` | Writes `## Acceptance` in the plan: items `a1`, `a2`, ... derived from the request alone, each with a read-only command that measures the outcome itself, or `manual` when no command can. Runs them at once: each must fail on the current tree, or it is rewritten or dropped | no |
| Plan | `top`, read-only, with scouts | From the chosen approach, writes the tasks (format below). Every acceptance item is covered by a task or deferred with a reason; nothing outside the request is planned. No implementation code in the plan: the tests drive the design | no |
| Review loop | `top` | `/plan review` (editor comments) or questions in the session; the plan is revised, and a task it changes goes back to pending | until you approve |
| Approve | | Compiles the plan: dependencies, cycles, overlapping files, and every acceptance item accounted for | |
| Tasks | the task's role | One agent per task in its worktree, `task` type (section 3), in TDD as below. It may start subagents (below) | a task that fails after escalation |
| Checks | | Mechanical first, then the optional judge (below). A failure retries with notes, then on `large` | |
| Land | | Each task's commits squashed into one, rebased, fast-forwarded | |
| Finish | | The plan's `## Finish` command and every acceptance command must pass. If not, one remediation: an agent gets only the failing commands and their output, makes one minimal fix, and nothing else; it is not repeated | when remediation fails |
| Simplify | `large` | The `simplify` skill on the whole diff since the build started. Cuts are applied one at a time, each kept only when the finish command still passes; one commit | no |
| Review | `large` | The `review` agent on the same diff (below). Findings tagged minor are fixed and committed with tests green; the rest are listed | the non-minor findings: fix (as a task) or skip |

### Research

Research runs for a new feature, an unfamiliar library or a choice between designs, and is skipped
for a change intake can place in a file or two. `/build --research` forces it and `--no-research`
skips it.

`top` turns the request into 3 to 6 questions, then starts one agent per question, in parallel:

| Agent | For |
|---|---|
| `scout` | documentation and the web |
| `research` | broad questions: what other tools do, how a design compares |
| `locate` | where the code involved lives |
| `precedent` | past commits on the same code, and the fixes that followed them |

`top` then writes the research file: each finding with its source, a URL or `file:line`, and the
questions no agent could answer listed as open, not guessed. Acceptance comes after research but
still takes its items from the request alone, so research cannot narrow the scope; it only helps
write the commands, such as which test target exists.

`/research <question>` runs this stage alone: it writes the file and stops. `/build --from <slug>`
starts a build from an existing research file, at the approaches stage.

### Plan format

The task format of `docs/25-pi.md` gains three fields and the plan a section:

```markdown
## Acceptance
- a1: `cargo test --test export json_flag` exits 0
- a2: manual: the help text names `--json`

### 2.1 JSON output
- deps: 1
- files: src/export.rs, tests/export.rs
- tests: tests/export.rs
- role: small
- mode: tdd
- spec: --json prints one object per record; an empty input prints []
- verify: cargo test --test export
- covers: a1
```

`role` replaces `tier`. `mode` is `tdd` or `direct`; `direct` needs a reason (`direct: docs only`),
for work no test can describe: documentation, configuration, a theme. `spec` lists the behaviours
the tests must show, in words. `tests` is the subset of `files` the red commit may touch.

### TDD in a task

The agent's prompt names the cycle, and the runner checks it from the commits, so a task that skips
a step fails its check:

1. Red: write the tests of `spec` and commit only paths of `tests`. At that commit, `verify` must
   fail, and fail in the new tests, not on a build error elsewhere: the runner re-runs it there and
   checks that the output names a new test.
2. Green: the smallest change that makes `verify` pass; commit.
3. Refactor: simplify its own diff, `verify` still passing; commit, or nothing when there is
   nothing to cut.

A `direct` task skips red. Squashing at land keeps one commit per task on the branch.

### Subagents in a task

A task agent may start `implement` agents for subtasks, each with a disjoint subset of the task's
`files` and its own `verify`, working in the task's worktree with the same TDD cycle, and read-only
helpers (`locate`, `scout`, `precedent`). Guardrails confines each to its subset. The task's checks
cover the whole; nesting stops at depth 2 (section 3).

### The judge and the review

Both run in fresh sessions that see the diff, the goal and the acceptance, never the authors'
reasoning. Taken from rpiv's code review:

- Every finding quotes the line it is about, verbatim, with `file:line`. A quote that `grep` does
  not find drops the finding, and a claim the code only partly supports drops one severity
  (`verify-claims`).
- Reviewers looking at different concerns do not see each other's findings.
- The review ends by listing the changed files with no finding, so silence is visible.
- Severities: `blocker`, `major`, `minor`. The judge fails a task on `blocker` or `major` only.

## 5. Extensions

### New

| Extension | Does | From rpiv |
|---|---|---|
| `ask` | `ask_user_question`: same schema, validation error codes and result text as rpiv's, so models already trained on it work unchanged; one tab per question, multi-select, a typed answer row, `Esc` cancels. Built on `lib/view.ts`. Decodes `questions` sent as a JSON string. Removed from the active tools when there is no UI | `rpiv-ask-user-question`, about 400 lines instead of 6.7k: no i18n, previews, RPC fallback or event bus |
| `provider` | section 2 | the advisor's model handling |
| `advisor` | a tool with no parameters: hands the conversation to the `top` model and returns its advice | `rpiv-advisor`'s handoff (strip tool declarations and the in-flight call, end on a user turn) |
| `agents` | section 3 | |
| `guidance` | on `read`, `edit` or `write`, appends the nearest `AGENTS.md` (else `CLAUDE.md`) of each directory level under the project root, once per session, to the tool result as `lsp` appends diagnostics. After a compaction, sends them again on the next turn | rpiv-core's guidance injection, without `.rpiv/guidance` |
| `notify` | an OSC 777 notification in foot when a turn ends or a question waits | `rpiv-warp`'s events |
| `runlog` | `~/.pi/agent/runs/<session>.jsonl`, one line per turn, tool call and message: tokens, cost, tool, duration, error | `rpiv-telemetry`, without MLflow |
| skill shell blocks | `` !`cmd` `` and ```` ```! ```` in a skill body run before the model sees it; each command goes through guardrails first, and anything but `allow` refuses the block | `rpiv-args`'s blocks; not its `$1` arguments |

### Changed

| Extension | Change | From rpiv |
|---|---|---|
| `tasks` | the `/build` pipeline of section 4: acceptance, TDD tasks, the judge, finish, simplify, review | section 4 |
| `tasks` | tiers come from the active profile; `tasks.json` goes | |
| `btw` | the side session gets the conversation as Pi builds it for the model (`buildSessionContext`, `convertToLlm`), tool results included, instead of the last 20000 characters of text, so the provider's cache applies; earlier `/btw` exchanges are kept as follow-up context | `rpiv-btw` |
| `web` | `web_fetch` and `web_render` refuse loopback and private addresses, after redirects too; SearXNG's 403 says JSON is off in `settings.yml`; `github.com/.../blob/` is fetched as raw; compact call and result rendering; the cite rule moves to `promptGuidelines` | `rpiv-web-tools` |

The other extensions (guardrails, budget, lsp, memory, simplify, models-discovery) move unchanged,
apart from what sections 2 and 3 touch.

### Not taken

The `/wf` engine and its DSL, the artifact contracts and `.rpiv/artifacts`, judge panels, running
tasks in parallel in the shared tree, copying agents to disk with a hash manifest, writing models
into agent files, the discover, design, slice, plan, grade and amend skill chain, the multi-provider
web search, i18n, voice and the todo overlay. Our `/plan` and `/tasks` already cover the pipeline,
with worktrees.

## 6. opencode and Claude Code

opencode goes: the `opencode` module, `agents-common`'s `.config/opencode/AGENTS.md`, the
`~/.opencode/bin` line in `modules/tools/zsh/home/.zshenv`, and its mentions in the config docs. In
the CLI, `RENAMED` (`src/module.rs:359`) maps `agents` to `agents-common` and `opencode`, both gone
after this plan; the tests that use `opencode` as a fixture name (`src/module.rs:590-610`,
`src/cmd/update.rs:549-567`) take another name. A `local.toml` that still enables a module that no
longer exists gets a warning naming it, not an error.

Claude Code is used through the bridge. Its module keeps the `release` recipe and links two files
from the agents repository's `claude/`:

- `settings.json`: the `env` block (`DISABLE_AUTOUPDATER`, `DISABLE_TELEMETRY`,
  `DISABLE_ERROR_REPORTING`) and `attribution`. The `permissions` list goes: through the bridge, Pi
  runs every tool and guardrails decides.
- `CLAUDE.md`, a link to `AGENTS.md`, unless phase 2 finds the bridge's child already gets the
  rules from Pi, in which case it goes too, so they are not sent twice.

The six agents in `.claude/agents/` and the skills under `~/.claude/skills` go; Claude Code has its
own. Section 10 of `AGENTS.md` names those agents and is rewritten for the agents of section 3.

## 7. Order of work

1. The agents repository: the move, with history, the package, CI, the linker change, and the config module loading
   it. No change in behaviour.
2. opencode and `agents-common` out, Claude Code minimal, the CLI's `RENAMED` and the unknown-module warning.
3. Profiles, `/provider`, roles in `tasks`, `btw` and scouts; ollama pulls, prices and output caps;
   the quota prompt.
4. `ask`, then the rpiv package leaves the npm recipe; `advisor`.
5. The spawner: sessions, tools, the widget, fleet and conversation view, resume, worktrees,
   nesting, mentions; then the agents of section 3.
6. Scouts and `/tasks` children on the spawner.
7. `/build`: intake, research and `/research`, approaches, acceptance, the plan format, TDD tasks
   and their checks, the judge, finish and remediation, simplify, review.
8. `guidance`; `btw`; `web`; skill shell blocks; `notify`; `runlog`.

## 8. Open and unverified

- Whether Pi's package `skills` field replaces the `~/.agents/skills` link for Pi.
- How each provider reports an exhausted quota.
- Codex's model IDs; whether `pi --list-models` shows all of Copilot's.
- Whether `createAgentSession` accepts seeded messages, which the `btw` change needs.
- Whether the bridge's Claude child reads `~/.claude/CLAUDE.md` besides what Pi sends.
- Whether Pi's bash tool takes an environment per session. Guardrails' task mode and the
  `OTHALA_TASK_TREE` marker read environment variables today, which in-process agents share; they
  would become per-session settings, and the marker needs the bash tool's environment.
- Pi is not pinned at install while CI tests a pinned version. Moving the pin when `othala update`
  brings a new Pi is a manual step; nothing enforces it.
- How the red check knows the failure is in the new tests: by test names from the red commit's
  diff found in `verify`'s output, which holds for cargo, `node --test` and pytest but is
  unchecked for others. A test runner that prints no names would need a per-language rule.
