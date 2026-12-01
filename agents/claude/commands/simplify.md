---
description: Review a git diff for code that need not exist
argument-hint: "[git diff args]"
---
Use the `simplify` skill on this diff. Propose cuts only; edit nothing.

Output of `git diff $ARGUMENTS` (no argument: unstaged changes only; pass `HEAD` for staged and unstaged):

!`git diff --no-ext-diff $ARGUMENTS | head -c 60000`
