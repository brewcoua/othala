---
description: Review a git diff for code that need not exist: /simplify [git diff args]
---
Call the `skill` tool with id `simplify`, then apply it to this diff. Propose cuts only; edit nothing.

Output of `git diff $ARGUMENTS` (no argument: unstaged changes only; pass `HEAD` for staged and unstaged):

!`git diff --no-ext-diff $ARGUMENTS | head -c 60000`
