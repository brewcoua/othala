---
name: forge
description: GitHub from the shell with gh: PRs, issues, reviews, CI runs and logs, releases, the API. Read-only unless asked; output trimmed with --json and --jq.
license: MIT
---

# forge

Use `gh` for anything on GitHub. It reads the repo from the current directory; `-R owner/repo`
targets another. For a failing PR check, the `gh-fix-ci` skill has the full workflow.

## Read-only by default

Read freely. Anything that writes to GitHub (create, edit, comment, review, merge, close,
rerun, release, `gh api -X POST/PATCH/PUT/DELETE`) is outward-facing and visible to others:
do it only when the user asked for that action. Before posting text, show it to the user
unless they gave it to you word for word.

If a command fails with "gh auth login", tell the user to run `gh auth login`; do not work
around it.

## Keep output small

Default text output is long and changes between versions. Ask for the fields you need with
`--json` and shape them with `--jq` (`-q`). `gh <command> --help` lists the JSON fields under
"JSON FIELDS".

```sh
gh pr list --json number,title,author,headRefName --jq '.[] | "\(.number) \(.author.login) \(.title)"'
gh pr view 123 --json title,body,state,mergeable,reviewDecision,files --jq '{title, state, reviewDecision, files: [.files[].path]}'
gh pr diff 123 --name-only
gh pr diff 123 | difft --display inline   # see the review-diff skill
gh pr checks 123 --json name,state,bucket,link --jq '.[] | select(.bucket=="fail")'
gh issue list --search 'is:open label:bug sort:updated-desc' --json number,title -L 20
gh issue view 45 --json title,body,comments --jq '{title, body, comments: [.comments[] | {author: .author.login, body}]}'
gh pr list --search '<sha>' --state merged --json number,title   # which PR merged a commit
```

## CI runs

```sh
gh run list -b <branch> -L 5 --json databaseId,workflowName,status,conclusion,createdAt
gh run view <run-id> --json jobs --jq '.jobs[] | {name, conclusion, databaseId}'
gh run view <run-id> --log-failed | tail -100
gh run view --job <job-id> --log | tail -100
```

Logs are long: always `tail` or `rg` them, never read a full log.

## API

`gh api` fills in `{owner}` and `{repo}` from the current repo.

```sh
gh api repos/{owner}/{repo}/pulls/123/comments --jq '.[] | {path, line, body}'
gh api repos/{owner}/{repo}/issues --paginate --jq '.[].title'
gh search code 'symbol repo:owner/repo' --json path,repository -L 20
```

Reply to an inline review comment in its thread:
`gh api repos/{owner}/{repo}/pulls/123/comments/<id>/replies -f body='...'`.
