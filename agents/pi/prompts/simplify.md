---
description: Review a git diff for code that need not exist
argument-hint: "[git diff args]"
---
Load the `simplify` skill, then run `git diff --no-ext-diff $ARGUMENTS` (no argument: unstaged changes only; `HEAD` for staged and unstaged) and apply the skill to that diff. Propose cuts only; edit nothing.
