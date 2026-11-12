/**
 * Replaces the built-in tool descriptions with compressed equivalents.
 *
 * The stock bash, task, todowrite, read, and edit descriptions cost ~3.1k tokens
 * on every request, mostly spent on worked examples and restated rules. Every
 * behavioural instruction below is kept; the prose around it is not.
 *
 * webfetch and websearch are deliberately untouched — docs-first.js already
 * rewrites those two, and two plugins editing one description is fragile.
 *
 * OpenCode appends the agent roster to the task description AFTER this hook
 * (session/llm/tool.ts: `[F.description, id === task ? roster : undefined]`),
 * so replacing task's text here keeps the roster intact.
 *
 * @typedef {import("@opencode-ai/plugin").Plugin} Plugin
 */

const DESCRIPTIONS = {
  bash: `Runs a command in a persistent bash session on linux. For terminal work — git, package managers, build tools, docker.

NEVER use it for file operations. Use glob (not find/ls), grep (not grep/rg), read (not cat/head/tail), edit (not sed/awk), write (not echo >/heredoc). Output text directly rather than echo.

- Set \`workdir\` to run elsewhere. NEVER \`cd <dir> && <cmd>\`.
- \`/tmp/opencode\` exists and is pre-approved for scratch work outside the workspace.
- Quote paths containing spaces.
- Default timeout 120000ms; \`timeout\` overrides it.
- Output over 400 lines or 12000 bytes is truncated to a file. Read it with read offset/limit or grep. NEVER pipe through head or tail to shorten it.
- Independent commands: multiple bash calls in one message, run in parallel. Dependent commands: one call chained with \`&&\`. Never separate commands with newlines.

Git: only commit, amend, push, or open a PR when asked. Inspect \`git status\`, \`git diff\`, and \`git log --oneline -10\` first, stage only intended files, never commit secrets. Never change git config, skip hooks, use \`-i\`, or force-push unless asked. If a commit fails, fix it and make a new commit rather than amending. Use \`gh\` for GitHub work and return the PR URL.`,

  task: `Delegates a task to a subagent, chosen with \`subagent_type\`. Each call starts a fresh context unless you pass \`task_id\` to resume one.

Use it for work that would otherwise fill this context with raw reading. NEVER use it to read a known path, find one symbol, or search two or three known files — use read, glob, or grep directly.

- Launch independent agents in one message so they run concurrently.
- Give the agent a self-contained task description, state exactly what to return, say whether it may write code, and give it the command that verifies its work.
- The agent's reply is not shown to the user. Summarize it yourself.
- Do not redo work you delegated.
- \`background: true\` returns immediately and notifies you on completion. Use it only for work you do not need before continuing.`,

  todowrite: `Maintains the task list for this session.

Use it when the work has three or more distinct steps, or when the user gives several tasks. Skip it for single-step work and for questions.

Write the full list on every call. Exactly one task is \`in_progress\`. Mark a task \`completed\` the moment it is done — never batch completions, and never mark work complete that failed or is unverified. Add follow-ups discovered mid-task as new entries.`,

  read: `Reads a file from the filesystem. \`filePath\` must be absolute.

Reads 2000 lines by default; use \`offset\` and \`limit\` for a specific range of a large file. Lines are returned numbered, and lines over 2000 characters are truncated. Images are returned visually.

Prefer reading several related files in one message over one at a time. Reading a missing or empty file returns an error rather than content.`,

  edit: `Replaces an exact string in a file. Read the file first — editing an unread file fails.

\`oldString\` must match the file exactly, including indentation, and must be unique; strip the line-number prefix the read tool adds. Set \`replaceAll\` to replace every occurrence instead. Prefer edit over write for any file that already exists.`,
}

/** @type {Plugin} */
export const ToolDescriptions = async () => {
  return {
    "tool.definition": async (input, output) => {
      const replacement = DESCRIPTIONS[input.toolID]
      if (replacement) output.description = replacement
    },
  }
}
