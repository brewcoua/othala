---
name: dispatch
description: Use when delegating work to subagents or other agents, when two or more tasks are independent, or when choosing a provider and model for delegated work, including after one runs out of usage.
license: MIT
---

# dispatch

A subagent starts with nothing: no history, no files read, no rules from this session. Everything it
needs goes in its prompt. In return, its reading stays out of your context, and independent tasks
run at the same time.

**Core principle:** one agent per independent problem, each with a prompt that stands alone.

## Choose the mechanism

| Mechanism | Use when | Cost |
|---|---|---|
| Inline | One file, a few reads, or the result decides your very next step | None beyond your own context |
| Skill | You need instructions, not a worker: the procedure runs in your context | The skill's text |
| Your harness's own subagent | Read-heavy search or review where your own provider is fine (Claude Code: `review`, `implement`, `precedent`, `verify-claims`, built-in Explore) | A child context; read-only timeline under Paseo |
| Paseo agent | Another provider or model, long work, work in another worktree, work that needs its own subagents, or work you will follow up with | A full session; you can `send`, `wait`, `logs` |
| Pi code mode script | Many tool calls whose raw output you do not need, or classifying text with a decision model | One script; only its output reaches you |

Skip delegation when the tasks are related (fixing one may fix the others), when the work needs the
whole system in view, or when two workers would edit the same files.

## Paseo agents

Under Paseo, the Paseo tools (or the `paseo` CLI) start agents on any configured provider. An agent you
start is your subagent: its result comes back to you when it finishes.

1. `list_profiles` and read every profile's notes. Profiles are named `<role> · <provider>`, such as
   `implement · codex`; each role has one profile per provider, listed in order of preference.
2. Pick the role for the work (table below), then the first of its profiles whose provider has quota
   (next section).
3. `create_agent` with the profile materialised: `provider: "<provider>/<model>"`, the profile's
   `modeId` and `thinkingOptionId` under `settings`, `initialPrompt` following the prompt contract.
   From a shell: `paseo run --provider <provider> --model <model> --no-wait "<prompt>"`, then
   `paseo wait <id>` and `paseo logs <id>`.
4. Start every independent agent, then do other work or end your turn. Never poll: the result comes
   back to you. Follow up with `send_agent_prompt` (it keeps what the agent already read).

| Role | For | First choice |
|---|---|---|
| `orchestrate` | Planning, design, splitting work, integrating results | Claude Opus |
| `implement` | One well-specified change, verified with the narrowest check | Codex (GPT) |
| `review` | Independent review of a diff: correctness, missing tests, needless code | Codex, or whichever provider did not write the code |
| `explore` | Search-heavy reading, bulk summarising, mechanical edits | Pi on Copilot (OpenCode Go once subscribed) |
| `local` | Work on Ollama's quota (its `:cloud` models are served by ollama.com: private or offline work needs a model pulled locally) | Pi on Ollama |

A reviewer from another provider than the author catches different mistakes: prefer it.

## Quota and failover

Providers run out. Before a long or parallel launch, check what is left:

```sh
paseo usage            # quotas and balances per account; --refresh skips the 5-minute cache
```

- Skip a profile whose provider shows an exhausted window; take the role's next profile.
- A worker that stops on a usage limit (rate limit, quota, 429, "out of usage"): if it had made no
  progress, start the same prompt on the role's next profile. If it had, hand its work over with the
  `paseo-handoff` skill to the next profile, so the new agent gets the state, not just the task.
- Pi agents switch provider on their own: the `failover` extension moves a session along its model
  chain and continues. Claude Code and Codex sessions cannot change provider; they need a new agent.
- Tell the user when you fell back, and to which provider.

## The prompt contract

Every prompt carries six things:

1. **Objective.** One sentence: the question to answer or the change to make.
2. **Boundaries.** What not to touch or answer. "Read only." "Do not change tests." "Answer this
   sub-question only, not the overall question."
3. **Sources.** The paths, commands, URLs or error text to start from. Paste the error; do not
   describe it.
4. **Output format.** The exact shape: a table, one row per finding, with a line cap ("under 40
   lines").
5. **Citations.** `path:line` on every row, or a URL for external facts. A row without one is not
   evidence.
6. **NOT FOUND is allowed.** Say so explicitly: "If it is not there, reply `NOT FOUND: <what you
   searched>`." Without this, a subagent invents a plausible answer.

```text
Objective: find every caller of verify_token and whether each passes a request object.
Boundaries: read only; do not judge the code or propose fixes.
Sources: start from src/auth/token.py; search src/ and tests/.
Output: table `path:line | caller | passes request? (yes/no)`, under 40 lines; say how many rows you
left out.
Cite path:line on every row. If there are no callers, reply `NOT FOUND: <patterns searched>`.
```

## Common mistakes

- **Too broad.** "Fix all the tests": the agent gets lost. Name one test file or one subsystem.
- **No context.** "Fix the race condition": the agent does not know where. Give the test names and
  the error output.
- **No boundaries.** The agent refactors what it touches. Say what it must not change.
- **Vague output.** "Look into it": you cannot tell what it found. Give the format and the cap.
- **Trusting the summary.** Agents make systematic errors. Spot-check a cited line before acting on
  it.

## After the results arrive

1. Read each result. Check the cited lines you will act on.
2. For workers that edited: check whether two of them touched the same code.
3. Run the full test suite, not only each worker's narrow check.
