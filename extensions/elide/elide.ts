import type { ContextEvent } from "@earendil-works/pi-coding-agent"

type Messages = ContextEvent["messages"]

const KEEP = 10
// A placeholder is about 80 characters; a shorter result saves nothing.
const MIN_CHARS = 200


// The cut moves in steps of `keep`, so between `keep` and 2·keep - 1 results stay whole and the
// masked prefix, and the provider's cache of it, changes once every `keep` results instead of
// every turn.
export function elide(messages: Messages, keep = KEEP): Messages | undefined {
  const results = messages.filter((m: any) => m.role === "toolResult")
  const cut = new Set(results.slice(0, Math.max(0, Math.floor((results.length - keep) / keep) * keep)))
  let changed = false
  const out = messages.map((m: any) => {
    if (!cut.has(m)) return m
    const chars = m.content.reduce((n: number, p: any) => n + (p.type === "text" ? p.text.length : 0), 0)
    const images = m.content.filter((p: any) => p.type === "image").length
    if (chars < MIN_CHARS && !images) return m
    changed = true
    const text = `[Old ${m.toolName} output elided (${chars} characters${images ? `, ${images} images` : ""}). Run it again if you need it.]`
    return { ...m, content: [{ type: "text", text }] }
  })
  return changed ? out : undefined
}
