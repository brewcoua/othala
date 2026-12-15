# Harnesses

Which model each harness runs, and why. How each is installed and which file holds what is in
othala config's [`docs/24-agents.md`](https://github.com/brewcoua/othala/blob/master/config/docs/24-agents.md).

## What every harness shares

- `AGENTS.md`, the working rules, and the skills in `skills/`.
- **Compaction at 300k tokens.** Opus, GPT-6.2-Sol and most of Pi's models have 500k to 1M of
  context. A session that keeps the whole window pays for all of it on every turn, and answers no
  better past a few hundred thousand tokens. Each harness compacts at 300k.
- **Auto mode.** A harness acts without asking unless the action is risky. The same actions are
  refused everywhere: force-pushes and history rewrites, `git reset --hard`, `git clean -f`,
  `git stash clear`, `sudo`, a branch other than master, reading keys and `.env` files, and a
  commit message naming an assistant. Changes to the live machine (`othala link`, package installs)
  are asked.

## What each harness adds

`AGENTS.md` holds what is true everywhere. Each harness also gets short notes on what only it has:
its subagents, how its sandbox or approvals answer, how it compacts. They load next to the rules,
each through the harness's own mechanism:

| Harness | Notes | Subagents | Commands |
|---|---|---|---|
| Claude Code | `claude/CLAUDE.md`, which imports `AGENTS.md` | `claude/agents/` | `claude/commands/` |
| Codex | `developer_instructions` in its settings | `codex/agents/` | none: custom prompts are deprecated for skills |
| Pi | `pi/APPEND_SYSTEM.md` | none: Paseo | `pi/prompts/` |
| Vibe | the `othala` main agent in `vibe/agents/` | `vibe/agents/` | none: skills |
| Antigravity | `antigravity/GEMINI.md`, loaded beside `AGENTS.md` | none: Paseo | none: workflows became skills |
| OpenCode | `opencode/OPENCODE.md`, loaded via `instructions` beside `AGENTS.md` | none: Paseo | none: skills |

The four subagents (`review`, `implement`, `precedent`, `verify-claims`) do the same job in each
harness that has them, written for its models: Codex's in plain GPT-style rules without capitals,
Vibe's as whole system prompts, since a Vibe subagent's instructions replace Vibe's.

## Claude Code: orchestrate, hard design, review

Opus 5.5 with its 1M window, at `high` effort. Claude's `auto` mode judges each action with a
classifier given the user's intent. The rules in `autoMode` add this machine's habits to its
defaults. The subagents in `claude/agents/` pick their own model: Opus reviews, Sonnet implements
and checks claims, Haiku looks for precedent.

## Codex: implement and review

GPT-6.2-Sol at `high` reasoning, a 500k window. It writes code in the `workspace-write` sandbox.
Requests to step outside the sandbox go to Codex's auto reviewer, with a policy in the same terms as
the other harnesses, before they reach the user. Code mode is experimental in Codex and stays off. Its subagents run Astra for review, Sol to
implement and check claims, and Luna to look for precedent.

## Pi: cheap bulk work, and every provider without a harness of its own

Pi runs GitHub Copilot, OpenCode Go and Ollama. It starts on Copilot's GPT-6 Luna (1M), and `Ctrl+P`
cycles through the models the Copilot plan offers (GPT-6 Luna, Kimi K3, GPT-5.6 Luna, MAI Code 2
Flash, MAI Code 1.1 Flash, Claude Haiku 4.5), GLM-5.3, Qwen4 Max, DeepSeek V4 Pro, MiniMax M3 and
Qwen3.8 Flash on OpenCode Go (once subscribed), and the Ollama models.

- **Code mode** is built into Pi and on: the model can call tools from a short script, which saves
  tokens when a task takes many tool calls.
- **`guardrails`** (`pi/extensions/guardrails`) is Pi's auto mode. Rules decide what they can, a
  decision model (Copilot's `gpt-6-luna-decisions`, OpenCode's `jev-1.13`) judges what they leave
  open, and the user decides the rest.
- **`failover`** (`pi/extensions/failover`) keeps a session going when a provider runs out: it
  moves to the same tier of model on the next provider and continues.

The Ollama models pulled here are `:cloud` ones, served by ollama.com. They add a quota, not privacy.

## Mistral Vibe

Mistral Medium 3.5 (256k, compacting at 200k), with the `smart-approve` policy: a classifier runs
safe calls and asks about risky ones, and a bash deny list refuses the rest. Vibe still ships the
policy behind `smart_approve_available`, which the settings turn on.

## Antigravity

Gemini 4 Hydrogen, in `auto` mode inside the terminal sandbox, with deny and ask lists. Paseo's
profiles set both the model and the mode. Antigravity has no compaction setting.

## OpenCode

Used strictly for OpenCode's built-in free models: `enabled_providers` locks it to `["opencode"]`
with no API keys for paid providers. Because the free lineup rotates, no model ID is pinned in the
config or the Paseo profile; pick a live free model via `/models` or Paseo's `list_models`. Auto
compaction is on (`keep.tokens: 15000`), and `permissions` enforces the shared deny/ask rules.

## Paseo: one place for all of them

Paseo runs agents from every harness, and lets one start another on any provider. Its profiles are
named `<role> · <provider>`, and each role has one per provider, in order of preference:

| Role | First | Then |
|---|---|---|
| `orchestrate` | Claude Opus | Codex GPT-6.2-Sol, Pi on Copilot GPT-6 Luna |
| `implement` | Codex GPT-6.2-Sol | Claude Sonnet, Pi on Copilot Kimi K3, Vibe |
| `review` | Codex GPT-6.2-Sol | Claude Opus, Pi on Copilot GPT-5.6 Luna, Antigravity |
| `explore` | Pi on Copilot MAI Code 1.1 Flash | Claude Haiku, Codex GPT-6-Luna, Antigravity, OpenCode (free models) |
| `local` | Pi on Ollama | |

When a provider runs out, the `dispatch` skill moves the work to the role's next profile, with
`paseo-handoff` if the agent had made progress. A Pi agent moves along its own failover chain
without a new agent.
