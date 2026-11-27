import { appendFileSync, readFileSync, realpathSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"
import { type ExtensionAPI, type ExtensionContext, getAgentDir } from "@earendil-works/pi-coding-agent"
import { showList } from "../lib/view.ts"
import rules from "./rules.json"
import { type Env, type Rules, absolute, cap, decide, toolVerdict } from "./rules.ts"

const R = rules as Rules

function readFile(path: string): string | undefined {
  try {
    return readFileSync(path, "utf8")
  } catch {
    return undefined
  }
}

// A file that does not exist yet resolves through its nearest existing directory.
function realpath(path: string): string {
  let dir = path
  let rest = ""
  for (;;) {
    try {
      return realpathSync(dir) + rest
    } catch {
      const i = dir.lastIndexOf("/")
      if (i <= 0) return path
      rest = dir.slice(i) + rest
      dir = dir.slice(0, i)
    }
  }
}

// What every session, agents included, asked about or refused, one JSON line each, newest last.
type Logged = { time: string; session: string; what: string; reason: string; outcome: "denied" | "allowed by score" | "allowed by you" | "declined by you" | "refused, no UI" }
const LOG_MAX = 200
const logFile = () => join(getAgentDir(), "guardrails.jsonl")

function note(e: Logged) {
  try {
    appendFileSync(logFile(), `${JSON.stringify(e)}\n`)
  } catch {} // a log that cannot be written must not block the tool call
}

const lastLogged = (): Logged[] =>
  (readFile(logFile()) ?? "").split("\n").filter(Boolean).slice(-LOG_MAX).map((l) => JSON.parse(l))

// default: the rules alone. auto: the risk score settles bash asks. always-ask: every change asks.
type Approval = "default" | "auto" | "always-ask"
const APPROVALS: Approval[] = ["default", "auto", "always-ask"]
const APPROVAL_ENTRY = "guardrails-approval"

async function enforce(env: Env, toolName: string, input: Record<string, unknown>, ctx: ExtensionContext) {
  const d = decide(R, env, toolName, input, ctx.cwd)
  if (d.verdict === "allow" && !d.byScore) return undefined
  const what = toolName === "bash" ? String(input.command) : `${toolName} ${String(input.path ?? input.file_path ?? "")}`
  const time = new Date().toISOString()
  const session = ctx.sessionManager.getSessionId()
  if (d.verdict === "allow") return note({ time, session, what, reason: d.reason, outcome: "allowed by score" })
  if (d.verdict === "deny") {
    note({ time, session, what, reason: d.reason, outcome: "denied" })
    return { block: true, reason: `Blocked by guardrails: ${d.reason}.` }
  }
  if (!ctx.hasUI) {
    note({ time, session, what, reason: d.reason, outcome: "refused, no UI" })
    return { block: true, reason: `Blocked by guardrails: ${d.reason}, and there is no UI to ask the user. Run it yourself or change the approach.` }
  }
  const ok = await ctx.ui.confirm("Allow?", `${what}\n\n${d.reason}`)
  note({ time, session, what, reason: d.reason, outcome: ok ? "allowed by you" : "declined by you" })
  return ok ? undefined : { block: true, reason: "Blocked by guardrails: the user declined." }
}

// An agent session (extensions/agents) loads guardrails through this with its own settings. A task
// agent's files are globs relative to its worktree: edit and write outside them are refused, and
// nothing asks. Its verify command is the one bash command it may run besides `git add` of its
// files and `git commit`.
export const guardrails = (task: Pick<Env, "taskFiles" | "taskVerify" | "bash">) => (pi: ExtensionAPI) => {
  const env: Env = { home: homedir(), readFile, realpath, read: new Set(), ...task }
  let approval: Approval = "default"
  // With nobody to ask, a warning denies whatever the approval.
  const approvalEnv = (ctx: ExtensionContext): Partial<Env> => {
    if (!ctx.hasUI) return { score: "deny" }
    const warn = (pi.getSettings() as { guardrails?: { autoWarn?: string } }).guardrails?.autoWarn === "deny" ? "deny" : "ask"
    return approval === "auto" ? { score: warn } : approval === "always-ask" ? { alwaysAsk: true } : {}
  }
  const showApproval = (ctx: ExtensionContext) => ctx.ui.setStatus("approval", approval === "default" ? undefined : `approval: ${approval}`)
  const setApproval = (a: Approval, ctx: ExtensionContext) => {
    approval = a
    pi.appendEntry(APPROVAL_ENTRY, a)
    showApproval(ctx)
    ctx.ui.notify(`Approval: ${a}`, "info")
  }
  pi.on("session_start", (_e, ctx) => {
    env.read!.clear()
    const last = ctx.sessionManager.getEntries().filter((e: any) => e.type === "custom" && e.customType === APPROVAL_ENTRY).pop() as any
    approval = APPROVALS.includes(last?.data) ? last.data : "default"
    showApproval(ctx)
  })
  pi.registerShortcut("alt+a", {
    description: "Next approval: default, auto, always-ask",
    handler: async (ctx) => setApproval(APPROVALS[(APPROVALS.indexOf(approval) + 1) % APPROVALS.length], ctx),
  })
  pi.registerCommand("approval", {
    description: "How tool calls are approved: /approval default | auto | always-ask",
    handler: async (args, ctx) => {
      const a = args.trim()
      if (APPROVALS.includes(a as Approval)) return setApproval(a as Approval, ctx)
      ctx.ui.notify(`Approval is ${approval}. usage: /approval ${APPROVALS.join(" | ")}`, a ? "error" : "info")
    },
  })

  // Denied tools are not declared to the model. Codemode can still call tools
  // outside the active set, so tool_call below is the enforcement.
  const hide = () => {
    const active = pi.getActiveTools()
    const visible = active.filter((n) => toolVerdict(R, n) !== "deny")
    if (visible.length !== active.length) pi.setActiveTools(visible)
  }
  pi.on("session_start", hide)
  pi.on("before_agent_start", hide)

  pi.on("tool_call", (event, ctx) => enforce({ ...env, ...approvalEnv(ctx) }, event.toolName, event.input, ctx))

  pi.registerCommand("guardrails", {
    description: "What guardrails asked about or refused, newest first",
    handler: async (_args, ctx) => {
      const when = (iso: string) => new Date(iso).toLocaleString("sv")
      await showList(ctx, {
        title: "Guardrails",
        empty: "Nothing was asked about or refused yet.",
        rows: () =>
          lastLogged().reverse().map((e) => ({
            label: `${when(e.time)} ${e.outcome.padEnd(16)} ${e.what.replace(/\s+/g, " ")}`,
            dim: e.outcome === "allowed by you" || e.outcome === "allowed by score",
            detail: () => `${e.outcome} at ${when(e.time)}\n\nreason: ${e.reason}\n\n${e.what}`,
          })),
      })
    },
  })

  pi.on("tool_result", (event, ctx) => {
    if (["read", "edit", "write"].includes(event.toolName) && !event.isError)
      env.read!.add(realpath(absolute(env.home, ctx.cwd, String(event.input.path ?? event.input.file_path))))
    // A codemode script reads the whole result, and only its own output reaches the context.
    // Replacing content would also drop the structuredContent the script reads.
    if (event.parentToolCallId) return undefined
    let changed = false
    const content = event.content.map((part) => {
      if (part.type !== "text") return part
      const text = cap(part.text, R.maxOutputChars)
      if (text === undefined) return part
      changed = true
      return { ...part, text }
    })
    return changed ? { content } : undefined
  })
}

export default guardrails({})
