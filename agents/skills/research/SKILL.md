---
name: research
description: Use when a broad question needs several independent perspectives, such as comparing technologies, weighing a design tradeoff, "what is the current state of X", or how part of the code came to be.
license: MIT
---

# research

Research by decomposition. Subagents on a cheaper model do the reading; you split the question well
and synthesize honestly. You run this yourself, so the split and the synthesis stay in one head. How
to start agents and pick their provider is in the `dispatch` skill.

## Loop

1. **Frame.** Restate the question in one line. Name what a good answer has to establish.
2. **Decompose.** Break it into three to six independent sub-questions, each answerable on its own.
   Deliberately include opposing framings: searching only "why X is good" returns one search's worth
   of consensus and calls it a finding.
3. **Dispatch.** Start one reader per sub-question, all at once, then end your turn; the results
   arrive as messages. Under Paseo, use an `explore` profile (a cheap provider); otherwise your
   harness's explore subagent. For what past changes to the same code went through, use
   `precedent` instead. Each prompt follows the contract below.
4. **Second round.** Only for what is genuinely unresolved, or where two findings contradict each
   other and it matters. Send the follow-up to the agent that found it rather than
   starting a new one: it keeps what it read. Two rounds is normally enough; three is the most.
5. **Synthesize.**

## Prompt contract

The subagent sees nothing but its prompt. Each one states:

```text
Question: <the one sub-question>. Answer only this; do not answer, conclude on, or recommend for
any larger question.
Sources: <official docs for a library or API first, then the project's repository or a spec; or
the paths to search>. Label a blog post as a secondary source.
Output, under 300 words:
FINDING: <the fact, stated plainly>
SOURCE: <url or path:line>
CONFIDENCE: high | medium | low - <one clause saying why>
Report a contradiction between two sources with both sources. Do not quote a version, signature or
default from memory. Stop after two rounds of searching. Close with
`GAPS: <what you could not establish>` or `NOT FOUND: <what you searched for, and where>`.
```

## Output

Structure first. Under 400 words unless the caller asked for depth.

- Lead with the answer: a table for a comparison, a short list for a survey, one sentence for a
  factual question.
- Then the reasoning, with each finding's source, a URL or `path:line`, inline.
- Then, always, a `Confidence and gaps` section.

Rules:

- ALWAYS carry the sources through. A claim no subagent attributed does not go in.
- ALWAYS present a disagreement as a disagreement, naming both positions and both sources. NEVER
  average two conflicting findings into one confident middle.
- ALWAYS mark as unverified anything resting on a single low-confidence finding, and say what would
  settle it.
- ALWAYS report what could not be found. A gap is a result.
- NEVER state a fact no subagent gave you. A belief you could not confirm is your prior, labelled
  so.
- NEVER pad the answer to look thorough.
