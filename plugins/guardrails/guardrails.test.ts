import assert from "node:assert/strict"
import { mkdtempSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { test } from "node:test"
import plugin, { commitRefusal, forAgent, targets } from "./index.ts"

const dir = mkdtempSync(path.join(tmpdir(), "guardrails-"))
writeFileSync(path.join(dir, "bad.txt"), "fix: x\n\nCo-Authored-By: someone\n")
writeFileSync(path.join(dir, "ok.txt"), "fix: retry on 503\n")
writeFileSync(path.join(dir, "a.txt"), "a\n")

test("commit refusal: forbidden messages", () => {
  for (const c of [
    `git commit -m "fix: x" -m "Co-Authored-By: Someone <n@a.com>"`,
    `git commit -m 'Generated with Foo'`,
    `git commit -m "ask claude"`,
    `git commit -m "CLAUDE did it"`,
    `git commit -m "AI review"`,
    `git commit --message="uses AI"`,
    `git commit -am "uses AI"`,
    `git -C x commit -m "uses AI"`,
    `git add . && git commit -m "uses AI"`,
    `git commit -F bad.txt`,
    `git commit --file=bad.txt`,
    `git commit -m "$(cat <<'EOF'\nfix\n\nCo-Authored-By: x\nEOF\n)"`,
  ])
    assert.ok(commitRefusal(c, dir), c)
})

test("commit refusal: allowed messages", () => {
  for (const c of [
    `git commit -m "fix: retry on 503"`,
    `git commit -m "fix: said hello and paint"`,
    `git commit -F ok.txt`,
    `git commit -F -`,
    `git commit`,
    `git log --grep AI`,
    `echo AI`,
  ])
    assert.equal(commitRefusal(c, dir), undefined, c)
})

test("forAgent keeps only rules at least as strict as the agent's blanket rule", () => {
  const ours = [
    { action: "edit", resource: "*", effect: "ask" as const },
    { action: "edit", resource: "/p/*", effect: "allow" as const },
    { action: "shell", resource: "git push*", effect: "ask" as const },
    { action: "shell", resource: "sudo *", effect: "deny" as const },
  ]
  const build = [{ action: "*", resource: "*", effect: "allow" as const }]
  assert.deepEqual(forAgent(build, ours), ours)
  const plan = [...build, { action: "edit", resource: "*", effect: "deny" as const }]
  assert.deepEqual(forAgent(plan, ours), ours.slice(2))
  const locked = [...build, { action: "*", resource: "*", effect: "deny" as const }]
  assert.deepEqual(forAgent(locked, ours), ours.slice(3))
})

test("patch targets", () => {
  const patchText = "*** Begin Patch\n*** Add File: new.txt\n+x\n*** Update File: a.txt\n@@\n*** Delete File: b.txt\n*** End Patch"
  assert.deepEqual(targets("patch", { patchText }, true), ["a.txt", "b.txt"])
  assert.deepEqual(targets("patch", { patchText }, false), ["new.txt", "a.txt", "b.txt"])
})

test("an existing file must be read in the session before an edit", async () => {
  const hooks: Record<string, (e: any) => void> = {}
  await plugin.setup({
    location: { directory: dir },
    agent: { transform: async () => {} },
    tool: { hook: async (name: string, fn: (e: any) => void) => void (hooks[name] = fn) },
  })
  const call = (tool: string, input: any, sessionID = "s1") => hooks["execute.before"]({ tool, input, sessionID })
  const done = (tool: string, input: any, sessionID = "s1") =>
    hooks["execute.after"]({ tool, input, sessionID, status: "completed" })

  assert.throws(() => call("edit", { path: "a.txt" }), /has not been read in this session/)
  assert.doesNotThrow(() => call("write", { path: "new.txt" }))
  done("read", { path: "a.txt" })
  assert.doesNotThrow(() => call("edit", { path: "a.txt" }))
  assert.throws(() => call("edit", { path: "a.txt" }, "s2"), /has not been read/)
  assert.throws(() => call("shell", { command: `git commit -m "AI"` }), /Commit refused/)
})
