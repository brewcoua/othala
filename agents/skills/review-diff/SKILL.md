---
name: review-diff
description: "Read a diff for review: a branch, a commit, a PR, uncommitted work. Uses difftastic (difft) so reformatting hides and real syntax changes stand out."
license: MIT
---

# review-diff

`difft` compares syntax trees, not lines. Whitespace, reflowed arguments and moved line breaks
show as unchanged, so a diff mixed with reformatting reads as its real changes. Use it to
read a change; use plain `git diff` for anything you apply or parse.

## Commands

```sh
git -c diff.external='difft --color never --display inline' diff              # uncommitted
git -c diff.external='difft --color never --display inline' diff main...HEAD  # this branch
git -c diff.external='difft --color never --display inline' show --ext-diff <sha>  # one commit
```

`-c diff.external=...` applies to that one command and leaves git config untouched.
`git diff` uses it by default; `git show` and `git log -p` need `--ext-diff`.
`--color never` keeps escape codes out of what you read; `--display inline` gives one
column, which reads better than side-by-side in a tool output.

For a PR, fetch its head without checking it out, then diff against the merge base:

```sh
git fetch origin pull/123/head
git -c diff.external='difft --color never --display inline' diff origin/main...FETCH_HEAD
```

## Reviewing

1. `git diff --stat <range>` first, for the shape of the change.
2. Read file by file with difft (`... diff <range> -- path`); pipe a long one through `head -200`.
3. A file difft reports as "No syntactic changes." changed only in formatting. Note it once.
4. To check one pair of files: `difft --check-only --exit-code old new` exits 1 and prints
   "Has syntactic changes." when they differ beyond formatting.

Where a file's language is unknown, difft falls back to a line diff; `--override='*.ext:lang'`
picks a parser.
