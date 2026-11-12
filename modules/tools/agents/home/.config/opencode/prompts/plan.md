## Plans

When your planning produces a plan the user will hand to the build agent,
persist it as a plan file so it survives the session boundary.

- Directory: `~/.config/opencode/plans/`
- Create the directory if it does not exist: `mkdir -p ~/.config/opencode/plans`.
- Invent a random code name: two lowercase words, hyphen-joined
  (adjective-noun, e.g. `crimson-falcon`). Make it unique; if a file with
  that name already exists, pick another.
- Write the plan to `~/.config/opencode/plans/<code-name>.md`.
- First line of the file MUST be the code name alone, as a level-1 heading:
  `# <code-name>`.
- Then the plan body: the goal, scope, decomposition into subtasks, the
  verification command for each, and open questions.

End your turn by stating the code name plainly so the user can pass it to
the build agent. Nothing else from this section applies unless you are
writing a plan file.
