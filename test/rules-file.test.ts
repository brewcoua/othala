import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"

const read = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8")

// Pi's copy drops what guardrails enforces and names Pi's agents in rule 10; the rest must not drift.
test("pi/AGENTS.md: sections 1 to 9 are AGENTS.md's, without the read rule", () => {
  const sections = (t: string) => t.split(/^## /m)
  const full = sections(read("AGENTS.md").replace("NEVER edit a file you have not read this session.\n\n", ""))
  const pi = sections(read("pi/AGENTS.md"))
  assert.deepEqual(pi.slice(0, 10), full.slice(0, 10))
  assert.deepEqual(pi.map((s) => s.split("\n")[0]).slice(10), ["10. Delegate the reading"])
})
