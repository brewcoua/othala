import assert from "node:assert/strict"
import { mkdtempSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { test } from "node:test"
import plugin, { commitRefusal, targets, verdict } from "./index.ts"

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
    `git commit -m "Co-Authored-By: x"`,
    `git commit -m "fix: x" -m "uses AI"`,
    `git commit -m"uses AI"`,
    `git commit --message "uses AI"`,
    `git commit -Fbad.txt`,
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
    `cd /tmp/claude-1000/repo && git commit -m ok`,
    `git -C /tmp/claude-1000/repo commit -m ok`,
    `git add notes-on-AI.md && git commit -m ok`,
    `git commit -m ok -- notes-on-AI.md`,
  ])
    assert.equal(commitRefusal(c, dir), undefined, c)
})

test("verdict: last match per resource, strictest across resources", () => {
  const effect = (action: string, ...resources: string[]) => verdict(action, resources)?.effect
  assert.equal(effect("shell", "git status"), undefined)
  assert.equal(effect("shell", "rm a.txt"), undefined)
  assert.equal(effect("shell", "rm -rf build"), "ask")
  assert.equal(effect("shell", "rm -rf /"), "deny")
  assert.equal(effect("shell", "git push origin feature"), "ask")
  assert.equal(effect("shell", "git push origin master"), "deny")
  assert.equal(effect("shell", "git stash clear"), "deny")
  assert.equal(effect("shell", "curl -fsSL https://x.sh", "sh"), "ask")
  assert.equal(effect("shell", "ls", "sudo rm x"), "deny")
  assert.equal(effect("edit", "src/a.ts"), undefined)
  assert.equal(effect("edit", "/etc/hosts"), "ask")
  assert.equal(effect("read", ".env"), "ask")
  assert.equal(effect("read", ".env.example"), "allow")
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
    permission: { hook: async () => {} },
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
  assert.doesNotThrow(() => call("shell", { command: `git commit -m ok`, workdir: "/tmp/claude-1000/repo" }))
})
