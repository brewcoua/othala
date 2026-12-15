# Harness notes: OpenCode

- **Free models only.** Only the built-in `opencode` provider is enabled. Do not assume access to
  other providers or paid models; some free models may log prompts upstream, so avoid sending
  secrets or sensitive data.
- **Permissions.** Deny rules refuse destructive commands, `sudo`, non-master branches, and reading
  or editing secrets; ask rules gate live-machine changes and edits outside the workspace. A denied
  call is final: say what you needed instead of working around it.
- **No custom subagents.** Delegate through Paseo with the profiles in the `dispatch` skill when it
  runs; otherwise do the work yourself.
- **Context.** Automatic compaction is enabled; keep the plan, what is done, and what remains in
  the conversation.
- **Skills** come from `~/.agents/skills`, the same set every harness reads.
