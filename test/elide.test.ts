import assert from "node:assert/strict"
import { test } from "node:test"
import { elide } from "../extensions/elide/elide.ts"

const result = (i: number, text = "x".repeat(300)): any => ({ role: "toolResult", toolCallId: `c${i}`, toolName: "read", content: [{ type: "text", text }], isError: false, timestamp: i })
const run = (n: number, at = (i: number) => result(i)): any[] => [{ role: "user", content: "go", timestamp: 0 }, ...Array.from({ length: n }, (_, i) => at(i))] as any[]
const elided = (out: any[] | undefined) => (out ?? []).filter((m) => m.content[0]?.text?.startsWith("[Old")).map((m) => m.toolCallId)

test("elide: under 2·keep results nothing changes", () => {
  assert.equal(elide(run(19), 10), undefined)
})

test("elide: the cut moves in steps of keep, so the masked prefix is stable between steps", () => {
  assert.deepEqual(elided(elide(run(20), 10)), Array.from({ length: 10 }, (_, i) => `c${i}`))
  assert.deepEqual(elided(elide(run(29), 10)), elided(elide(run(20), 10)))
  assert.equal(elided(elide(run(30), 10)).length, 20)
})

test("elide: the placeholder names the tool and the size; short results and other roles are kept", () => {
  const out: any[] = elide(run(20, (i) => (i === 0 ? result(i, "short") : result(i))), 10)!
  assert.equal(out[0].content, "go")
  assert.equal(out[1].content[0].text, "short")
  assert.equal(out[2].content[0].text, "[Old read output elided (300 characters). Run it again if you need it.]")
  assert.equal(out[2].toolCallId, "c1")
})

test("elide: an image counts toward the size and is dropped", () => {
  const out: any[] = elide(run(20, (i) => ({ ...result(i, "img"), content: [{ type: "image", data: "AAAA", mimeType: "image/png" }] })), 10)!
  assert.deepEqual(out[1].content, [{ type: "text", text: "[Old read output elided (0 characters, 1 images). Run it again if you need it.]" }])
})
