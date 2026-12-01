// Provider failover: when a run ends on a usage-limit error, switch to the next model of the same chain
// on another provider and continue. Chains live in ~/.pi/agent/failover.json; see README.md.
import { readFileSync } from "node:fs"
import { homedir } from "node:os"
import path from "node:path"

export type Settings = {
  // Each chain lists equivalent models, `provider/id`, in order of preference.
  chains: string[][]
  // How long a provider that ran out is skipped, in minutes.
  cooldownMinutes: number
  // An error message matching one of these (case-insensitive) is a usage limit.
  patterns: string[]
}

export const DEFAULTS: Settings = {
  chains: [],
  cooldownMinutes: 60,
  patterns: [
    "usage limit",
    "rate limit",
    "quota",
    "429",
    "too many requests",
    "insufficient",
    "exhausted",
    "billing",
    "credit",
    "out of usage",
    "limit reached",
    "premium requests",
  ],
}

const AGENT_DIR = process.env.PI_CODING_AGENT_DIR ?? path.join(homedir(), ".pi", "agent")

export function loadSettings(file = path.join(AGENT_DIR, "failover.json")): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(readFileSync(file, "utf8")) }
  } catch {
    return { ...DEFAULTS }
  }
}

export const providerOf = (ref: string) => ref.slice(0, ref.indexOf("/"))

export function isUsageError(message: string | undefined, patterns: string[]): boolean {
  if (!message) return false
  const text = message.toLowerCase()
  return patterns.some((p) => text.includes(p.toLowerCase()))
}

// The models to try after `current`, in order: the rest of its chain, then the chain's start, skipping
// providers still cooling down and the provider that just failed.
export function candidates(chains: string[][], current: string, cooling: ReadonlyMap<string, number>, now: number): string[] {
  const chain = chains.find((c) => c.includes(current))
  if (!chain) return []
  const at = chain.indexOf(current)
  const order = [...chain.slice(at + 1), ...chain.slice(0, at)]
  const failed = providerOf(current)
  return order.filter((ref) => providerOf(ref) !== failed && (cooling.get(providerOf(ref)) ?? 0) <= now)
}

function lastAssistant(ctx: any): any {
  const branch = ctx.sessionManager?.getBranch?.() ?? []
  for (let i = branch.length - 1; i >= 0; i--) {
    const m = branch[i]?.type === "message" ? branch[i].message : undefined
    if (m?.role === "assistant") return m
    if (m?.role === "user") return undefined
  }
  return undefined
}

export default function failover(pi: any, settings: Settings = loadSettings()) {
  // Provider → when it may be tried again.
  const cooling = new Map<string, number>()

  pi.on("agent_before_settle", async (event: any, ctx: any) => {
    const last = lastAssistant(ctx)
    if (last?.stopReason !== "error" || !isUsageError(last.errorMessage, settings.patterns)) return
    const current = ctx.model ? `${ctx.model.provider}/${ctx.model.id}` : `${last.provider}/${last.model}`
    const now = Date.now()
    cooling.set(providerOf(current), now + settings.cooldownMinutes * 60_000)
    for (const ref of candidates(settings.chains, current, cooling, now)) {
      const slash = ref.indexOf("/")
      const model = ctx.modelRegistry?.find?.(ref.slice(0, slash), ref.slice(slash + 1))
      if (!model || !(await pi.setModel(model))) continue
      ctx.ui?.notify?.(`failover: ${current} ran out; continuing on ${ref}`, "warning")
      return {
        entries: [
          ...event.entries,
          {
            type: "custom_message",
            customType: "failover",
            content: `${current} stopped on a usage limit (${last.errorMessage}). Switched to ${ref}; continue the task where it stopped.`,
            display: true,
          },
        ],
        continue: true,
      }
    }
    ctx.ui?.notify?.(`failover: ${current} ran out and no other provider in its chain is available`, "error")
  })

  pi.registerCommand?.("failover", {
    description: "Show the failover chain of the current model and the providers cooling down",
    handler: async (_args: string, ctx: any) => {
      const current = ctx.model ? `${ctx.model.provider}/${ctx.model.id}` : "?"
      const chain = settings.chains.find((c) => c.includes(current))
      const now = Date.now()
      const cold = [...cooling].filter(([, until]) => until > now).map(([p, until]) => `${p} (${Math.ceil((until - now) / 60_000)} min)`)
      ctx.ui.notify(
        `${current}: ${chain ? chain.join(" → ") : "in no chain"}${cold.length ? `; cooling: ${cold.join(", ")}` : ""}`,
        "info",
      )
    },
  })
}
