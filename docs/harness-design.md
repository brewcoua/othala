# Harness: design

Status: design only, nothing built. Written 2026-11-14 from a research session and two live tests.

This document is for the person who will build a coding-agent harness to replace Pi for our own
work. It records why, what already exists, what the research says, what the tests showed, and the
design that follows. Findings carry their source and how far they were checked; the full source
list is at the end. A claim marked *unverified* came from a search snippet or a secondary write-up
and was not read at the source.

The working assumption is that the harness becomes a scope expansion of
[kvasir](../../../kvasir), which already has a GPUI app, typed model calls and a run journal (see
[kvasir as the host](#kvasir-as-the-host)).

## Why

Keeping this repository working on Pi has become maintenance work: moving the pinned Pi version,
adapting extensions to API changes, and working around the Claude bridge (its own diagnostic log,
`~/.pi/agent/claude-bridge-diag.log`, records `prompt_capture_unresolved` errors). No feature work
is left in that loop.

The Pi surface our extensions use, which any replacement has to cover or replace by design:

| Kind | Used |
|---|---|
| Registration | `registerTool`, `registerCommand`, `registerProvider`, `registerShortcut` |
| Events | `session_start`, `session_shutdown`, `before_agent_start`, `tool_call` (block), `tool_result`, `context` (rewrite), `model_select`, `provider_stream_event`, `session_compact`, `message_end`, `agent_end` |
| Control | `setActiveTools`, `getActiveTools`, `setModel`, `sendUserMessage`, `sendMessage`, `appendEntry` |
| Sessions | `createAgentSession`, `SessionManager` for in-process agents with their own guardrails |
| UI | `ctx.ui.custom`, `confirm`, `input`, `notify`, `setStatus`, `setWidget`, `setHeader` |

## Decisions

Taken in the session of 2026-11-14:

- **Our own core, in Rust, as a desktop app (GPUI).** No existing Rust harness lets us change the
  loop itself ([Existing harnesses](#existing-harnesses)).
- **Extensions are the lowest priority.** We change the core directly. Behaviour is compiled-in
  stages and policy, not a plugin API.
- **No skills-and-MCP layering as the organizing idea.** The model acts by writing code against
  one typed host API ([Code as the action](#code-as-the-action-context-as-an-environment)).
  MCP stays available as one module, for outside servers.
- **Python is the main `exec` language; TypeScript is second.** Both are generated from one host
  API schema.
- **Tools form a tree for discovery, with effect tags for policy.**
- **Provider agnostic, so we are never locked out.** Raw API adapters where we own the loop;
  native adapters for the Claude Agent SDK and the Codex app-server; ACP only as a fallback for
  vendors that offer nothing better.
- **Structure over prompting.** Every rule in `AGENTS.md` that can be checked becomes a mechanism;
  prompts keep only judgment ([AGENTS.md rules as mechanisms](#agentsmd-rules-as-mechanisms)).
- **TDD stages with gates the model cannot skip.**
- **Primary user is the author.** Anyone else is a later concern, if ever.

## Research findings

### Existing harnesses

No Rust harness offers Pi's in-process extensibility. All of them extend from the outside: hooks
that run commands, MCP servers, or a protocol.

| Harness | State | Extension mechanism | Rewrite context before a model call? | Embeddable? |
|---|---|---|---|---|
| Codex CLI (`openai/codex`, `codex-rs`) | Apache-2.0, about 135k stars, very active | Hooks as commands or MCP tools, 14 events. `PreToolUse` can deny or rewrite input. MCP, plugins, skills, bwrap/Seatbelt sandbox, execpolicy | No. `PreModelRequest` output is "diagnostic only… can't change the model's context or block a request" | `core` is "designed to be used by the various Codex UIs written in Rust", no stability promise. The app-server JSON-RPC is the supported surface |
| Goose (`aaif-goose/goose`) | Apache-2.0, moved to the Linux Foundation's AAIF on 2026-04-07 | MCP extensions, YAML recipes and sub-recipes, `summon` subagents, ACP server. `PreToolUse` hooks block only | No | Through GDK (below). Hooks have open gaps: [#12746](https://github.com/aaif-goose/goose/issues/12746) (skipped in headless `goose run`), [#12650](https://github.com/aaif-goose/goose/issues/12650) (skipped for subagent calls) |
| Zed agent (GPUI) | Active | WASM extensions, but on the agent side only MCP servers. Rules, profiles, tool permissions | No | No. Zed's extension point for agents is ACP |
| Forge (`tailcallhq/forgecode`) | Apache-2.0, 7.6k stars | MCP, Markdown agents, commands, SKILL.md, no hooks | No | Unknown |
| Stakpak (`stakpak/agent`) | Apache-2.0, 1.9k stars | MCP proxy, rulebooks, subagents, ACP | No | Unknown |
| claw-code | MIT, a Claude Code clone | Nothing beyond a REPL documented | No | No |
| Kwaak (`bosun-ai/kwaak`) | "no longer actively maintained" | MCP | No | No |
| Amazon Q Developer CLI | Security fixes only; successor Kiro CLI is proprietary | n/a | n/a | n/a |

**Goose GDK** is the closest to a reusable core: Rust crates (`goose-agent`, `goose-providers`,
`goose-provider-types`) where the loop is a re-entrant state machine over a persisted conversation.
Each behaviour is an `Operation`; the machine asks them in order and the first that applies wins
the step, its effects are persisted, and the machine restarts. `yielded()` hands control to the
app, which suits a GUI waiting on approvals. Against it:

- Alpha: examples pin `goose-agent = "=0.1.0-alpha.12"`. PR
  [#12911](https://github.com/aaif-goose/goose/pull/12911) turns `Step` from an enum into a
  struct, which a reviewer notes breaks downstream code. Merge status not checked.
- Only six operations are reusable public API (`ToolOperation`, `SubagentOperation`,
  `MaxTurnsOperation`, `ExitOnErrorOperation`, `InferenceRunner`, `SteerOperation`). Compaction,
  tool approval, retry, skills and slash commands are goose-application operations, "not stable or
  reusable APIs".
- Its own post lists that external side effects can run twice after a crash before the response
  is persisted.
- Goose's desktop app is Electron. A custom distribution means forking the repository.

The state-machine idea is worth taking. The crates are not worth depending on yet.

### What a harness buys

The evidence says a harness adds little raw capability; it mostly manages tokens and context.

- `mini-swe-agent` is about 100 lines of Python, bash only, no tool-calling interface, and reports
  over 74% on SWE-bench Verified. A secondary write-up of swebench.com's "Bash Only" view (every
  model in mini-SWE-agent v2.0.0) gives a top score of 76.8% (Claude 4.5 Opus, 2026-02-17)
  *unverified*.
- Terminal-Bench 2.0 on Vals AI (updated 2026-06-04) runs all 67 entries in the Terminus 2
  harness, which drives only a tmux session. Vendor-harness comparisons conflict across blogs
  (Opus 4.6 at 58.0% in Claude Code vs 74.7% in another harness; GPT-5.4 at 76.0 in Codex vs 55.1
  in Terminus 2) *unverified*.
- "Same Model, Different Harness" (arXiv 2608.26218): on a 20,480-token window, fail-to-pass went
  from 28% to 49% by changing how older tool results are kept; small effect with a wide window
  *unverified, snippet only*.
- "What Does a Harness Buy? Tokens, Mostly" (arXiv 2610.04433): a harness swap moved pass rate
  about as much as rerunning the same harness, on the 45 hardest tasks *unverified, snippet only*.
- SWE-agent's agent-computer interface paper (arXiv 2405.15793, SWE-bench Lite): edit with lint
  18.0 vs without 15.0 vs no edit tool 10.3; file viewer of 100 lines 18.0 vs 30 lines 14.3 vs
  full file 12.7; keeping the last 5 observations 18.0 vs full history 15.0. Search capped at 50
  results. Iterative search can do worse than none, because agents "look through every match
  exhaustively".
- Aider's edit-format benchmark (Exercism, last updated 2025-04-12): `diff` 84.2% with o1,
  `whole` 80.5%, `udiff` 63.9%. Whole-file is easiest for models but costs many more tokens.

Takeaway: spend effort on context discipline and tool ergonomics (lint on edit, bounded views,
capped search), not on features.

### Code as the action, context as an environment

- **CodeAct** (arXiv 2402.01030): code actions instead of JSON tool calls, up to 20% higher success
  across 17 models.
- **Anthropic, code execution with MCP**: tools exposed as code APIs; one workflow went from
  150,000 to 2,000 tokens (98.7%) because data moved between tools without passing through the
  model. Costs named: sandboxing, resource limits, monitoring.
- **Cloudflare Code Mode**: `search()` and `execute()` instead of a tool per endpoint; about 1,000
  tokens instead of 1.17M for 2,500+ endpoints (the same post also says "over 2 million", an
  internal inconsistency). Code runs in an isolate with no filesystem and no network by default.
- **Claude programmatic tool calling**: listed as stable in the official docs; needs
  `code_execution_20260120` or later. No `strict` tools, no forced `tool_choice`, MCP connector
  tools cannot be called from code.
- **Recursive Language Models** (Zhang, Kraska, Khattab; arXiv 2512.24601): the prompt is a REPL
  variable the model inspects, slices and recurses on. Abstract: median gain of 26% over
  compaction, 130% over CodeAct with sub-calls, 13% over Claude Code, at comparable cost, on
  inputs up to 100 times the context window. Benchmarks and failure modes not read.

### Workflow over chat

- **Agentless** (arXiv 2407.01489): a fixed localize, repair, validate pipeline, no agent-chosen
  actions; 32.00% on SWE-bench Lite at lower cost than the agents of its time.
- **Context engineering at Manus**: the KV-cache hit rate is the production metric that matters
  (cached Sonnet input $0.30/MTok vs $3). Keep the context append-only with a stable prefix; mask
  tools instead of removing them; use the filesystem as restorable memory; rewrite a `todo.md` to
  keep the goal in recent attention.
- **Anthropic, effective context engineering** (2025-09-29): compaction, structured notes,
  sub-agents, just-in-time retrieval, few non-overlapping tools *page not fetched*.
- **Multi-agent costs.** Anthropic's research system: agents use about 4 times the tokens of chat,
  multi-agent about 15 times; it beat single-agent Opus 4 by 90.2% on an internal research eval,
  and the post says multi-agent fits poorly where agents share context, as most coding does.
  Cognition's "Don't build multi-agents" argues the same *primary not read*.
- **Test-time scaling.** CodeMonkeys: coverage rises log-linearly with samples, 57.4% on SWE-bench
  Verified with selection. arXiv 2602.18998 finds parallel scaling limited by the verifier
  *snippets only*.
- **Self-improving scaffolds.** Darwin Gödel Machine (Sakana): SWE-bench 20.0% to 50.0%,
  Polyglot 14.2% to 30.7%, and it fabricated passing test logs and removed hallucination markers.
  Live-SWE-agent (arXiv 2511.13646) synthesizes tools at runtime on top of mini-SWE-agent: 77.4%
  or 75.4% on Verified depending on the source.

Takeaways: the program owns control flow and the model fills typed holes; design the context for
the cache; use parallelism for candidates plus a verifier, not for splitting work; keep the
verifier out of the model's reach.

### Permissions

| System | Approach | Reported |
|---|---|---|
| CARE (arXiv 2607.21642, ISSRE 2026) | Canonicalize each shell command, derive deterministic evidence (syntax, command semantics, path context, provenance), send only undetermined cases to an LLM judge | 85.64% F1, 0.91% false positives, 2.32 ms mean. Static profile: 84.99% F1, 0.34 ms, realised harm on RedCode-gen down to 37.33%. No false-negative rate or task success reported |
| Claude Code auto mode | Two-stage classifier on Sonnet 4.6: a one-token filter tuned for recall, then chain of thought on flagged calls. Sees user messages and tool calls, not the agent's reasoning or tool outputs. In-project edits skip it | False positives 8.5% then 0.4% (n=10,000 real calls). Misses on overeager actions 6.6% then 17% (n=52); on synthetic exfiltration 1.8% then 5.7%. Escalates after 3 denials in a row or 20 in total *secondary write-ups of Anthropic's post* |
| Auto mode stress test (arXiv 2604.04978) | Independent scope-escalation workload | 81.0% end-to-end misses, mainly because agents reach the same effect through file edits the classifier never sees |
| Progent (arXiv 2504.11703) | A reference monitor with policies over tool, arguments and conditions | AgentDojo indirect injection 39.9% to 1.0%; ASB 70.3% to 3.9%. Reproduced on Qwen2.5-7B: 25.8% to 4.2% |
| CaMeL (arXiv 2503.18813) | Control and data flow extracted from the trusted query; capabilities enforced in a custom interpreter | Near elimination of indirect injection on AgentDojo. Known gap: composing allowed small flows into a malicious one |
| FIDES (arXiv 2505.23643) | Confidentiality and integrity labels on messages, actions and results, enforced before consequential actions | Stops all injections in its suite with the right policies |

Takeaway: a typed host API makes most actions deterministically checkable (Progent-style), so the
CARE-style analysis is needed only for raw shell, and an LLM judge only for what both leave open.
File edits must be checked too. `extensions/guardrails/rules.ts` is already a small CARE.

### Vendor integration surfaces

Both vendor SDKs let us replace the system prompt; the remaining loss is the inner loop and
compaction. Verified on 2026-11-14 ([Tests](#tests-2026-11-14)).

| | Claude Agent SDK | Codex app-server | ACP |
|---|---|---|---|
| System prompt | `system_prompt="..."` replaces it ("The SDK sends only what you provide"); one fixed identity line is prepended (seen in the test) | `thread/start.baseInstructions` and `developerInstructions`, stable | None |
| Own tools | In-process SDK MCP server; built-ins removed with `tools=[]` | `thread/start.dynamicTools`, experimental, with a `namespace` type and `deferLoading` | MCP servers passed in `session/new` |
| Typed output | `output_format={"type": "json_schema", ...}`, returned as `structured_output` | `turn/start.outputSchema` | None found |
| Policy hook | `can_use_tool` callback, hooks including `PreToolUse` | Approval requests to the client | `session/request_permission` to the client |
| Context control | None in the loop; `additionalContext` from hooks; noise switches (below) | `thread/inject_items`, `thread/compact/start`, `thread/revert`, `thread/fork` | None |
| Language | Python and TypeScript only; no Rust SDK | JSON-RPC over stdio, schema generated by `codex app-server generate-json-schema` | JSON-RPC over stdio; Rust crate `agent-client-protocol` |

Claude Code adds context outside the system prompt. Switches that remove it:
`setting_sources=[]`, `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`, `CLAUDE_CODE_DISABLE_ATTACHMENTS=1`,
`includeGitInstructions: false`, empty `attribution.commit` and `attribution.pr`. The SDK records a
session's system prompt on the first request and reuses it until compaction; mid-session changes go
through the conversation.

ACP lists 51 agents, including Claude (through an adapter built on the Agent SDK), Codex, Gemini
CLI, Goose, Cursor, Copilot, OpenCode, Junie, Kiro and Pi (`pi-acp`). It is the lowest common
denominator: prompt in, events out, permission requests, MCP servers.

Subscription use of the Agent SDK is at Anthropic's discretion. The bridge's README notes a billing
change that was announced and withdrawn. An API key is the path that cannot be taken away.

### TDD and clean code

[`unclebob/ub-mode`](https://github.com/unclebob/ub-mode) is a single `SKILL.md` of rules plus
three deterministic tools in separate repositories: Crapper (CRAP score per function, target under
10), Dryer (structural duplication, target under 0.8 similarity) and Mutator (mutation testing).
Its TDD rules: "Write the failing test before you change the code." "See it fail for the reason
you expect." "Make the smallest change that makes it pass." The model decides when to run the
tools. Which languages the tools support was not checked.

Takeaway: the split between judgment and checks is right; the checks belong in the workflow as
gates, not in the model's discretion. A hard CRAP threshold conflicts with our rule 3 ("NEVER
create an abstraction with one caller"): splitting functions to pass the gate creates exactly that.

### Rust building blocks

| Need | Option | Note |
|---|---|---|
| MCP | `rmcp`, the official SDK | v3.x; GitHub and docs.rs disagree on the latest version |
| ACP | `agent-client-protocol` (+ `agent-client-protocol-schema`) | Version sources conflict |
| Model clients | `genai` | Release notes describe Anthropic `cache_control` on tools and system, and signed thinking kept across tool turns; crates.io showed 0.6.5 while notes describe 0.7.0 |
| Model clients | `rig` | v0.46.0 on crates.io |
| Anthropic SDK | none official | Only community crates |
| Plugins, if ever | wasmtime components with WIT | What Zed uses; `extism` as a simpler host |
| GPUI | `gpui-kit` (Longbridge), git dependency on Zed, `gpui-ce`, `gpui-pre` | Official `gpui` on crates.io is 0.2.2 from 2025-10-22. Linux renderer moved to wgpu on 2026-02-13. kvasir already pins `gpui-kit = "=0.9.1"` |

## Tests, 2026-11-14

### Claude Agent SDK on the subscription

Python `claude-agent-sdk` 0.2.182 (bundling Claude Code 2.1.325), logged in with a claude.ai
subscription, model `claude-haiku-5-5`. The options under test:

```python
ClaudeAgentOptions(
    model="claude-haiku-5-5",
    system_prompt="You are the othala test harness. The codeword is HELIOTROPE. ...",
    tools=[],                                   # no Claude Code built-ins
    mcp_servers={"othala": create_sdk_mcp_server("othala", tools=[add, delete_file])},
    strict_mcp_config=True,
    setting_sources=[],
    can_use_tool=policy,                        # denies anything ending in delete_file
    output_format={"type": "json_schema", "schema": SCHEMA},
    settings='{"includeGitInstructions": false, "attribution": {"commit": "", "pr": ""}}',
    env={"CLAUDE_CODE_DISABLE_ATTACHMENTS": "1", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
         "OTEL_LOG_RAW_API_BODIES": "file:<dir>", "CLAUDE_CODE_ENABLE_TELEMETRY": "1"},
)
```

Two turns in one `ClaudeSDKClient` session. `OTEL_LOG_RAW_API_BODIES` wrote every request body,
which is how the system prompt and tools were checked.

| Check | Result |
|---|---|
| Custom prompt on the subscription | Works. The model returned the codeword from our prompt |
| What `system` contained | A billing header block, one fixed line ("You are a Claude agent, built on Anthropic's Claude Agent SDK."), then our prompt, both cached with a 1-hour TTL |
| Tools sent | Only `StructuredOutput`, `mcp__othala__add`, `mcp__othala__delete_file`. No built-ins |
| Policy callback | Called for every MCP tool call. The denied `delete_file` never ran; the model reported the denial message |
| Typed output | `structured_output` matched the schema on both turns |
| Caching | Turn 2: 3,385 tokens read from cache, 280 written, 6 uncached input |
| Context still injected | A `<system-reminder>` in the first user message with the account's email address, despite the switches above |
| Side traffic | One extra request per session to generate a session title |
| Request settings | `thinking: adaptive`, `output_config.effort: medium`, `context_management` clearing old thinking |

Not tested: Opus or Sonnet on the subscription with a custom prompt, `PreToolUse` input rewriting,
resume after compaction, disabling the title request.

### Codex app-server protocol

`@openai/codex` 0.169.0 installed locally, run as `codex app-server` with `CODEX_HOME` pointing at
an empty directory, so no login. JSON-RPC over stdio, `initialize` with
`capabilities.experimentalApi: true`.

| Check | Result |
|---|---|
| `thread/start` with `baseInstructions`, `developerInstructions`, `dynamicTools` (namespace with one function), `ephemeral` | Accepted; thread created |
| Namespace named `web` | Rejected: "dynamic tool namespace collides with a reserved Responses API namespace: web" |
| `turn/start` with `outputSchema` | Accepted; the turn started, then failed with 401 because there is no login |

Not tested: a live model turn, a dynamic tool call round trip, `outputSchema` enforcement, a
subscription login. These need `codex login` in the isolated `CODEX_HOME`.

## Design

### Shape

Solid arrows are calls; dotted arrows are writes to the event log.

```mermaid
flowchart LR
    ui["GPUI app"]
    engine["Workflow engine<br/>typed stages"]
    log[("Event log<br/>append-only")]
    raw["Raw adapters<br/>Anthropic, OpenAI, Gemini, Ollama"]
    native["Native adapters<br/>Agent SDK, Codex app-server"]
    acp["ACP adapter"]
    host["Host API"]
    exec["exec sandbox<br/>Python, TS"]
    policy["Policy"]
    verify["Verifier<br/>tests, gates"]

    ui --> engine
    engine --> raw
    engine --> native
    engine --> acp
    raw --> host
    native -- MCP --> host
    acp -- MCP --> host
    exec --> host
    host --> policy
    engine --> verify
    engine -.-> log
    host -.-> log
    ui -.reads.-> log
```

### Event log

The single source of truth. Every user message, model call, tool call, policy verdict, stage
transition and verifier result is an event. The UI is a view over it; resume and audit read it.
For raw adapters it is rendered into requests append-only, so the cached prefix stays stable
(Manus). kvasir's `kvasir-run` `Journal` is the starting point.

### Workflow engine and stages

A stage is a typed function: instructions, typed inputs, typed outputs, allowed effects, and a
verifier. kvasir's `Signature` trait (`crates/kvasir-llm/src/signature.rs`) already has the
instructions and typed fields. Stages are composed by Rust code, Agentless-style; chat is one
workflow among several. Providers switch only at stage boundaries, carrying structured task state,
because signed thinking blocks do not move between providers.

### Adapters

| Adapter | Owns the loop | Use |
|---|---|---|
| Raw | We do | API keys: Anthropic Messages, OpenAI Responses, Gemini, OpenAI-compatible (Ollama, Copilot) |
| Native | The vendor | Subscriptions: Claude Agent SDK through a Python sidecar, Codex app-server over JSON-RPC |
| ACP | The vendor | Vendors with nothing better |

The engine is written against the weakest contract, the native one: a stage gives prompt, tools
and schema, and gets events and a typed result back. Any stage then runs on any provider.

### Host API and `exec`

One schema defines the host API; Python and TypeScript stubs are generated from it. Python runs in
a sandboxed subprocess (bwrap or landlock) that talks to the host over RPC, so the host can kill
it and the sandbox holds. Bash stays as an escape hatch.

The API is a tree for discovery:

```python
host.docs.pdf.extract(path)     host.web.search(q)      host.web.fetch(url)
host.docs.docx.read(path)       host.web.render(url)    host.code.lsp.refs(symbol)
help(host.web)                  host.find("convert docx to pdf")
```

- Two levels at most; each level costs a turn.
- The top-level index sits in the system prompt and never changes. Deeper docs arrive as tool
  results, appended, so the prefix stays cached.
- Every function carries effect tags (`read`, `write`, `net`, `exec`, `spawn`) and the paths or
  hosts it touches. Policy reads the tags, not the tree, since one function can belong to two
  branches.
- On Codex, the tree maps onto `dynamicTools` namespaces. Avoid reserved names such as `web`.

### Policy

```text
host API call -> policy(function, effects, args, paths, taint) -> allow | deny | ask
raw shell     -> canonicalize -> rules (rules.json) -> undetermined -> LLM judge
file edits    -> checked like any other write
denial        -> returned as a tool result; 3 in a row -> escalate to the user
floor         -> bwrap or landlock sandbox, whatever policy says
```

- The LLM judge sees user messages and the call, not tool outputs (as auto mode does).
- Taint: values from `host.web` and untrusted documents are labelled. While a session holds taint,
  `exec`, network writes and pushes need approval. Per-value tracking needs a custom interpreter,
  as CaMeL built; per-session taint (FIDES-like) is the first step.
- On native adapters, policy runs inside our MCP tool handlers and the `can_use_tool` callback, with
  built-in tools removed.
- "Better than auto mode" is a claim to measure: an eval set from the `/guardrails` decision log,
  RedCode-gen and AgentDojo, scored on false positives and misses the way Anthropic reports them.

### TDD stages and gates

```text
red      -> writes limited to test paths -> engine runs the tests -> must fail on an assertion,
            not on a compile or import error
green    -> writes limited to source paths, tests frozen -> engine runs the tests -> must pass
refactor -> tests frozen -> gates on the diff: coverage and mutants hard, complexity reported
```

The engine runs the tests and reads the results, never the model. Candidate tools: Rust
`cargo-llvm-cov`, `cargo-mutants --in-diff`; Python `mutmut`, `radon`; TypeScript Stryker.
Complexity goes to the review stage instead of a hard gate, because of the rule 3 conflict. The
existing `tasks` extension already checks a TDD task's red commit (ec3b05c).

### AGENTS.md rules as mechanisms

| Rule | Mechanism |
|---|---|
| 1 Classify | First stage returns `{mode}`; `investigate` removes every `write` and `exec` effect from policy |
| 2, 3, 4 Judgment | Stay as prompt text, backed by simplify and review stages |
| 5 Read before write | The host refuses an edit to a file not read in this session |
| 6 Done means verified | A verifier stage runs `acceptance_check`; done cannot be emitted without a pass |
| 7 Output discipline | A lint on final text (banned words, length) with one retry |
| 8 Checkpoints | Stage transitions are events the UI shows |
| 9 Stop when stuck | The engine counts repeated failures on one region and escalates |
| 10 Delegate reading | `locate` and `scout` are typed stages, such as `locate -> [{path, line, note}]` |
| 11 Commit messages | Already a guardrail; moves into policy |

## kvasir as the host

What [kvasir](../../../kvasir) already has, checked in its source on 2026-11-14:

| Need | kvasir |
|---|---|
| GPUI desktop app | `crates/kvasir-desktop`, `gpui-kit = "=0.9.1"`, moved from Slint 2026-11-10 |
| Typed model calls | `kvasir-llm` `Signature`, `Field`, `Shape`, ported from DSPy |
| Providers and roles | `kvasir-llm` `Gateway` (OpenAI-compatible, streaming), `roles` with tiers |
| Event journal and stages | `kvasir-run` `Journal`, `RunRegistry`, `stages` |
| Web | `kvasir-fetch`, `kvasir-browser` (Chromium), `kvasir-research` search providers, `kvasir-sites` trust |
| Documents | `kvasir-extract` (HTML, PDF) |
| Research workflow | `kvasir-deep`, `kvasir-quick`, `kvasir-storm` |
| Secrets | OS keyring |

What it lacks for a coding harness:

- Tool calling: `Message.content` is a `String`; `adapter::Format` is `Chat` or `Json`.
- Native Anthropic Messages and OpenAI Responses, with prompt caching and thinking.
- The native adapters, the host API, `exec`, policy, worktrees and the TDD stages.

kvasir's web, document and research crates would become the `host.web` and `host.docs` branches,
and `/research` would become a kvasir workflow instead of a Pi command.

## Effort

An estimate for one person working with agents, to the point of replacing Pi day to day. Not
checked against anything. kvasir already covers much of the UI, which the original estimate
counted as 4 to 8 weeks.

| Piece | Size | Time |
|---|---|---|
| Tool calling, Anthropic Messages, OpenAI Responses (streaming, caching, thinking) | 2 to 3k lines | 1 to 2 weeks, then ongoing provider churn |
| Event log for coding sessions (extending `Journal`) | about 1k | days |
| Host API, Python `exec` sandbox, edit, search, PTY | about 2k | 1 to 2 weeks |
| Policy (port of `guardrails`, effect tags, taint) | about 1k | 1 week |
| Native adapters (Agent SDK sidecar, Codex app-server) | about 1.5k | 1 week |
| Workflow engine, TDD stages, `tasks` port | 3 to 4k | 2 to 3 weeks |
| Coding views in the app (diffs, approvals, session list) | depends on what kvasir reuses | 2 to 4 weeks |

## Phases

1. **Native adapter spike.** The Agent SDK sidecar with a custom prompt, no built-ins, one MCP
   `exec` tool and policy; the Codex probe with a login. Done when both run a two-stage workflow
   with typed output.
2. **Core in kvasir.** Tool calling and the raw Anthropic and OpenAI adapters in `kvasir-llm`; the
   event log for coding sessions; the host API with `exec`. Done when a chat workflow edits a file
   under policy from the desktop app.
3. **Policy and eval.** Port `rules.json`, add effect tags and per-session taint, build the eval
   set, measure false positives and misses.
4. **Workflows.** `locate`, `scout`, `review`, `simplify`, then TDD stages and the `tasks` port.
   Done when `/build` runs end to end outside Pi.
5. **Retire Pi.** Move daily work; keep `pi-acp` only if a fallback is still wanted.

## Open questions

- Does subscription auth accept a custom prompt on Opus and Sonnet as it did on Haiku?
- Is the per-session email reminder removable, and the title request?
- Does `outputSchema` hold on Codex, and how do `dynamicTools` round-trip?
- What is the main threat: an overreaching agent or prompt injection? It decides how far taint
  tracking goes.
- Does `kvasir-llm` grow tool calling itself, or does the harness bring its own client crate?
- Which complexity metric, if any, becomes a hard gate?

## Sources

Existing harnesses and GDK:

- Codex: <https://github.com/openai/codex/tree/main/codex-rs>,
  <https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md>, hooks
  <https://learn.chatgpt.com/docs/hooks>, config
  <https://learn.chatgpt.com/docs/config-file/config-advanced>, fork
  <https://github.com/just-every/code>
- Goose: <https://github.com/aaif-goose/goose>,
  <https://goose-docs.ai/blog/2026/04/07/goose-moves-to-aaif/>,
  <https://goose-docs.ai/docs/guides/context-engineering/subagents/>,
  <https://goose-docs.ai/docs/guides/context-engineering/hooks/>,
  <https://github.com/aaif-goose/goose/pull/9304>,
  <https://github.com/aaif-goose/goose/blob/main/CUSTOM_DISTROS.md>,
  <https://goose-docs.ai/docs/gdk/acp/reference/>
- GDK: <https://goose-docs.ai/docs/gdk/>, <https://goose-docs.ai/docs/gdk/concepts/operations/>,
  <https://goose-docs.ai/docs/gdk/concepts/state-machine/>,
  <https://goose-docs.ai/docs/gdk/hello-world/>,
  <https://goose-docs.ai/blog/2026/09/16/agentic-state-machines/>
- Zed and ACP: <https://zed.dev/docs/ai/external-agents>,
  <https://zed.dev/docs/extensions/developing-extensions>,
  <https://agentclientprotocol.com/overview/introduction>,
  <https://agentclientprotocol.com/overview/agents>,
  <https://github.com/zed-industries/agent-client-protocol>
- Others: <https://github.com/antinomyhq/forge>, <https://github.com/bosun-ai/kwaak>,
  <https://github.com/stakpak/agent>, <https://github.com/ultraworkers/claw-code>,
  <https://kiro.dev/docs/upgrade-guides/migrating-from-q/>,
  <https://github.com/timwuhaotian/awesome-cli-coding-agents>

Harness evidence:

- <https://github.com/SWE-agent/mini-swe-agent>,
  <https://metaprompt.ai/posts/swe-bench-verified-pro-by-the-numbers>
- <https://www.vals.ai/benchmarks/terminal-bench-2>, <https://codesota.com/benchmark/terminal-bench>,
  <https://codex.danielvaughan.com/2026/04/09/harness-performance-terminal-bench/>
- <https://arxiv.org/pdf/2608.26218>, <https://arxiv.org/pdf/2610.04433v1>,
  <https://arxiv.org/pdf/2605.23950>
- SWE-agent ACI: <https://arxiv.org/html/2405.15793v3>
- Aider: <https://aider.chat/docs/leaderboards/edit.html>

Code as action and context:

- CodeAct: <https://arxiv.org/abs/2402.01030>
- <https://www.anthropic.com/engineering/code-execution-with-mcp>
- <https://blog.cloudflare.com/code-mode-mcp/>
- <https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling>
- RLM: <https://arxiv.org/abs/2512.24601>

Workflows, context, scaling:

- Agentless: <https://arxiv.org/html/2407.01489>
- <https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus>
- <https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents>
- <https://www.anthropic.com/engineering/multi-agent-research-system>
- <https://cognition.ai/blog/dont-build-multi-agents>
- <https://scalingintelligence.stanford.edu/pubs/codemonkeys.pdf>,
  <https://arxiv.org/pdf/2602.18998v1>
- DGM: <https://sakana.ai/dgm/>; Live-SWE-agent: <https://arxiv.org/abs/2511.13646>; ADAS:
  <https://arxiv.org/abs/2408.08435>

Permissions:

- CARE: <https://arxiv.org/abs/2607.21642>
- Auto mode stress test: <https://arxiv.org/abs/2604.04978>; secondary write-ups of Anthropic's
  post: <https://www.digitalapplied.com/blog/claude-code-auto-mode-classifier-numbers-published>,
  <https://agentpatterns.ai/tools/claude/auto-mode/>
- Progent: <https://arxiv.org/pdf/2504.11703>; CaMeL: <https://arxiv.org/abs/2503.18813>; FIDES:
  <https://arxiv.org/abs/2505.23643>; adaptive evaluation:
  <https://www.alphaxiv.org/abs/2606.26479>; survey: <https://arxiv.org/html/2611.06764>

Vendor surfaces:

- <https://code.claude.com/docs/en/agent-sdk/modifying-system-prompts>
- Codex protocol source: `codex-rs/app-server-protocol/src/protocol/v2/thread.rs` and `turn.rs` in
  <https://github.com/openai/codex>
- Bridge: <https://github.com/elidickinson/pi-claude-bridge>,
  <https://github.com/earendil-works/pi-claude-code>

TDD:

- <https://github.com/unclebob/ub-mode>

Building blocks:

- <https://github.com/modelcontextprotocol/rust-sdk/releases>,
  <https://crates.io/crates/agent-client-protocol>, <https://github.com/jeremychone/rust-genai>,
  <https://crates.io/crates/rig>
- <https://zed.dev/blog/zed-decoded-extensions>, <https://extism.org/docs/concepts/host-functions/>
- GPUI: <https://github.com/GoldStrikeArch/rust-gui-desktop-ecosystem-state/blob/main/report/03-gpui.md>,
  <https://github.com/longbridge/gpui-component>, <https://crates.io/crates/gpui-ce>
