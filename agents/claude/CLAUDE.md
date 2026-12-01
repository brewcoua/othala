@~/.local/share/othala/agents/AGENTS.md

# Harness notes: Claude Code

- **Subagents** (`~/.claude/agents`): Explore for broad searches, `review` (Opus), `implement`
  (Sonnet), `precedent` (Haiku), `verify-claims` (Sonnet). Each states its own output format.
- **Auto mode.** A classifier judges each action against what the user asked. A denial is a
  decision: do not retry the action in another form; say what you needed and why.
- **Compaction at 300k tokens.** Before a long read, put the state that must survive in the
  conversation: the plan, the decisions taken, what is done and what remains.
- **Commands:** `/simplify`, `/writing-skills`.
