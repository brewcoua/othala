/**
 * Blocks destructive shell commands, secret reads, and edits made in response to a
 * question rather than a request. Also pins temperature per agent so a provider
 * default cannot override the surgical-edit setting.
 *
 * @typedef {import("@opencode-ai/plugin").Plugin} Plugin
 */

// Any fetch piped into something that executes what it receives. Covers every
// shell, not just sh/bash, and the scripting interpreters that are equivalent
// here (`curl x | python` is the same attack as `curl x | sh`).
const INTERPRETERS = "sh|bash|zsh|fish|dash|ksh|csh|tcsh|ash|python[23]?|perl|ruby|node|php|deno|bun"
const PIPE_TO_INTERPRETER = new RegExp(
  String.raw`\b(curl|wget|fetch|http)\b[^|]*\|\s*(sudo\s+)?(${INTERPRETERS})(\s|$)`,
)

const DESTRUCTIVE = [
  [/\brm\s+(-[a-zA-Z]*[rR][a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*[rR])\b/, "recursive forced delete"],
  [/\bgit\s+push\b(?![^|;&]*--force-with-lease)[^|;&]*(--force|-f)\b/, "git force-push"],
  [/\bgit\s+push\b[^|;&]*\b(origin\s+)?(main|master|release\/)/, "push to a protected branch"],
  [/\bgit\s+reset\s+--hard\b/, "git reset --hard"],
  [/\bgit\s+clean\s+-[a-zA-Z]*f/, "git clean -f"],
  [/\bgit\s+stash\s+(drop|clear)\b/, "discarding stashed work"],
  [/\bgit\s+checkout\s+--\s/, "discarding working-tree changes"],
  [/\bdd\s+[^|;&]*\bof=/, "dd writing to a device"],
  [/\bmkfs(\.\w+)?\b/, "formatting a filesystem"],
  [/\bshred\b/, "shred"],
  [/\bchmod\s+-R\s+777\b/, "chmod -R 777"],
  [PIPE_TO_INTERPRETER, "piping a download into an interpreter"],
  [/\bDROP\s+(TABLE|DATABASE|SCHEMA)\b/i, "dropping a database object"],
  [/\bTRUNCATE\s+TABLE\b/i, "truncating a table"],
]

const SECRET_PATH = /(^|\/)\.env(\.|$)|\.(pem|key|p12|pfx)$|(^|\/)id_(rsa|ed25519|ecdsa)$/
const SECRET_EXEMPT = /\.env\.(example|sample|template)$|\.env\.dist$/

// A question the user is asking, not a change they are requesting.
const QUESTION = /\?|^\s*(why|what|what's|how|how's|is|are|was|were|does|do|did|should|could|can|would|who|when|where|which)\b/i
const CHANGE_VERB = /\b(add|fix|implement|change|update|rename|remove|delete|drop|refactor|rewrite|make|write|create|migrate|bump|apply|revert|patch|install|upgrade|port|extract|inline|split|merge|move|replace|set up|wire|hook up)\b/i
const APPROVAL = /^\s*(y|ye|yes|yep|yeah|ok|okay|sure|do it|go ahead|go for it|please do|sounds good|lgtm|proceed|ship it|approved?)\b/i

const EDIT_TOOLS = new Set(["edit", "write", "patch", "multiedit"])

/** Sessions whose most recent user message read as a question, not a request. */
const askedNotTold = new Set()

function textOf(parts) {
  return parts
    .filter((p) => p.type === "text" && typeof p.text === "string")
    .map((p) => p.text)
    .join("\n")
    .trim()
}

/** @type {Plugin} */
export const Guardrails = async () => {
  return {
    "chat.message": async (_input, output) => {
      const sessionID = output.message?.sessionID
      if (!sessionID) return
      const text = textOf(output.parts ?? [])
      if (!text) return

      if (APPROVAL.test(text)) {
        askedNotTold.delete(sessionID)
        return
      }
      // Only the absence of any change verb makes it a pure question. "Can you fix
      // the timeout?" is interrogative but is still a change request.
      if (QUESTION.test(text) && !CHANGE_VERB.test(text)) askedNotTold.add(sessionID)
      else askedNotTold.delete(sessionID)
    },

    "tool.execute.before": async (input, output) => {
      if (input.tool === "bash") {
        const command = String(output.args?.command ?? "")
        for (const [pattern, label] of DESTRUCTIVE) {
          if (pattern.test(command)) {
            throw new Error(
              `Blocked by guardrails: ${label}. This is destructive and needs the user to run it or explicitly authorize this exact command. Tell them what you wanted to run and why.`,
            )
          }
        }
        return
      }

      if (input.tool === "read") {
        const file = String(output.args?.filePath ?? output.args?.path ?? "")
        if (SECRET_PATH.test(file) && !SECRET_EXEMPT.test(file)) {
          throw new Error(
            `Blocked by guardrails: ${file} holds secrets. Refer to where the value is stored instead of reading it.`,
          )
        }
        return
      }

      if (EDIT_TOOLS.has(input.tool) && askedNotTold.has(input.sessionID)) {
        throw new Error(
          "Blocked by guardrails: the last user message is a question, not a change request. Answer it, then propose the edit and wait. If they have already approved this change, say so and retry.",
        )
      }
    },
  }
}
