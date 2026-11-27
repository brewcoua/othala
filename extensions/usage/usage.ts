// Subscription quota seen in provider responses, and spend read from session files. No Pi
// imports, so node --test runs it.

export type Window = { name: string; used: number; resetsAt?: number } // used: 0..1; resetsAt: ms
export type Quota = { windows: Window[]; status?: string; raw: Record<string, string> }
export type Seen = Quota & { at: number }
export type State = Record<string, Seen> // by provider
export type Usage = { tokens: number; cost: number }

// Headers worth keeping whatever their format, so a provider's real one can be read off /usage.
const RATE = /ratelimit|rate-limit|quota|x-codex-/i

const num = (v: unknown) => (v === undefined || v === null || v === "" ? undefined : Number.isFinite(Number(v)) ? Number(v) : undefined)
const seconds = (v: unknown) => (num(v) === undefined ? undefined : (num(v) as number) * 1000)
const span = (minutes: number | undefined, fallback: string) =>
  !minutes ? fallback : minutes % 1440 === 0 ? `${minutes / 1440}d` : minutes % 60 === 0 ? `${minutes / 60}h` : `${minutes}m`

// Claude (the bridge rebuilds Claude Code's plan usage as these headers): utilization 0..1, reset in
// Unix seconds. Codex: used percent 0..100, window in minutes, reset in Unix seconds.
export function fromHeaders(headers: Record<string, string>): Quota | undefined {
  const h = Object.fromEntries(Object.entries(headers).map(([k, v]) => [k.toLowerCase(), v]))
  const windows: Window[] = []
  const claude = "anthropic-ratelimit-unified-"
  for (const key of Object.keys(h)) {
    const m = new RegExp(`^${claude}(\\w+)-utilization$`).exec(key)
    const used = m ? num(h[key]) : undefined
    if (m && used !== undefined) windows.push({ name: m[1], used, resetsAt: seconds(h[`${claude}${m[1]}-reset`]) })
  }
  for (const w of ["primary", "secondary"]) {
    const used = num(h[`x-codex-${w}-used-percent`])
    if (used !== undefined)
      windows.push({ name: span(num(h[`x-codex-${w}-window-minutes`]), w), used: used / 100, resetsAt: seconds(h[`x-codex-${w}-reset-at`]) })
  }
  const raw = Object.fromEntries(Object.entries(h).filter(([k]) => RATE.test(k) && !k.startsWith(claude) && !/^x-codex-(primary|secondary)-/.test(k)))
  if (!windows.length && !Object.keys(raw).length) return undefined
  const status = h[`${claude}status`]
  return status ? { windows, status, raw } : { windows, raw }
}

// Codex's codex.rate_limits stream event: the same windows as its headers.
export function fromEvent(data: unknown): Quota | undefined {
  const e = data as { type?: unknown; rate_limits?: Record<string, { used_percent?: unknown; window_minutes?: unknown; reset_at?: unknown }> }
  if (e?.type !== "codex.rate_limits" || !e.rate_limits) return undefined
  const windows: Window[] = []
  for (const [w, v] of Object.entries(e.rate_limits)) {
    const used = num(v?.used_percent)
    if (used !== undefined) windows.push({ name: span(num(v.window_minutes), w), used: used / 100, resetsAt: seconds(v.reset_at) })
  }
  return windows.length ? { windows, raw: {} } : undefined
}

export function parseState(text: string | undefined): State {
  try {
    const s = JSON.parse(text ?? "")
    return s && typeof s === "object" && !Array.isArray(s) ? s : {}
  } catch {
    return {}
  }
}

export const merge = (s: State, provider: string, q: Quota, now: number): State => ({ ...s, [provider]: { ...q, at: now } })

export function ago(ms: number): string {
  const m = Math.round(ms / 60_000)
  return m < 1 ? "now" : m < 60 ? `${m}m` : m < 1440 ? `${Math.floor(m / 60)}h${m % 60 ? `${m % 60}m` : ""}` : `${Math.floor(m / 1440)}d`
}

const pct = (w: Window) => `${w.name} ${Math.round(w.used * 100)}%`

export const windowsLine = (q: Seen, now: number) =>
  q.windows.map((w) => (w.resetsAt && w.resetsAt > now ? `${pct(w)} (${ago(w.resetsAt - now)})` : pct(w))).join(" · ")

// The bottom bar, for the current model's provider: the windows only; nothing when it reports none.
export const statusLine = (q: Seen | undefined) => (q?.windows.length ? q.windows.map(pct).join(" · ") : undefined)

const DAY = 86_400_000
const add = (u: Usage, tokens: number, cost: number) => ((u.tokens += tokens), (u.cost += cost))
const bump = (m: Map<string, Usage>, k: string, tokens: number, cost: number) => {
  if (!m.has(k)) m.set(k, { tokens: 0, cost: 0 })
  add(m.get(k)!, tokens, cost)
}

export type Spend = { today: Usage; week: Usage; month: Usage; byModel: Map<string, Usage>; bySource: Map<string, Usage> }

// Session files (JSONL): each assistant message's usage, and the budget-usage entries the budget
// extension stores for task children, scouts and /btw, which keep no session of their own.
// "today" is the last 24 hours; byModel and bySource cover the last 30 days.
export function spend(files: string[], now: number): Spend {
  const s: Spend = { today: { tokens: 0, cost: 0 }, week: { tokens: 0, cost: 0 }, month: { tokens: 0, cost: 0 }, byModel: new Map(), bySource: new Map() }
  for (const text of files) {
    for (const line of text.split("\n")) {
      let e: any
      try {
        e = JSON.parse(line)
      } catch {
        continue
      }
      const age = now - Date.parse(e?.timestamp)
      if (!(age >= 0 && age < 30 * DAY)) continue
      let tokens: number, cost: number
      if (e.type === "message" && e.message?.role === "assistant" && e.message.usage) {
        const u = e.message.usage
        tokens = (u.input ?? 0) + (u.output ?? 0)
        cost = u.cost?.total ?? 0
        bump(s.byModel, `${e.message.provider}/${e.message.model}`, tokens, cost)
      } else if (e.type === "custom" && e.customType === "budget-usage" && e.data) {
        tokens = e.data.tokens ?? 0
        cost = e.data.cost ?? 0
        bump(s.bySource, e.data.source ?? "other", tokens, cost)
      } else continue
      add(s.month, tokens, cost)
      if (age < 7 * DAY) add(s.week, tokens, cost)
      if (age < DAY) add(s.today, tokens, cost)
    }
  }
  return s
}

export type Stats = {
  sessions: number
  solved: number
  unsolved: number
  tasksDone: number
  tasksFailed: number
  tokens: number[] // per session, its children's included
  solvedTokens: number[]
  prompts: number // guardrails asks the user answered
  byScore: number // bash asks the risk score allowed instead
  toolCalls: number
  codemode: number
}
export type Logged = { session?: string; outcome: string }

// Workflow phase 6's figures for sessions started in the last `days`: each session file's tokens,
// its /solved mark, the task outcomes /tasks recorded in it and its tool calls; asks come from the
// guardrails log, matched by session id.
export function stats(files: string[], log: Logged[], now: number, days = 14): Stats {
  const s: Stats = { sessions: 0, solved: 0, unsolved: 0, tasksDone: 0, tasksFailed: 0, tokens: [], solvedTokens: [], prompts: 0, byScore: 0, toolCalls: 0, codemode: 0 }
  const ids = new Set<string>()
  for (const text of files) {
    const entries = text.split("\n").flatMap((l) => {
      try {
        return [JSON.parse(l)]
      } catch {
        return []
      }
    })
    const head = entries[0]
    const age = now - Date.parse(head?.timestamp)
    if (head?.type !== "session" || !(age >= 0 && age < days * DAY)) continue
    let tokens = 0
    let solved: boolean | undefined
    for (const e of entries) {
      if (e.type === "message" && e.message?.role === "assistant") {
        const u = e.message.usage
        tokens += u?.totalTokens ?? (u?.input ?? 0) + (u?.output ?? 0) // cache reads and writes included
        const calls = (e.message.content ?? []).filter((c: any) => c.type === "toolCall")
        s.toolCalls += calls.length
        s.codemode += calls.filter((c: any) => c.name === "codemode").length
      } else if (e.type === "custom" && e.customType === "budget-usage") tokens += e.data?.tokens ?? 0
      else if (e.type === "custom" && e.customType === "solved") solved = e.data === true
      else if (e.type === "custom" && e.customType === "tasks-outcome") {
        s.tasksDone += e.data?.done ?? 0
        s.tasksFailed += e.data?.failed ?? 0
      }
    }
    if (!tokens) continue
    ids.add(head.id)
    s.sessions++
    s.tokens.push(tokens)
    if (solved === true) {
      s.solved++
      s.solvedTokens.push(tokens)
    }
    if (solved === false) s.unsolved++
  }
  for (const e of log) {
    if (!e.session || !ids.has(e.session)) continue
    if (e.outcome === "allowed by you" || e.outcome === "declined by you") s.prompts++
    if (e.outcome === "allowed by score") s.byScore++
  }
  return s
}

export const median = (xs: number[]) => {
  const a = [...xs].sort((x, y) => x - y)
  return a.length ? (a.length % 2 ? a[(a.length - 1) / 2] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2) : 0
}
