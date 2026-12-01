---
name: run-tests
description: "Run a test suite or one test with quiet output: pytest, cargo, go, vitest, jest, node. Long suites run in the background."
license: MIT
---

# run-tests

Use the project's own test command first (`package.json` scripts, `Makefile`, `justfile`,
CI config): it carries the setup the suite needs. Add the quiet flags below to it.

| Runner | Quiet run | One test | Stop at first failure |
|---|---|---|---|
| pytest | `pytest -q --tb=short -rf` | `pytest -q path/test_x.py::test_name` | `-x`; `--lf` reruns last failures |
| cargo | `cargo test -q` | `cargo test -q test_name` | default; `--no-fail-fast` runs all |
| go | `go test ./... 2>&1 \| tail -40` | `go test -run '^TestName$' ./pkg/` | `-failfast` |
| vitest | `vitest run --reporter=dot` | `vitest run path/x.test.ts -t 'name'` | `--bail 1` |
| jest | `jest --silent` | `jest path/x.test.ts -t 'name'` | `--bail` |
| node | `node --test --test-reporter=dot` | `node --test --test-name-pattern='name'` | |

- Pipe long output through `tail -60`: failures and the summary are at the end.
- Machine-readable output where you need counts: `go test -json`, `jest --json`,
  `vitest run --reporter=json`.
- A suite that takes more than a minute: run it as a background shell command and keep
  working; you are notified when it ends. Do not poll it.
- Run one test while iterating; run the whole suite once before reporting.
- A failure unrelated to your change: rerun it once. If it fails again on the base commit
  too, report it as pre-existing instead of fixing it.
