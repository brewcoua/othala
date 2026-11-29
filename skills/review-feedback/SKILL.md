---
name: review-feedback
description: Code review feedback received, from the user, a reviewer, the review agent or a PR. Check each item against the code before acting; push back with evidence.
license: MIT
---

# review-feedback

Review feedback is a set of claims about the code. Check each one before acting on it.

## Steps

1. Read all the feedback before changing anything.
2. Restate each item as a concrete requirement. If any item is unclear, ask about it before
   implementing any item: items are often related.
3. Check each item against the code: is it correct for this codebase, does it break something,
   is there a reason for the current code, does it conflict with a decision the user made?
4. Answer with the technical point: the fix, or the reason not to.
5. Implement one item at a time and test each: blocking issues first, then simple fixes, then
   larger ones.

## Push back when

- the change breaks existing behavior or a supported platform or version;
- the reviewer lacks context the code shows;
- it adds a feature nothing uses: grep for callers and ask, "nothing calls this; remove it?";
- it conflicts with an architectural decision the user made: raise it with the user.

When you cannot check a claim, say what would settle it and ask how to proceed.

## How to answer

- Correct item: "Fixed: <what changed, where>." No praise, no thanks, no "you're right".
- Wrong pushback of your own: "Checked <X>; it does <Y>. Fixing." No apology.
- Feedback from the user is trusted once understood; feedback from others gets the check above.

```
Reviewer: "Remove the legacy code path."
Answer:   "Build target is 10.15+, this API needs 13+, so the legacy path is still needed.
           Its bundle ID is wrong, though. Fix it, or drop pre-13 support?"
```

On GitHub, reply inside the comment's thread, not as a top-level PR comment:
`gh api repos/{owner}/{repo}/pulls/{pr}/comments/{id}/replies -f body='...'`.
