/**
 * Steers documentation questions to Context7 before the open web. Rewrites the
 * websearch and webfetch descriptions the model sees, rather than blocking the
 * calls — a hard block would break legitimate non-documentation searches.
 *
 * Size capping is not done here: OpenCode already truncates every tool result
 * via the `tool_output` config, and webfetch already converts HTML to markdown.
 *
 * @typedef {import("@opencode-ai/plugin").Plugin} Plugin
 */

const NUDGE =
  "BEFORE using this for a library, framework, or API question, use the `docs-lookup` skill instead — it reads current versioned documentation from Context7 and costs far less. Use this tool only when Context7 has no entry for the subject, or the question is not about documentation. State which source you used."

/** @type {Plugin} */
export const DocsFirst = async () => {
  return {
    "tool.definition": async (input, output) => {
      if (input.toolID !== "websearch" && input.toolID !== "webfetch") return
      if (output.description.startsWith(NUDGE)) return
      output.description = `${NUDGE}\n\n${output.description}`
    },
  }
}
