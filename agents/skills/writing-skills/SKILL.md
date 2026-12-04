---
name: writing-skills
description: "Create or edit a skill (SKILL.md), an agent file or AGENTS.md: frontmatter, description, invocation, layout, testing."
license: MIT AND Apache-2.0
disable-model-invocation: true
---

# writing-skills

How to write a skill for the harnesses this repository serves (Claude Code, Codex, Pi, Vibe,
Antigravity). The writing itself (pointers, information hierarchy,
completion criteria, leading words, pruning) is in
[references/writing-for-agents.md](references/writing-for-agents.md): read it before drafting
and again before you finish.

## Steps

1. Capture intent. If the conversation already shows the workflow ("turn this into a skill"),
   extract the tools, steps, corrections and formats from it first. Settle: what the skill
   makes the agent do, when it should fire, what it outputs, and how to tell it worked.
2. Look before asking: existing skills in `skills/`, the CLIs it uses (`--help`), the project's
   AGENTS.md. Ask the user only for decisions, through the `grill` skill when they branch.
3. Choose invocation and write the frontmatter (below).
4. Write the body: steps first, reference after, details behind pointers.
5. Test it (below), then prune with the reference's pruning rules.

Done when the frontmatter parses, every command in the skill ran with the flags it shows, and
the test prompts behave as intended.

## Frontmatter

```yaml
---
name: my-skill            # equal to the directory name; lowercase, digits, hyphens
description: Trigger words first, then what it does. Under 200 characters.
license: MIT              # keeps provenance with the file; harnesses ignore it
disable-model-invocation: true   # only for a skill the user invokes by name
---
```

- Quote a `description` that holds `: ` (`description: "Debug: …"`). Pi parses the frontmatter as
  strict YAML and skips the skill otherwise; Claude Code is lenient, so it would go unnoticed there.
- The skill ID is the directory name: `skills/<id>/SKILL.md`. Keep `name` equal to it; Pi and Codex
  refuse or rename a skill whose name differs or breaks the naming rule.
- Write only the keys of the Agent Skills format: `name`, `description`, `license`, `metadata`,
  `allowed-tools`, plus `disable-model-invocation`. Harness-specific keys go nowhere: the same file
  is read by every harness.
- `disable-model-invocation: true` takes the skill out of the prompt in Claude Code, Pi, Vibe and
  Antigravity. Codex reads only `agents/openai.yaml` beside `SKILL.md`, so a user-invoked skill
  also carries that file with `policy:` / `allow_implicit_invocation: false`; a check fails when
  the two disagree. A skill without a `description` is left out everywhere.
- Every other skill's description is in every prompt, on every turn. Keep it under 200
  characters, open with the words a user or task actually uses ("debug", "PDF", "flaky"),
  one trigger per distinct case, and no identity the body already carries.
- A skill names tools by what they do ("search the code", "run the tests"), not by one harness's
  tool name, unless it is about that harness.

### Model-invoked or user-invoked

- Model-invoked (default): the agent fires it from the description, and other skills can
  point at it. Costs a line of context on every turn. Pick it when the agent must reach the
  skill unprompted or another skill depends on it.
- User-invoked (`disable-model-invocation: true`): no context cost; only the user starting it by
  name reaches it, so the description becomes a one-line summary for a person.

Split one skill into two only when the new part has its own trigger word or another skill must
reach it on its own: each model-invoked skill adds a permanent description.

## Layout

```
skills/<id>/
  SKILL.md        steps and the reference every branch needs; aim under 200 lines
  references/     material only some branches need, one file per branch, linked from SKILL.md
  scripts/        code the skill runs rather than reads
```

Link each reference with the condition for reading it ("for a PDF, read references/pdf.md").
Give a reference over 300 lines a table of contents. Vendored files keep the upstream license
and a `VENDOR` file: URL, commit SHA, license, local edits.

## Style

Imperative steps. Explain why a rule exists instead of writing it in capitals: the model
generalises from the reason. State the behaviour wanted rather than the one banned. Use a
short example where a format matters.

## Testing

1. Write 2 or 3 prompts a real user would send, including one where the skill should not fire.
   Prompts must be substantive: a one-step task ("read this file") does not consult skills at all.
2. Run each prompt in a fresh `general` subagent, once with the skill available and once
   without, and compare what each did, not just the final answer.
3. Generalise from what went wrong. A fix that only helps the test prompts is overfitting;
   try a different framing or a leading word instead of another rule.
4. Look for work every run repeated, such as the same helper script written three times;
   bundle it in `scripts/`.
5. Repeat until the user is satisfied or the changes stop helping.
