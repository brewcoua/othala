---
name: dispatch
description: Use when delegating work to subagents or sessions, when two or more tasks are independent, or when deciding between doing it inline, a subagent, a child session, or a Code Mode script.
license: MIT
---

# dispatch

A subagent starts with nothing: no history, no files read, no rules from this session. Everything it
needs goes in its prompt. In return, its reading stays out of your context, and independent tasks
run at the same time.

**Core principle:** one subagent per independent problem, each with a prompt that stands alone.

## Choose the mechanism

| Mechanism | Use when | Cost |
|---|---|---|
| Inline | One file, a few reads, or the result decides your very next step | None beyond your own context |
| Skill | You need instructions, not a worker: the procedure runs in your context | The skill's text |
| Subagent (`subagent` tool) | Search-heavy or read-heavy work, or independent tasks to run side by side | A child session; its raw reading stays out of yours |
| OpenChamber `ownWork` child session | Long work, work in another worktree or folder, or work that needs its own subagents | A full session nested under yours; nobody talks to it, its answer comes back to you |
| Workflow (Code Mode script calling `agent()`) | Many similar agents, fan-out and merge, retries, results checked against a schema | One script; up to 16 agents at once |
| Code Mode `llm()` | Classify, extract, summarize or judge text you already have | One model call, no tools |

Skip delegation when the tasks are related (fixing one may fix the others), when the work needs the
whole system in view, or when two workers would edit the same files.

## How the subagent tool behaves

- **Always background.** The call returns a `sessionID` at once; the result arrives later as a
  message. Start every independent subagent, then do other work or end your turn. Never poll.
- **Resume, do not respawn.** A follow-up with the same `sessionID` keeps what the child already
  read, so it costs less than a new child. Use it for a second round on the same topic.
- **One level deep.** A subagent cannot start subagents of its own (`experimental.subagent_depth`
  defaults to 1). Work that needs further splitting stays with you, or goes to an `ownWork` session.
- **Set the model on purpose.** `explore` runs on haiku, `implement` on sonnet, `review` on opus.
  `general` inherits your model unless you pass `model`; pass a cheaper one for mechanical work.
- **Under the Claude bridge**, your own tool calls run one after another, but the children you start
  still run at the same time.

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
