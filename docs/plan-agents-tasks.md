# Tasks: the agents repository and provider profiles

The work of [plan-agents.md](plan-agents.md), cut into tasks, in the form of
[plan-modules-tasks.md](plan-modules-tasks.md). Phase 1 is cut in full; later phases are cut when
the phase before them lands.

The CLI gate: `cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test
--locked`. The config gate: `.ci/check.sh` with `OTHALA_BIN` built from the CLI at the same step.
The agents gate: the `lint`, `test` and `load` jobs of the agents repository's `.github/workflows/ci.yml`, run
locally with the same commands.

## Phase 1: the agents repository

No change in behaviour: Pi loads the same extensions, rules and skills, from the clone.

### Wave 1a (parallel)

**1.1 Links into a recipe's clone** (cli)
- Files: `src/module.rs`, `src/recipe.rs`, `src/link/`, `docs/cli.md`.
- D1: `links` on the `git` recipe, placed by the linker, the clone counted as a checkout.
- Verify: the CLI gate.
- Accept: a module's clone links are created, relinked from elsewhere in the clone, left alone on
  a second `link`, and removed by `unlink`; a clone file not there yet is skipped; a path also in
  a `home/` is refused; a link outside `~/` or a file outside the clone fails the manifest.
- Status: done.

**1.2 The repository, with history** (agents)
- The repository exists: `github.com/brewcoua/agents`, sha1, empty, at `../agents`.
- In a scratch clone of config, with `git filter-branch --index-filter`, keep `modules/tools/pi/home/.pi/agent/extensions/`, `modules/tools/pi/test/`,
  `modules/tools/agents-common/home/.config/agents/AGENTS.md` and
  `modules/tools/agents-common/home/.claude/skills/`, and move them to `extensions/`, `test/`,
  `AGENTS.md` and `skills/`. `docs/24-agents.md` and `docs/25-pi.md` go to `docs/`, kept to what
  the repository holds. Then `git fast-export --all | git fast-import` into `../agents`.
- Verify: `node --test test/` passes with the moved files; `git log --follow` on a moved file
  reaches its first config commit.
- Accept: every moved file has its history; nothing else from config is in the repository.
- Status: done. The docs became `docs/extensions.md` and `docs/skills.md`; the test of the shipped
  `tasks.json` stays out until phase 3, since the file stays in config.

### Wave 1b, after 1.2

**1.3 Package and CI** (agents)
- Files: `package.json`, `package-lock.json`, `tsconfig.json`, `.github/workflows/ci.yml`,
  `test/fake-pi.ts`, `test/load.test.ts`, `README.md`.
- `package.json`: `"pi": {"extensions": [...], "skills": ["./skills"]}`; devDependencies
  `@earendil-works/pi-coding-agent` pinned to the installed version (1.5.2 on 2026-11-13) and
  `typebox`. The three jobs of plan-agents.md section 1.
- Verify: the agents gate, locally and in a GitHub Actions run.
- Accept: the pipeline is green; breaking an extension's import fails `lint`, and an extension that
  throws on load fails `load`.
- Status: done; the first GitHub Actions run passed on `78a5178`. The load test is
  `test/load.ts`, outside the unit glob. `test/fake-pi.ts` comes with the first test that needs it.
  Pi's host packages are `peerDependencies` (`"*"`), pinned only in `devDependencies`. tsc uses
  `module: preserve`, as Pi's jiti loads JSON imports without an attribute.

### Wave 1c, after 1.1 and 1.3

**1.4 Config loads the clone** (config)
- Files: `modules/tools/pi/`, `modules/tools/agents-common/`, `modules/tools/claude/`,
  `.ci/check-pi.sh` (removed), `.ci/check.sh`, `docs/24-agents.md`, `docs/25-pi.md`, SPECS.md,
  README, `othala.toml` (`cli` requirement).
- `pi`: a `git` recipe to `~/.local/share/othala/agents`; the merge's `packages` names the clone and
  the bridge; `extensions/` and `test/` leave the module; `AGENTS.md` and the `~/.agents/skills`
  link point into the clone, unless the package's `skills` field makes the second unnecessary.
  `agents-common`'s `AGENTS.md` and skills become links into the clone; the module goes in phase 2,
  with `RENAMED`, which names it. `tasks.json` stays until phase 3.
- Verify: the config gate; on this machine `othala sync pkg pi && othala link`, then `pi` starts
  and `/budget`, `/tasks`, `/memory`, `/guardrails` and `/btw` respond.
- Accept: the same extensions, rules and skills load as before; `git status` is clean in config
  after a `/model`.
- Status: done in config `12d3a8b`, and on this machine. Checked in a throwaway HOME first: the clone, its links,
  and Pi loading every extension command and the six skills from the package. Two CLI changes came
  with it: modules sharing a clone clone and pull it once (`agents-common` and `pi` both name it),
  and `link` sweeps subtrees that left a package and replaces a directory of stale links (the old
  `~/.pi/agent/extensions/`, `~/.agents/skills` and `~/.claude/skills/<name>/`). The pre-push
  test hook for the extensions left config with `.ci/check-pi.sh`.

### Wave 1d

**1.5 Release.** CLI release with 1.1; config's `cli` requirement raised to it.
- Status: done; 0.17.0 released, config requires `>=0.17.0`.

## Phase 2: opencode and agents-common out, Claude Code minimal

Decided (2026-11-13): the bridge already keeps `~/.claude/CLAUDE.md`, skills and subagents from
its child (`pi-claude-bridge` `src/cc-child.ts`, `CLAUDE_MD_EXCLUDES`; Pi runs the tools), so they
serve direct Claude Code use only, and stay: `CLAUDE.md`, the six skills and the six subagents,
linked from the clone. `settings.json` stays in config: Claude Code writes it, and a link into the
clone would dirty the clone and stop `othala update`'s fast-forward.

**2.1 Claude Code's subagents in the agents repository** (agents)
- Files: `claude/agents/` (the six subagents of config's `claude` module), `docs/skills.md`, README.
- Verify: the agents gate.
- Status: done in agents `ae814cb`.

**2.2 RENAMED and unknown modules** (cli)
- Files: `src/module.rs`, `src/cmd/update.rs`, `docs/cli.md`.
- `RENAMED`: `agents` and `agents-common` to `claude`, `opencode` to nothing; `othala update`
  rewrites `local.toml` and says `opencode was removed`. Any other enabled name the checkout lacks
  warns and is skipped instead of failing.
- Verify: the CLI gate. Accept: a `local.toml` naming `agents-common`, `opencode` and a ghost
  reads as `claude` plus a warning for the ghost, and `update` rewrites it once.
- Status: done in `db16cb0`. The ghost stays in `local.toml`: `update` rewrites only the names
  `RENAMED` knows. A removed module's links lay in directories no enabled package plans, so `link`
  could not sweep them: `repo pull` now removes, in its transaction, the links to the files of a
  module's `home/` that the fast-forward deletes.

**2.3 Config without opencode and agents-common** (config, after 2.1 and 2.2)
- Files: `modules/tools/opencode/` and `modules/tools/agents-common/` (removed), `modules/tools/claude/`,
  `modules/tools/pi/module.json` (`requires`), `modules/tools/zsh/` (the opencode lines), docs, README,
  SPECS.md, `othala.toml`.
- `claude`: a `git` recipe to the clone linking `~/.claude/CLAUDE.md`, the six skills and the six
  subagents; `home/` keeps only `settings.json`, unchanged.
- Verify: the config gate; in a throwaway HOME from the old layout, `link` leaves no dangling link.
- Accept: on this machine `~/.claude` has the same rules, skills and subagents, from the clone;
  nothing opencode's is linked. The opencode package stays installed (sync never removes).
- Status: done in config `473332f`. In a throwaway HOME linked from the old layout, `repo pull`
  removed the 23 links of deleted files and `link` made the six subagent links; no link dangles,
  and `~/.config/opencode/AGENTS.md` is left for 2.4.

**2.4 Release** and the move on this machine; `~/.config/agents/AGENTS.md` and
`~/.config/opencode/AGENTS.md` point into the clone and stay valid, so the sweep leaves them: removed
by hand.
- Status: done; 0.18.0 released, config `473332f` pushed. On this machine `repo pull` removed the
  old subagent links and `55-opencode.zsh`; with the agents clone pulled, `link` made the subagent
  links; the two links were removed by hand; `othala diff` reports no drift.

## Phase 3: profiles and `/provider`

Done (2026-11-13): agents `442f788`, config `5dd8764`.

**3.1 Profiles** (agents): `profiles.json` (`order`, `maxConcurrent`, four profiles),
`extensions/lib/profiles.ts` (parsing, the state file `~/.pi/agent/othala-profile.json`, the switch
rule, the quota match), `test/profiles.test.ts`.

**3.2 `/provider`** (agents): `extensions/provider/`, the command and the quota prompt on
`agent_end`. Checked over RPC in a temporary agent directory with the working copy as the package:
`/provider` lists the roles, `/provider ollama` switches and writes the state, an unknown name and a
`top` model without credentials are refused.

**3.3 Roles in tasks** (agents, config): `tiers.ts` and `tasks.json` go; `/plan` uses `top`, tasks
and scouts the active roles. `btw` needs nothing: it uses the session model, `top` after a switch.

**3.4 ollama** (agents): `prices.json` and a 64K output cap in models-discovery; no pulls (see
plan-agents.md section 2).

Open: the quota match is not checked against real errors from each provider; widen
`isQuotaError` when one is seen.

## Phase 4: `ask` and `advisor`

Done (2026-11-13): agents `e3d4aa7`, `3c017e7`; config `2bee47d`, `da48747`.

**4.1 `ask`** (agents): `extensions/ask/`, the pure part in `ask.ts` (schema, argument decoding,
validation, the key reducer, the result text), `test/ask.test.ts`. About 350 lines. Two deviations
from section 5: an option's `preview` shows below the list while focused, and is echoed in the
result as rpiv does, since the schema keeps the field; and of `lib/view.ts` only the title rule is
shared, since the dialog is not a list. RPC mode gets rpiv's "cannot render" error and the tool is
removed from the active set outside the TUI. Checked by driving the component with real key bytes:
tabs, multi-select, the typed row, Submit, the result text.

**4.2 rpiv out** (config): `@juicesharp/rpiv-ask-user-question` leaves the npm recipe and the
`packages` setting. The recipe does not uninstall: the package stays under `~/.local/share/pi`,
unloaded, until removed by hand.

**4.3 `advisor`** (agents): `extensions/advisor/`, the handoff in `advisor.ts`,
`test/advisor.test.ts`. Pi 1.5.2's `ModelRegistry.complete` applies request-time auth publicly, so
the private `runtime` is not needed. The cost goes to the budget as `advisor`. The tool is hidden
while the session runs on `top`, which after `/provider` is the default: it is offered once you
move the session to a smaller model. Checked live: `pi -p` on Haiku through the bridge called it,
Opus answered, and the process exited.

## Phase 5: the spawner

Done (2026-11-13): agents `ce940fc` to `674da9f`. Checked live in a scratch project through the
bridge: foreground, background and RPC delivery, the turn-limit wrap-up, the widget, the fleet,
`ctrl+b`, transcripts and steering, `x x`, `/agents` and its editor, a worktree agent committed to
its branch and resumed after `pi -c`, the dirty-worktree refusal, `inherit_context`, a coordinator
starting two agents at depth 2, mentions, and `research` combining two `locate` agents.

Lessons:

- A child session must load the third-party extensions, through `extensionsOverride` on its
  resource loader with `SettingsManager.create`: the bridge records each prompt in its own
  `before_agent_start` hook, and a session without it fails with "prompt-capture: no capture".
  Of ours, a child loads only guardrails and the extensions its tools come from (`web`).
- `createAgentSession`'s `tools` is an allowlist that also drops custom tools it does not name, so
  the nested `agent` tools are named in it.
- Print mode exits after its turn: there every agent runs in the foreground, and after
  `session_shutdown` nothing may report through the stale context.
- A result the parent read with `agent_result` was delivered a second time, from the waiter path
  and from a queued follow-up. A waiting `agent_result` now claims the result, and agent parents
  get results only as their next prompt.
- Gaps: the fleet list is not capped; parallel tool calls clear the widget's tool name early; the
  `bash` limits of `review`, `precedent` and `verify-claims` are prompt instructions until phase 6
  gives each session its own guardrails. `review` has no diff-auditor or claim-check modes; claims
  go to `verify-claims` instead.

Checked before the cut (2026-11-13): two in-process sessions in one process, each loading the
bridge in its own resource loader, prompt Haiku in parallel and both answer, so the bridge serves
several sessions. `AgentSession` has `steer`, `followUp`, `subscribe` and `abort`;
`SessionManager.create(cwd, dir)` saves a session under a chosen directory; the bash tool takes a
`spawnHook` that sets its environment per session, which phase 6 needs for guardrails' task mode.

All in the agents repository, `extensions/agents/`, the pure parts in their own files with tests.

**5.1 Definitions**: `<name>.md` with the frontmatter of plan-agents.md section 3, parsed with Pi's
`parseFrontmatter`; lookup in `.pi/agents/`, `~/.pi/agent/agents/`, the package's `agents/`;
`role` resolved against the active profile at start. `/agents` lists the types and their source.

**5.2 Runtime and tools**: an agent is an `AgentSession` saved under the parent session's
directory, with its type's tools, guardrails, and the provider of its model (the bridge included,
as `btw` registers it). `agent`, `agent_result`, `agent_steer`; background by default, the result
delivered to the parent's next turn; the `max_turns` wrap-up; `maxConcurrent` and a queue; usage to
`budget` under `agent:<type>`.

**5.3 Widget**: above the editor, one line per running agent: spinner, handle, current tool,
tokens, context %.

**5.4 Fleet and conversation view**: below the editor, `main` and the agents, nested ones indented;
`↓` on an empty prompt enters it, `Enter` opens the transcript, following; `Enter` there steers,
`x` twice stops, `b` sends a foreground agent to the background; `ctrl+b` too.

**5.5 Resume and worktrees**: `resume` reopens a saved agent, refused on a dirty worktree;
`isolation: worktree` in `.pi/worktrees/agent-<id>`, committed to a branch at the end.

**5.6 Nesting**: `allowed_agents`, depth 2 at most, stopping an agent stops its children.

**5.7 Mentions**: `@name message` at the start of a prompt steers a running agent or resumes a
finished one.

**5.8 The agents**: locate, scout, research, review, implement, precedent, verify-claims; section 10
of `AGENTS.md` rewritten for them.

## Phase 6: scouts and `/tasks` children on the spawner

Done (2026-11-13): agents `91dcb14` to `1eac277`. Checked live: `precedent`'s `ls` refused with its
list while `git log` ran; an agent's endless `cat` carried its marker and was gone after `x x`;
`/plan` scouts as two agents in the fleet, and `@plan-scout-1` refused; a two-task plan landed both
commits through task agents, and `/tasks stop` stopped a running pair.

Lessons:

- A task agent chained `git add && git commit && git status`, which guardrails' task rule refuses as
  a whole, and would not try another form. The prompt now asks for add and commit on a line of their
  own. The old `pi -p` children had the same rule, so this was not new.
- Guardrails refused `ls 2>/dev/null; ls` as unparseable: an operator right after a redirect target
  came before the target word was closed. Fixed in `d0eb18a`.
- Budget's `OTHALA_BUDGET_REPORT` file had no writer left once no child `pi` ran, and went; agents
  report usage over `pi.events`. Owned agents count as `agent:task` and `agent:plan-scout`.
- Owned agents queue with the user's under the one `maxConcurrent`, at depth 1.

Checked before the cut (2026-11-13), in Pi 1.5.2's SDK: `DefaultResourceLoader` takes
`extensionFactories`, so an agent session can load guardrails as a factory closed over its own
settings instead of reading `process.env`, which in-process agents share. A custom tool replaces
a built-in of the same name (`_refreshToolRegistry` sets custom tools last), so an agent gets
`createBashToolDefinition(cwd, { spawnHook })` as its `bash`, and the hook stamps
`OTHALA_TASK_TREE` on what it runs. Only the agents extension owns a `Spawner`; `tasks` asks for it
over `pi.events`, so one fleet shows everything.

All in the agents repository.

**6.1 Guardrails per session**: `guardrails/index.ts` exports a factory taking the session's
`Env` overrides (task files, verify command, and a new `bash` list); the default export keeps
reading the environment, for main and any `pi` child. `bash` is a list of command prefixes such as
`git log`: with it set, a command any of whose parsed commands matches none is denied. The
definitions gain a `bash` field, the spawner loads guardrails through `extensionFactories` instead
of its path, and `precedent` and `verify-claims` get their git subsets. Tests in
`test/guardrails.test.ts`.

**6.2 An agent's processes**: each agent's `bash` carries `OTHALA_TASK_TREE=<project>#agent-<id>`
through the spawn hook; stopping an agent kills what its commands started, children included.

**6.3 Agents for other extensions**: `Spawner.start` takes a definition object besides a type
name, a working directory, extra tools, guardrails settings and a wall-clock limit; such an agent is
not offered to the model as a type, and its result is not delivered: its caller waits for it. The
agents extension hands its spawner out over `pi.events`.

**6.4 Scouts**: the `scout` tool starts one agent per question (role `small`, `read`, `grep`,
`find`, `ls`, the scout prompt of `scout.ts`, 180 seconds), waits for all, and formats them as
today. `scoutArgs` and the `pi -p` path go.

**6.5 Task children**: `IO.child` starts a `task` agent in the task's worktree, on the tier's
role, with the task's files and verify command for its guardrails, `request_files` as its own
tool answering the runner in memory, its processes under the task's `OTHALA_TASK_TREE`, and 30
minutes. `childArgs`, `childEnv`'s task variables, `OTHALA_TASK_REQUEST` and the request file go;
the stop table changes, since `pdeathsig` no longer applies to children. Checked live with a
two-task plan in a scratch project.

**6.6 Docs**: `docs/extensions.md` (Guardrails, Tasks, Agents) and plan-agents.md.

## Phase 7: `/build`

Done (2026-11-13): agents `90db7d9` to `74b72af`. Checked live in scratch projects: a new-format
plan ran; a TDD task's red commit was re-run and failed, and landed as one commit with the green
message; remediation fixed a failing acceptance command and listed the manual items; a build went
through a judge per task, simplify with nothing to cut and a review with no findings; `/build
--no-research` asked the intent with no recommended option, then an arity question citing
`math.js:1`, offered two approaches and wrote a plan with two acceptance commands. Not checked
live: a judge failing an attempt, the fix-or-skip loop, a second remediation failure, `/research`
and `/build --from`, and whether that build called `acceptance_check` (its session died with the
terminal).

Lessons:

- Task agents piped `verify` into `tail`, which guardrails refuses since the command must match
  whole. Every prompt now says to run it as written, with no pipe or redirect.
- The red check also takes output naming one of the red commit's files, besides a new test's
  name, for runners that report a failure by file.
- The review flagged a planned README as scope creep until its prompt carried each task's spec.
- Task agents cannot delete a file: guardrails refuses `rm` and `git rm` for them.
- Not built: subagents in a task (`task` agents start none), simplify cut by cut (one `large` job
  makes every cut and the finish commands then run once), and separate reviewers per concern.

All in the agents repository, `extensions/tasks/`, pure parts in their own files with tests. The
stages are plan-agents.md section 4. `/build` is a stage machine kept in the session, as plan mode
is: each stage is a prompt to the `top` model, and the extension checks the stage's output before
the next one starts. What can be checked mechanically (acceptance fails first, coverage, TDD from
the commits, quotes in findings) is checked in code, not by a model.

**7.1 Plan format**: `role` replaces `tier`; tasks gain `tests` (a subset of `files`), `mode`
(`tdd`, or `direct: <reason>`), `spec` and `covers`; `accept` goes, `spec` says what it said. The
plan gains `## Acceptance`: `- a1: \`<command>\` exits 0`, `- a2: manual: <check>`, or
`- a3: deferred: <reason>`. Compiling refuses an acceptance item no task covers and is not
deferred, a `covers` naming no item, and a `tdd` task without `tests`. `PLAN_FORMAT`, the prompt
and the docs follow.

**7.2 TDD checks and squash**: for a `tdd` task, the first commit touches only `tests`, and
`verify` re-run at that commit fails with output naming a test the commit added (names taken from
its added lines: `fn`, `def test_`, `test(` / `it(` strings); later commits make it pass. The
prompt names the cycle. At land the task's commits become one, with its green commit's message.

**7.3 Finish and remediation**: after `## Finish`, every acceptance command runs in the project.
On a failure, one `implement`-like agent gets only the failing commands and their output, makes one
minimal fix and commits; both run again, and a second failure stops for you. Not repeated.

**7.4 Findings**: the pure part of the judge and the review: parse `path:line severity text
\`quote\`` lines, drop a finding whose quote is not in the file at or near that line, and list the
changed files with none. The `verify-claims` downgrade runs in the review agent's own session.

**7.5 Judge, simplify, review**: in a build, after the mechanical checks pass, a fresh `review`
agent judges the task's diff against its spec and the acceptance; a `blocker` or `major` fails the
attempt with the findings as notes. After finish: a `large` agent applies the `simplify` skill to
the build's diff, one cut at a time, keeping finish green, in one commit; then the `review` agent
on the same diff, `minor` findings fixed and committed with tests green, the rest put to you as
fix (a new task) or skip.

**7.6 The front**: `/build <request>` runs intake (questions through `ask_user_question`, intent
first, tradeoff options citing code), decides research (`--research`, `--no-research`), runs it
(3 to 6 questions, agents in parallel, `.pi/plans/<slug>.research.md`), proposes approaches for you
to pick, writes `## Acceptance` and runs it (each must fail now), then plan mode, the review loop
and approve, which starts the run. `/research <question>` stops after research; `/build --from
<slug>` starts at approaches.

**7.7 Docs and a live build**: `docs/extensions.md` (Tasks, Build) and plan-agents.md; one `/build`
of a small feature in a scratch project, from intake to review.
