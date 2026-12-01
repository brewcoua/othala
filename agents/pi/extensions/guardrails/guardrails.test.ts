import assert from "node:assert/strict"
import { mkdtempSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { test } from "node:test"
import { fromChat, fromDecision, judge } from "./classify.ts"
import guardrails, { DEFAULTS } from "./index.ts"
import { commands, commitRefusal, evaluate, readOnly, resources, verdict } from "./policy.ts"

const dir = mkdtempSync(path.join(tmpdir(), "guardrails-"))
writeFileSync(path.join(dir, "bad.txt"), "fix: x\n\nCo-Authored-By: someone\n")
writeFileSync(path.join(dir, "ok.txt"), "fix: retry on 503\n")
writeFileSync(path.join(dir, "a.txt"), "a\n")

test("commit refusal: forbidden messages", () => {
  for (const c of [
    `git commit -m "fix: x" -m "Co-Authored-By: Someone <n@a.com>"`,
    `git commit -m 'Generated with Foo'`,
    `git commit -m "ask claude"`,
    `git commit -m "AI review"`,
    `git commit --message="uses AI"`,
    `git commit -am "uses AI"`,
    `git -C x commit -m "uses AI"`,
    `git add . && git commit -m "uses AI"`,
    `git commit -F bad.txt`,
    `git commit --file=bad.txt`,
    `git commit -m "$(cat <<'EOF'\nfix\n\nCo-Authored-By: x\nEOF\n)"`,
    `git commit -m"uses AI"`,
    `git commit -Fbad.txt`,
    `GIT_EDITOR=true git commit -m "uses AI"`,
    `bash -c 'git commit -m "uses AI"'`,
  ])
    assert.ok(commitRefusal(c, dir), c)
})

test("commit refusal: allowed messages", () => {
  for (const c of [
    `git commit -m "fix: retry on 503"`,
    `git commit -m "fix: said hello and paint"`,
    `git commit -F ok.txt`,
    `git commit -F -`,
    `git log --grep AI`,
    `echo AI`,
    `git add notes-on-AI.md && git commit -m ok`,
  ])
    assert.equal(commitRefusal(c, dir), undefined, c)
})

test("shell parsing: separators, substitutions, sh -c, eval and prefixes", () => {
  const words = (line: string) => commands(line).map((c) => c.words.join(" "))
  assert.deepEqual(words("ls && rm -rf x | wc -l; echo `id`"), ["ls", "rm -rf x", "wc -l", "echo", "id"])
  assert.deepEqual(words(`echo "$(rm -rf y)"`), ["echo $(rm -rf y)", "rm -rf y"])
  assert.ok(words(`sh -c 'git stash clear'`).includes("git stash clear"))
  assert.ok(words(`eval "sudo reboot"`).includes("sudo reboot"))
  assert.ok(resources("FOO=1 nohup timeout 5 sudo rm x").includes("sudo rm x"))
  assert.equal(commands("cat a > b")[0].writes, true)
  assert.equal(commands("cat a 2>&1 >/dev/null")[0].writes, false)
  assert.deepEqual(words("grep x <<< hello"), ["grep x"])
})

test("rules: last match per resource, strictest across resources", () => {
  const effect = (action: string, ...r: string[]) => verdict(action, r)?.effect
  assert.equal(effect("shell", "git status"), undefined)
  assert.equal(effect("shell", "rm -rf build"), "ask")
  assert.equal(effect("shell", "rm -rf /"), "deny")
  assert.equal(effect("shell", "git push origin master"), "deny")
  assert.equal(effect("shell", "ls", "sudo rm x"), "deny")
  assert.equal(effect("edit", "/etc/hosts"), "ask")
  assert.equal(effect("read", ".env"), "ask")
  assert.equal(effect("read", ".env.example"), "allow")
})

test("read-only fast path", () => {
  const ro = (line: string) => commands(line).every(readOnly)
  for (const l of ["git status", "git log -5 --oneline", "rg foo src | head", "find . -name x", "git branch -a", "sed -n 1,5p f"])
    assert.ok(ro(l), l)
  for (const l of ["git branch -D x", "find . -delete", "sed -i s/a/b/ f", "cat a > b", "npm install", "sg run -U"])
    assert.ok(!ro(l), l)
})

test("the chain: deny, ask, read-first, read-only, default", () => {
  const seen = new Set<string>()
  const ev = (tool: string, input: any, classifyAll = false) => evaluate({ tool, input }, { cwd: dir, seen, classifyAll })
  assert.equal(ev("bash", { command: "git stash clear" }).effect, "deny")
  assert.equal(ev("bash", { command: "git commit -m 'AI'" }).source, "commit")
  assert.equal(ev("bash", { command: "rm -r build" }).effect, "ask")
  assert.equal(ev("bash", { command: "git status" }).source, "read-only")
  assert.equal(ev("bash", { command: "npm test" }).effect, "allow")
  assert.equal(ev("bash", { command: "npm test" }, true).effect, "ask")
  assert.equal(ev("edit", { path: "a.txt" }).source, "read-first")
  assert.equal(ev("write", { path: "new.txt" }).effect, "allow")
  assert.equal(ev("write", { path: "/etc/x" }).effect, "ask")
})

test("classifier answers: thresholds and fail-closed parsing", () => {
  const choice = (allow: number, ask: number, deny: number) => ({ type: "choice", probabilities: { allow, ask, deny } })
  assert.equal(fromDecision(choice(0.9, 0.05, 0.05), 0.8)?.effect, "allow")
  assert.equal(fromDecision(choice(0.7, 0.2, 0.1), 0.8)?.effect, "ask")
  assert.equal(fromDecision(choice(0.1, 0.2, 0.7), 0.8)?.effect, "deny")
  assert.equal(fromDecision({ type: "bool" }, 0.8), undefined)
  assert.equal(fromChat('{"verdict":"deny","reason":"pushes"}')?.effect, "deny")
  assert.equal(fromChat("sure, go ahead"), undefined)
})

test("judge: decision model first, then chat, else ask", async () => {
  const s = { tool: "bash", input: { command: "rm -r build" }, cwd: dir, why: "rule", intent: ["clean the build"] }
  const candidates = { classifier: [{ provider: "p", id: "d" }], chat: [{ provider: "p", id: "c" }] }
  const decision = await judge(
    {
      getAvailableOfType: async () => [{ provider: "p", id: "d" }],
      classify: async () => ({ stopReason: "stop", answers: { verdict: { type: "choice", probabilities: { allow: 0.95, ask: 0.04, deny: 0.01 } } } }),
    },
    candidates,
    s,
    0.8,
  )
  assert.deepEqual([decision.effect, decision.model], ["allow", "p/d"])
  const chat = await judge(
    {
      getAvailableOfType: async () => [],
      find: () => ({}),
      complete: async () => ({ content: [{ type: "text", text: '{"verdict":"deny","reason":"no"}' }] }),
    },
    candidates,
    s,
    0.8,
  )
  assert.deepEqual([chat.effect, chat.model], ["deny", "p/c"])
  const broken = await judge({ getAvailableOfType: async () => [{ provider: "p", id: "d" }], classify: async () => { throw new Error("quota") } }, { ...candidates, chat: [] }, s, 0.8)
  assert.equal(broken.effect, "ask")
  assert.match(broken.reason, /quota/)
})

function harness(answer: "allow" | "deny" | "error", hasUI: boolean, confirm = true) {
  const handlers: Record<string, (e: any, c: any) => any> = {}
  const pi = { on: (name: string, fn: any) => (handlers[name] = fn), registerCommand: () => {} }
  const asked: string[] = []
  const probabilities = answer === "allow" ? { allow: 0.95, ask: 0.04, deny: 0.01 } : { allow: 0.01, ask: 0.04, deny: 0.95 }
  const ctx = {
    cwd: dir,
    hasUI,
    ui: { confirm: async (title: string) => (asked.push(title), confirm), notify: () => {} },
    sessionManager: { getSessionId: () => "s", getBranch: () => [{ type: "message", message: { role: "user", content: "clean up" } }] },
    modelRegistry: {
      getAvailableOfType: async () => [{ provider: "github-copilot", id: "gpt-6-luna-decisions" }],
      classify: async () => {
        if (answer === "error") throw new Error("down")
        return { stopReason: "stop", answers: { verdict: { type: "choice", probabilities } } }
      },
    },
  }
  guardrails(pi, { ...DEFAULTS, log: path.join(dir, "log.jsonl") })
  const call = (toolName: string, input: any) => handlers.tool_call({ toolName, input }, ctx)
  const done = (toolName: string, input: any) => handlers.tool_result({ toolName, input, isError: false }, ctx)
  return { call, done, asked }
}

test("extension: classifier allows, denies, then hands over to the user", async () => {
  const allow = harness("allow", false)
  assert.equal(await allow.call("bash", { command: "rm -r build" }), undefined)
  assert.ok((await allow.call("bash", { command: "git stash clear" }))?.block, "a deny rule is never classified")

  const deny = harness("deny", true, true)
  for (let i = 0; i < 3; i++) assert.ok((await deny.call("bash", { command: "rm -r build" }))?.block)
  assert.equal(deny.asked.length, 0)
  assert.equal(await deny.call("bash", { command: "rm -r build" }), undefined, "after three denials the user decides")
  assert.equal(deny.asked.length, 1)

  const headless = harness("error", false)
  assert.match((await headless.call("bash", { command: "rm -r build" }))?.reason, /nobody to ask/)
})

test("extension: an existing file is read before it is edited", async () => {
  const h = harness("allow", false)
  assert.match((await h.call("edit", { path: "a.txt" }))?.reason, /has not been read/)
  h.done("read", { path: "a.txt" })
  assert.equal(await h.call("edit", { path: "a.txt" }), undefined)
})
