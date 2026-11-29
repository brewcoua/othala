---
name: gh-fix-ci
description: Failing GitHub PR checks, red CI, GitHub Actions logs. Finds the failing step and log snippet, proposes a fix plan, implements only after approval.
license: Apache-2.0
---

# gh-fix-ci

Find why a PR's GitHub Actions checks fail, propose a fix, and stop until the user approves it.
The `gh` commands are in the `forge` skill; this skill is the workflow.

## Steps

1. Check auth: `gh auth status`. If it fails, ask the user to run `gh auth login` with repo
   and workflow scopes.
2. Resolve the PR: the one the user gave, else the current branch's:
   `gh pr view --json number,url`.
3. Inspect the failing checks with the bundled script; it handles field drift in `gh` and
   falls back to job logs while a run is still in progress:
   ```sh
   python3 ~/.agents/skills/gh-fix-ci/scripts/inspect_pr_checks.py --repo . --pr <number-or-url> --json
   ```
   `--max-lines` and `--context` size the snippet. It exits non-zero while failures remain.
   Manual fallback:
   ```sh
   gh pr checks <pr> --json name,state,bucket,link,workflow
   gh run view <run-id> --log-failed | tail -100
   gh api repos/<owner>/<repo>/actions/jobs/<job-id>/logs | tail -100   # run still in progress
   ```
   The run ID is the number after `/runs/` in the check's `link`.
4. A check whose `link` is not a GitHub Actions run (Buildkite, CircleCI) is external: report
   its URL and go no further with it.
5. Report each failing check: name, run URL, the log snippet that shows the failure, and logs
   that were missing. Then a short fix plan. Stop and wait for approval.
6. After approval: apply the fix, run the failing step locally where possible, and report the
   diff and the result. Push or rerun CI only when the user asks; afterwards
   `gh pr checks <pr> --watch` follows the new run.
