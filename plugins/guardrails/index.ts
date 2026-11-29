import { existsSync, readFileSync, realpathSync } from "node:fs"
import path from "node:path"

type Effect = "allow" | "ask" | "deny"
type Rule = { action: string; resource: string; effect: Effect }

const rules: Rule[] = JSON.parse(readFileSync(new URL("./rules.json", import.meta.url), "utf8"))
const rank: Record<Effect, number> = { allow: 0, ask: 1, deny: 2 }

// OpenCode's Wildcard.match (packages/core/src/util/wildcard.ts), without the case folding it does for macOS paths.
export function match(input: string, pattern: string) {
  let escaped = pattern
    .replaceAll("\\", "/")
    .replace(/[.+^${}()|[\]\\]/g, "\\$&")
    .replace(/\*/g, ".*")
    .replace(/\?/g, ".")
  if (escaped.endsWith(" .*")) escaped = escaped.slice(0, -3) + "( .*)?"
  return new RegExp("^" + escaped + "$", "s").test(input.replaceAll("\\", "/"))
}

// The last matching rule per resource, the strictest across resources, as OpenCode evaluates a ruleset.
export function verdict(action: string, resources: readonly string[]): Rule | undefined {
  let strictest: Rule | undefined
  for (const resource of resources) {
    const rule = rules.findLast((r) => r.action === action && match(resource, r.resource))
    if (rule && (!strictest || rank[rule.effect] > rank[strictest.effect])) strictest = rule
  }
  return strictest
}

const FORBIDDEN: [RegExp, string][] = [
  [/Co-Authored-By/i, "a Co-Authored-By line"],
  [/Generated with/i, 'a "Generated with" line'],
  [/\bclaude\b/i, "Claude"],
  [/\bAI\b/, "AI"],
]

const readText = (file: string) => {
  try {
    return readFileSync(file, "utf8")
  } catch {
    return ""
  }
}

// Without a shell parser the message cannot be cut out of the command, so a command that runs
// `git commit` is scanned whole, plus the file `-F` or `--file` names.
export function commitRefusal(command: string, cwd: string): string | undefined {
  if (!/\bgit\b[^\n|;&]*\scommit\b/.test(command)) return
  const files = [...command.matchAll(/\s(?:-[a-zA-Z]*F\s*|--file[=\s])(\S+)/g)].map((m) => m[1].replace(/^['"]|['"]$/g, ""))
  const text = [command, ...files.map((file) => readText(path.resolve(cwd, file)))].join("\n")
  const hit = FORBIDDEN.find(([re]) => re.test(text))
  if (hit)
    return `Commit refused: the message contains ${hit[1]}. Commit messages carry no Co-Authored-By or "Generated with" line and never mention Claude or AI.`
}

// Paths a file tool call reads or changes; `existing` leaves out files a patch adds.
export function targets(tool: string, input: any, existing: boolean): string[] {
  if (tool === "read" || tool === "edit" || tool === "write") return typeof input?.path === "string" ? [input.path] : []
  if (tool !== "patch" || typeof input?.patchText !== "string") return []
  const kinds = existing ? "Update|Delete" : "Add|Update|Delete"
  return [...input.patchText.matchAll(new RegExp(`^\\*\\*\\* (?:${kinds}) File: (.+)$`, "gm"))].map((m) => m[1].trim())
}

const real = (file: string) => {
  try {
    return realpathSync(file)
  } catch {
    return file
  }
}

export default {
  id: "guardrails",
  setup: async (ctx: any) => {
    const directory: string = ctx.location.directory
    // A hook rather than rules added to each agent: OpenCode adds the agents of agents/*.md after every user
    // plugin has run, and a hook can only make a result stricter, so it never reopens what an agent locks.
    await ctx.permission.hook("evaluate", (event: any) => {
      const rule = verdict(event.action, event.resources)
      if (!rule || rank[rule.effect] <= rank[event.effect as Effect]) return
      event.effect = rule.effect
      event.message = `guardrails rule: ${rule.action} "${rule.resource}" is ${rule.effect}`
    })

    // Real paths each session read, edited or wrote.
    const seen = new Map<string, Set<string>>()
    const absolute = (file: string) => real(path.resolve(directory, file))

    await ctx.tool.hook("execute.before", (event: any) => {
      if (event.tool === "shell" && typeof event.input?.command === "string") {
        const refusal = commitRefusal(event.input.command, path.resolve(directory, event.input.workdir ?? "."))
        if (refusal) throw new Error(refusal)
        return
      }
      if (event.tool === "read") return
      const read = seen.get(event.sessionID)
      for (const file of targets(event.tool, event.input, true)) {
        const abs = absolute(file)
        if (existsSync(abs) && !read?.has(abs)) throw new Error(`${file} has not been read in this session; read it first`)
      }
    })

    await ctx.tool.hook("execute.after", (event: any) => {
      if (event.status !== "completed") return
      const files = targets(event.tool, event.input, false)
      if (files.length === 0) return
      const read = seen.get(event.sessionID) ?? new Set<string>()
      for (const file of files) read.add(absolute(file))
      seen.set(event.sessionID, read)
    })
  },
}
