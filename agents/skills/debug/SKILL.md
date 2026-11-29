---
name: debug
description: Debug, diagnose, broken, throwing, failing, flaky or slow. Builds a feedback loop, finds the root cause, proposes a fix and stops until the user approves it.
license: MIT
---

# debug

Debugging starts as INVESTIGATE (AGENTS.md section 1): find the root cause, propose the fix,
stop. Write the fix only after the user approves it, or when the request already asked for one.

Read `GLOSSARY.md` and the ADRs in `docs/adr/` near the code, if they exist. Redact secrets in
every command, output or artifact you show: write `<REDACTED>`, keep credentials in env vars.

## 1. Build a feedback loop

Most of the work is here. With a pass/fail signal that goes red on this bug, the cause follows;
without one, reading code will not find it. Ways to get one, in rough order:

1. A failing test at the seam that reaches the bug: unit, integration, e2e.
2. A curl or HTTP script against a running dev server.
3. A CLI run on a fixture input, diffed against a known-good output.
4. A headless browser script that asserts on DOM, console or network (`browser-check` skill).
5. A captured request, payload or event log replayed through the code path.
6. A throwaway harness: the smallest part of the system that runs the buggy path.
7. A fuzz loop over random inputs, for "sometimes wrong output".
8. `git bisect run` with a check script, when the bug appeared between two known states.
9. The same input through the old and new versions, outputs diffed.
10. A script that asks the user to perform a step and paste the result. Last resort.

Then tighten it: faster (narrow the scope, skip unrelated setup), sharper (assert the exact
symptom, not "did not crash"), deterministic (pin time, seed randomness, isolate the filesystem).
For a flaky bug, aim for a higher failure rate, not a clean repro: loop it 100 times, add load.

The loop is done when you have one command, already run, that drives the real code path, asserts
the user's symptom, gives the same verdict every run, and takes seconds. If you cannot build one,
say so, list what you tried, and ask for access to an environment that reproduces it, a captured
artifact (log, HAR, core dump), or permission for temporary instrumentation. No loop, no
hypotheses.

## 2. Reproduce and minimise

Confirm the loop shows the failure the user described, not a nearby one, and that it repeats.
Then cut inputs, callers, config and steps one at a time, rerunning after each cut, until every
remaining element is needed for the failure.

## 3. Hypothesise

List 3 to 5 ranked hypotheses before testing any. Each states a prediction: "if X is the cause,
changing Y makes the bug disappear". A hypothesis without a prediction is a guess; sharpen or
drop it. Show the list to the user; they may rule some out at a glance. Do not wait on it.

## 4. Instrument

Each probe tests one prediction; change one variable at a time. Prefer a debugger or REPL, then
targeted logs at the boundaries that tell hypotheses apart. Tag every debug log with one prefix,
such as `[DEBUG-a4f2]`, so cleanup is one grep. For a performance regression, measure a baseline
(`hyperfine`, a profiler, a query plan) and bisect instead of logging.

## 5. Report and stop

State the root cause, the evidence from the loop, and the proposed fix. Note whether a regression
test can sit at a seam that exercises the real bug pattern; if none exists, say so, as that is a
finding about the code. Then stop and wait.

## 6. After approval: fix and clean up

1. Turn the minimised repro into a failing test at that seam and watch it fail.
2. Apply the fix and watch the test pass.
3. Rerun the loop from step 1 on the original, unminimised scenario.
4. Remove every tagged debug log (`rg '\[DEBUG-a4f2\]'`) and throwaway harness.
5. Name the confirmed hypothesis in the commit message.
