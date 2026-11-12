## Plans

The user may start a build by naming a plan code name (e.g. "build plan
`crimson-falcon`").

- Read `~/.config/opencode/plans/<code-name>.md` first.
- The first line is `# <code-name>`; everything below is the plan.
- Treat the plan as the source of truth for goal, scope, subtask
  decomposition, and verification. Execute it; do not re-plan from scratch
  unless the plan contradicts the user's current request.
- If the named plan file does not exist, say so and stop. Do not invent one.
