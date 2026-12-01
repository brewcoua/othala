import assert from "node:assert/strict"
import { test } from "node:test"
import failover, { candidates, DEFAULTS, isUsageError } from "./index.ts"

const chains = [["github-copilot/opus", "opencode-go/kimi", "ollama/qwen"]]

test("usage errors are recognised, others are not", () => {
  assert.ok(isUsageError("429 Too Many Requests", DEFAULTS.patterns))
  assert.ok(isUsageError("You have exhausted your premium requests", DEFAULTS.patterns))
  assert.ok(!isUsageError("connection reset", DEFAULTS.patterns))
  assert.ok(!isUsageError(undefined, DEFAULTS.patterns))
})

test("candidates: rest of the chain, wrapped, skipping cooling providers", () => {
  const now = 1000
  assert.deepEqual(candidates(chains, "github-copilot/opus", new Map(), now), ["opencode-go/kimi", "ollama/qwen"])
  assert.deepEqual(candidates(chains, "opencode-go/kimi", new Map([["github-copilot", now + 1]]), now), ["ollama/qwen"])
  assert.deepEqual(candidates(chains, "other/x", new Map(), now), [])
})

test("a usage error switches model and continues; anything else does nothing", async () => {
  let handler: any
  const set: string[] = []
  const pi = {
    on: (_: string, fn: any) => (handler = fn),
    registerCommand: () => {},
    setModel: async (m: any) => (set.push(m.ref), m.ref !== "opencode-go/kimi"),
  }
  failover(pi, { ...DEFAULTS, chains })
  const ctx = (errorMessage: string) => ({
    model: { provider: "github-copilot", id: "opus" },
    modelRegistry: { find: (p: string, id: string) => ({ ref: `${p}/${id}` }) },
    ui: { notify: () => {} },
    sessionManager: { getBranch: () => [{ type: "message", message: { role: "assistant", stopReason: "error", errorMessage } }] },
  })
  assert.equal(await handler({ entries: [] }, ctx("socket hang up")), undefined)
  const result = await handler({ entries: [] }, ctx("rate limit exceeded"))
  assert.deepEqual(set, ["opencode-go/kimi", "ollama/qwen"], "a model without credentials is skipped")
  assert.equal(result.continue, true)
  assert.match(result.entries[0].content, /Switched to ollama\/qwen/)
})
