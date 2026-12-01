// Pi auto mode: rules first, a classifier for what they leave at "ask", the user last.
// See README.md for the chain and the settings in ~/.pi/agent/guardrails.json.
import { appendFileSync, mkdirSync, readFileSync } from "node:fs"
import { homedir } from "node:os"
import path from "node:path"
import { type Candidate, judge } from "./classify.ts"
import { absolute, evaluate, FILE_TOOLS, type Effect } from "./policy.ts"

export type Settings = {
  automode: boolean
  // "asks": only what the rules flag; "all": also every bash line that is not read-only.
  classify: "asks" | "all"
  threshold: number
  // After this many classifier denials in a row, ask the user instead.
  maxDenials: number
  classifier: Candidate[]
  chat: Candidate[]
  log: string
}

const AGENT_DIR = process.env.PI_CODING_AGENT_DIR ?? path.join(homedir(), ".pi", "agent")

export const DEFAULTS: Settings = {
  automode: true,
  classify: "asks",
  threshold: 0.8,
  maxDenials: 3,
  classifier: [{ provider: "github-copilot", id: "gpt-6-luna-decisions" }, { provider: "opencode", id: "jev-1.13" }],
  chat: [],
  log: path.join(AGENT_DIR, "guardrails.log"),
}

export function loadSettings(file = path.join(AGENT_DIR, "guardrails.json")): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(readFileSync(file, "utf8")) }
  } catch {
    return { ...DEFAULTS }
  }
}

function record(settings: Settings, entry: object) {
  try {
    mkdirSync(path.dirname(settings.log), { recursive: true })
    appendFileSync(settings.log, JSON.stringify({ at: new Date().toISOString(), ...entry }) + "\n")
  } catch {}
}

// The user's latest messages on this branch, newest last.
function intent(ctx: any, count = 5): string[] {
  const out: string[] = []
  for (const entry of [...(ctx.sessionManager?.getBranch?.() ?? [])].reverse()) {
    const m = entry?.type === "message" ? entry.message : undefined
    if (m?.role !== "user") continue
    const text =
      typeof m.content === "string"
        ? m.content
        : (m.content ?? []).filter((b: any) => b?.type === "text").map((b: any) => b.text).join("\n")
    if (text) out.unshift(text)
    if (out.length >= count) break
  }
  return out
}

export default function guardrails(pi: any, settings: Settings = loadSettings()) {
  // Real paths each session read, edited or wrote; denials in a row per session.
  const seen = new Map<string, Set<string>>()
  const denials = new Map<string, number>()
  const session = (ctx: any): string => ctx.sessionManager?.getSessionId?.() ?? "default"

  async function decide(event: any, ctx: any): Promise<{ block: true; reason: string } | undefined> {
    const id = session(ctx)
    const call = { tool: event.toolName, input: event.input }
    const first = evaluate(call, { cwd: ctx.cwd, seen: seen.get(id) ?? new Set(), classifyAll: settings.classify === "all" })
    let effect: Effect = first.effect
    let reason = first.reason
    let model: string | undefined
    if (effect === "ask" && settings.automode && (denials.get(id) ?? 0) < settings.maxDenials) {
      const j = await judge(
        ctx.modelRegistry,
        { classifier: settings.classifier, chat: settings.chat },
        { tool: call.tool, input: call.input, cwd: ctx.cwd, why: first.reason, intent: intent(ctx) },
        settings.threshold,
        ctx.signal,
      )
      ;({ effect, reason, model } = j)
      denials.set(id, effect === "deny" ? (denials.get(id) ?? 0) + 1 : 0)
    }
    if (effect === "ask") {
      if (ctx.hasUI) {
        const ok = await ctx.ui.confirm(`Allow ${call.tool}?`, `${summary(call)}\n\n${reason}`)
        effect = ok ? "allow" : "deny"
        reason = ok ? `${reason}; allowed by the user` : `${reason}; refused by the user`
        if (ok) denials.set(id, 0)
      } else {
        effect = "deny"
        reason = `${reason}; nobody to ask in this mode`
      }
    }
    // Log every decision that was not a plain pass.
    if (first.effect !== "allow" || model || effect !== "allow")
      record(settings, { session: id, tool: call.tool, input: summary(call), effect, reason, model })
    if (effect === "deny") return { block: true, reason: `guardrails: ${reason}` }
  }

  pi.on("tool_call", decide)

  pi.on("tool_result", (event: any, ctx: any) => {
    if (event.isError || !FILE_TOOLS.has(event.toolName) || typeof event.input?.path !== "string") return
    const id = session(ctx)
    const files = seen.get(id) ?? new Set<string>()
    files.add(absolute(ctx.cwd, event.input.path))
    seen.set(id, files)
  })

  pi.registerCommand?.("automode", {
    description: "Guardrails auto mode: on, off or status",
    handler: async (args: string, ctx: any) => {
      const arg = args.trim()
      if (arg === "on" || arg === "off") {
        settings.automode = arg === "on"
        denials.clear()
      }
      ctx.ui.notify(
        `auto mode ${settings.automode ? "on" : "off"}; classifies ${settings.classify}; denials in a row: ${denials.get(session(ctx)) ?? 0}/${settings.maxDenials}; log: ${settings.log}`,
        "info",
      )
    },
  })

  return { decide }
}

function summary(call: { tool: string; input: any }): string {
  if (call.tool === "bash") return String(call.input?.command ?? "")
  if (typeof call.input?.path === "string") return `${call.tool} ${call.input.path}`
  return `${call.tool} ${JSON.stringify(call.input).slice(0, 300)}`
}
