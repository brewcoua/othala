# Harness notes: Antigravity

- **Auto mode in the terminal sandbox**, with no access outside the workspace. A denied command is
  final: say what you needed instead of working around it.
- **No automatic compaction.** Past roughly 300k tokens, write down the plan and what is done and
  remains, then suggest `/compact` to the user.
- **No custom subagents.** Delegate through Paseo with the profiles in the `dispatch` skill when it
  runs; otherwise do the work yourself.
- **Skills** come from `~/.gemini/config/skills`, the same set every harness reads; they replace
  workflows.
