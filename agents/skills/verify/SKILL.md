---
name: verify
description: "Before claiming work is done, fixed or passing, or before a commit or PR: run the command that proves it and read the output. Evidence before claims."
license: MIT
---

# verify

A claim of done, fixed or passing needs a command run in this turn whose output you read.
A run from earlier, a subagent's report or "it should work" is not evidence.

## Before any success claim

1. Name the command that proves the claim.
2. Run all of it, fresh.
3. Read the output: exit code, failure count, warnings.
4. If it confirms the claim, state the claim with the evidence. If not, state the actual status
   with the evidence.

## What proves what

| Claim | Proof | Not proof |
|---|---|---|
| Tests pass | test run, 0 failures | an earlier run, "should pass" |
| Linter clean | linter output, 0 errors | a partial check |
| Build succeeds | build exits 0 | linter passing |
| Bug fixed | the original symptom no longer reproduces | the code changed |
| Regression test works | it fails with the fix reverted, passes with it | it passes once |
| Subagent finished | the diff shows the change | the agent says so |
| Requirements met | each requirement checked against the result | tests passing |

## Signs you are about to skip it

- "should", "probably", "seems to" in your draft
- reporting success before the command finished
- committing or opening a PR without a run since the last edit
- trusting a partial check because the full one is slow

When a check cannot run here, say which one and why, and do not claim the result.
