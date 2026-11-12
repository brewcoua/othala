/**
 * Session cost and token ceiling. OpenCode's `steps` caps iterations but nothing
 * caps spend, so a loop that keeps making progress-shaped tool calls can run
 * indefinitely. Tracks the running total from message.updated events, warns once
 * at the soft limit, and refuses further tool execution past the hard one.
 *
 * Override per machine with OPENCODE_BUDGET_USD / OPENCODE_BUDGET_TOKENS,
 * or set OPENCODE_BUDGET_USD=0 to disable.
 *
 * @typedef {import("@opencode-ai/plugin").Plugin} Plugin
 */

const num = (name, fallback) => {
  const raw = process.env[name]
  if (raw === undefined || raw === "") return fallback
  const value = Number(raw)
  return Number.isFinite(value) ? value : fallback
}

const HARD_USD = num("OPENCODE_BUDGET_USD", 2.0)
const HARD_TOKENS = num("OPENCODE_BUDGET_TOKENS", 5_000_000)
const MAX_OUTPUT_TOKENS = num("OPENCODE_MAX_OUTPUT_TOKENS", 8192)

const WARNING_LEVELS = [0.25, 0.5, 0.75];

/** @type {Map<string, { cost: number, tokens: number, seen: Map<string, {cost: number, tokens: number}>, warnedAt: number | null, stopped: boolean }>} */
const sessions = new Map()

const state = (id) => {
  let s = sessions.get(id)
  if (!s) {
    s = { cost: 0, tokens: 0, seen: new Map(), warnedAt: null, stopped: false }
    sessions.set(id, s)
  }
  return s
}

const usd = (n) => `$${n.toFixed(2)}`

const tokens = (n) => {
  const abs = Math.abs(n);
  const sign = n < 0 ? '-' : '';

  if (abs >= 1e12) return sign + (abs / 1e12).toFixed(2).replace(/\.00$|(\.\d)0$/, '$1') + 'T';
  if (abs >= 1e9)  return sign + (abs / 1e9).toFixed(2).replace(/\.00$|(\.\d)0$/, '$1') + 'B';
  if (abs >= 1e6)  return sign + (abs / 1e6).toFixed(2).replace(/\.00$|(\.\d)0$/, '$1') + 'M';
  if (abs >= 1e3)  return sign + (abs / 1e3).toFixed(1).replace(/\.0$/, '') + 'K';
  return sign + abs.toLocaleString(); // nice commas for raw tokens
}

const warning = (cost, tokens, level) => {
  const levelStr = (level * 100).toLocaleString()
  const cap = [
    cost >= HARD_USD * level,
    tokens >= HARD_TOKENS * level
  ]
  let message;
  switch (cap) {
    case [true, false]:
      message = `Budget at ${levelStr}%: ${usd(s.cost)} of ${usd(HARD_USD)}.`;
      break;
    case [false, true]:
      message = `Budget at ${levelStr}%: ${tokens(s.tokens)} of ${tokens(HARD_TOKENS)} tokens.`;
      break;
    default:
      message = `Budget at ${levelStr}%: ${usd(s.cost)}/${usd(HARD_USD)}, ${tokens(s.tokens)}/${tokens(HARD_TOKENS)} tokens.`;
  }

  return message
}

/** @type {Plugin} */
export const Budget = async ({ client }) => {
  const toast = async (message, variant) => {
    try {
      await client.tui.showToast({ body: { message, variant } })
    } catch {
      // The TUI is not attached in headless runs. The thrown error on the hard
      // limit is what actually stops the loop, so a missing toast is harmless.
    }
  }

  return {
    event: async ({ event }) => {
      if (event.type === "session.deleted") {
        sessions.delete(event.properties?.info?.id)
        return
      }
      if (event.type !== "message.updated") return

      const info = event.properties?.info
      if (!info || info.role !== "assistant" || !info.sessionID) return

      // A message is updated repeatedly as it streams; store the latest figure per
      // message id and re-total, rather than accumulating the same message twice.
      const s = state(info.sessionID)
      const t = info.tokens ?? {}
      s.seen.set(info.id, {
        cost: info.cost ?? 0,
        tokens: (t.input ?? 0) + (t.output ?? 0) + (t.reasoning ?? 0),
      })
      s.cost = 0
      s.tokens = 0
      for (const entry of s.seen.values()) {
        s.cost += entry.cost
        s.tokens += entry.tokens
      }

      if (HARD_USD <= 0) return
      const overHard = s.cost >= HARD_USD ||s.tokens >= HARD_TOKENS
      const levelOver = WARNING_LEVELS.find((k) => s.cost >= HARD_USD * k || s.cost >= HARD_TOKENS * k)

      if (overHard && !s.stopped) {
        s.stopped = true
        await toast(`Budget reached: ${usd(s.cost)} / ${tokens(s.tokens)} tokens. Tools blocked.`, "error")
        return
      }
      if (levelOver !== undefined && (s.warnedAt === null || s.warnedAt < levelOver)) {
        s.warnedAt = levelOver
        await toast(warning(s.cost, s.tokens, levelOver), "warning")
      }
    },

    "tool.execute.before": async (input) => {
      const s = sessions.get(input.sessionID)
      if (!s?.stopped) return
      throw new Error(
        `Session budget exhausted: ${usd(s.cost)} and ${s.tokens.toLocaleString()} tokens spent (limit ${usd(HARD_USD)} / ${HARD_TOKENS.toLocaleString()}). Stop. Report what is done, what is verified, and what remains, then let the user decide whether to continue.`,
      )
    },

    "chat.params": async (_input, output) => {
      if (output.maxOutputTokens === undefined || output.maxOutputTokens > MAX_OUTPUT_TOKENS) {
        output.maxOutputTokens = MAX_OUTPUT_TOKENS
      }
    },
  }
}
