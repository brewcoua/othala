// The deterministic half of the guardrails: shell parsing, rules, the read-only fast path, read before
// edit and the commit rule. No Pi imports, so `node --test` runs it as is.
import { existsSync, readFileSync, realpathSync } from "node:fs"
import path from "node:path"

export type Effect = "allow" | "ask" | "deny"
export type Rule = { action: string; resource: string; effect: Effect }
export type Verdict = { effect: Effect; reason: string; source: "rule" | "commit" | "read-first" | "read-only" | "default" }

const rank: Record<Effect, number> = { allow: 0, ask: 1, deny: 2 }

export const RULES: Rule[] = JSON.parse(readFileSync(new URL("./rules.json", import.meta.url), "utf8"))

// OpenCode's Wildcard.match, which rules.json was written for: `*` is anything, a trailing ` *` makes
// the arguments optional.
export function match(input: string, pattern: string): boolean {
  let escaped = pattern
    .replaceAll("\\", "/")
    .replace(/[.+^${}()|[\]\\]/g, "\\$&")
    .replace(/\*/g, ".*")
    .replace(/\?/g, ".")
  if (escaped.endsWith(" .*")) escaped = escaped.slice(0, -3) + "( .*)?"
  return new RegExp("^" + escaped + "$", "s").test(input.replaceAll("\\", "/"))
}

// The last matching rule per resource, the strictest across resources.
export function verdict(action: string, resources: readonly string[], rules: readonly Rule[] = RULES): Rule | undefined {
  let strictest: Rule | undefined
  for (const resource of resources) {
    const rule = rules.findLast((r) => r.action === action && match(resource, r.resource))
    if (rule && (!strictest || rank[rule.effect] > rank[strictest.effect])) strictest = rule
  }
  return strictest
}

// --- shell -------------------------------------------------------------------------------------------

export type Command = { words: string[]; writes: boolean }

const SHELLS = new Set(["sh", "bash", "zsh", "dash", "ksh", "fish"])
// Words that run the rest of the line as a command.
const PREFIXES = new Set(["env", "nohup", "nice", "time", "command", "exec", "builtin", "stdbuf", "ionice", "setsid"])

// Simple commands of a shell line: quotes and backslashes resolved, split at ; & | ( ) ` and newlines.
// Nothing is expanded, but the commands inside $(…) and `…` in double quotes, and the scripts given to
// `sh -c` or `eval`, are parsed too and added. An unquoted > to anything but /dev/null or a descriptor
// marks the command as writing.
export function commands(line: string, depth = 0): Command[] {
  const out: Command[] = []
  const nested: string[] = []
  let current: Command = { words: [], writes: false }
  let word: string | undefined
  const end = () => {
    if (word !== undefined) current.words.push(word)
    word = undefined
  }
  const close = () => {
    end()
    if (current.words.length) out.push(current)
    current = { words: [], writes: false }
  }
  for (let i = 0; i < line.length; i++) {
    const c = line[i]
    if (c === "'") {
      const stop = line.indexOf("'", i + 1) === -1 ? line.length : line.indexOf("'", i + 1)
      word = (word ?? "") + line.slice(i + 1, stop)
      i = stop
    } else if (c === '"') {
      word ??= ""
      const start = word.length
      for (i++; i < line.length && line[i] !== '"'; i++) word += line[i] === "\\" ? (line[++i] ?? "") : line[i]
      nested.push(...substitutions(word.slice(start)))
    } else if (c === "\\") word = (word ?? "") + (line[++i] ?? "")
    else if (c === ">") {
      // A descriptor number just before (2>) belongs to the redirection, not the command.
      if (word !== undefined && /^\d+$/.test(word)) word = undefined
      end()
      let j = i + 1
      if (line[j] === ">" || line[j] === "&" || line[j] === "|") j++
      while (line[j] === " " || line[j] === "\t") j++
      let target = ""
      while (j < line.length && !/[\s;&|()`<>]/.test(line[j])) target += line[j++]
      if (line[i + 1] === "&" && /^\d+$/.test(target)) target = "&" + target
      if (target !== "/dev/null" && !target.startsWith("&")) current.writes = true
      i = j - 1
    } else if (c === "<") {
      end()
      // Here-strings and heredoc markers name input, not a command; skip the marker word.
      let j = i + 1
      while (line[j] === "<" || line[j] === "-") j++
      while (line[j] === " ") j++
      if (line[j] === "'" || line[j] === '"') {
        const q = line[j]
        const stop = line.indexOf(q, j + 1)
        j = stop === -1 ? line.length : stop + 1
      } else while (j < line.length && !/[\s;&|()`]/.test(line[j])) j++
      i = j - 1
    } else if (/[;&|()`\n]/.test(c)) close()
    else if (c === " " || c === "\t" || c === "\r") end()
    else word = (word ?? "") + c
  }
  close()
  if (depth < 4) {
    for (const command of [...out]) {
      const w = command.words
      const at = SHELLS.has(path.basename(w[0] ?? "")) ? w.indexOf("-c") : -1
      if (at !== -1 && w[at + 1] !== undefined) out.push(...commands(w[at + 1], depth + 1))
      if (w[0] === "eval" && w.length > 1) out.push(...commands(w.slice(1).join(" "), depth + 1))
    }
    for (const script of nested) out.push(...commands(script, depth + 1))
  }
  return out
}

// The scripts of each $(…) and `…` in a double-quoted string.
function substitutions(text: string): string[] {
  const found: string[] = []
  for (let i = 0; i < text.length; i++) {
    if (text[i] === "`") {
      const stop = text.indexOf("`", i + 1)
      if (stop === -1) break
      found.push(text.slice(i + 1, stop))
      i = stop
    } else if (text[i] === "$" && text[i + 1] === "(") {
      let level = 0
      let j = i + 1
      for (; j < text.length; j++) {
        if (text[j] === "(") level++
        else if (text[j] === ")" && --level === 0) break
      }
      found.push(text.slice(i + 2, j))
      i = j
    }
  }
  return found
}

// The words with leading assignments and runner prefixes (env, nohup, timeout 5…) removed.
export function stripped(words: string[]): string[] {
  let i = 0
  while (i < words.length) {
    const w = words[i]
    if (/^[A-Za-z_][A-Za-z0-9_]*=/.test(w)) i++
    else if (PREFIXES.has(w)) {
      i++
      while (i < words.length && words[i].startsWith("-")) i++
    } else if (w === "timeout") {
      i++
      while (i < words.length && words[i].startsWith("-")) i++
      i++
    } else break
  }
  return words.slice(i)
}

// What the shell rules see for each command: the command as written and without its prefixes.
export function resources(line: string): string[] {
  const out = new Set<string>()
  for (const { words } of commands(line)) {
    out.add(words.join(" "))
    const bare = stripped(words)
    if (bare.length) out.add(bare.join(" "))
  }
  return [...out]
}

// --- read-only fast path ---------------------------------------------------------------------------

const READ_ONLY = new Set([
  "ls", "cat", "head", "tail", "wc", "rg", "grep", "egrep", "fgrep", "fd", "tree", "file", "stat", "pwd",
  "echo", "printf", "which", "type", "du", "df", "sort", "uniq", "cut", "tr", "diff", "cmp", "comm", "jq",
  "yq", "tokei", "basename", "dirname", "realpath", "readlink", "date", "uname", "id", "whoami", "true",
  "false", "test", "[", "nl", "column", "less", "more", "hexdump", "xxd", "od", "md5sum", "sha256sum",
  "difft", "bat", "ctags", "hyperfine", "seq", "sleep", "ps", "pgrep", "free", "uptime", "lsblk", "man",
])
const GIT_READ_ONLY = new Set([
  "status", "log", "diff", "show", "blame", "rev-parse", "ls-files", "ls-tree", "grep", "describe",
  "shortlog", "cat-file", "merge-base", "name-rev", "rev-list", "reflog", "whatchanged", "count-objects",
])
const GIT_ARG_OPTIONS = new Set(["-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"])

function gitSubcommand(words: string[]): { sub: string | undefined; rest: string[] } {
  let i = 1
  for (; i < words.length && words[i].startsWith("-"); i++) if (GIT_ARG_OPTIONS.has(words[i])) i++
  return { sub: words[i], rest: words.slice(i + 1) }
}

export function readOnly(command: Command): boolean {
  if (command.writes) return false
  const w = stripped(command.words)
  const name = path.basename(w[0] ?? "")
  if (name === "git") {
    const { sub, rest } = gitSubcommand(w)
    if (sub === "branch" || sub === "tag" || sub === "remote" || sub === "stash")
      return rest.every((a) => ["-a", "-r", "-v", "-vv", "--list", "-l", "list", "show"].includes(a))
    if (sub === "reflog") return rest.every((a) => !["delete", "expire"].includes(a))
    return sub !== undefined && GIT_READ_ONLY.has(sub) && !rest.includes("--output")
  }
  if (name === "find") return !w.some((a) => ["-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fls"].includes(a))
  if (name === "sed") return !w.some((a) => /^-[a-zA-Z]*i/.test(a) || a.startsWith("--in-place"))
  if (name === "sg" || name === "ast-grep") return !w.some((a) => ["-U", "--update-all", "-i", "--interactive"].includes(a))
  return READ_ONLY.has(name)
}

// --- commit rule -----------------------------------------------------------------------------------

const FORBIDDEN: [RegExp, string][] = [
  [/Co-Authored-By/i, "a Co-Authored-By line"],
  [/Generated with/i, 'a "Generated with" line'],
  [/\bclaude\b/i, "Claude"],
  [/\bAI\b/, "AI"],
]

const readText = (file: string) => {
  try {
    return readFileSync(file, "utf8")
  } catch {
    return ""
  }
}

// The -m/--message values and -F/--file names of every `git commit` in the line.
function commitMessages(line: string) {
  const messages: string[] = []
  const files: string[] = []
  for (const { words } of commands(line)) {
    const w = stripped(words)
    if (path.basename(w[0] ?? "") !== "git") continue
    let i = 1
    for (; i < w.length && w[i].startsWith("-"); i++) if (GIT_ARG_OPTIONS.has(w[i])) i++
    if (w[i] !== "commit") continue
    for (i++; i < w.length && w[i] !== "--"; i++) {
      const long = w[i].match(/^--(message|file)(?:=(.*))?$/s)
      // A short option cluster such as -am: the value of m or F is the rest of the word or the next word.
      const at = long || !/^-[^-]/.test(w[i]) ? -1 : w[i].search(/[mF]/)
      if (!long && at === -1) continue
      const kind = long ? long[1][0] : w[i][at]
      const value = long ? (long[2] ?? w[++i]) : w[i].length > at + 1 ? w[i].slice(at + 1) : w[++i]
      if (value !== undefined) (kind === "m" ? messages : files).push(value)
    }
  }
  return { messages, files }
}

export function commitRefusal(line: string, cwd: string): string | undefined {
  const { messages, files } = commitMessages(line)
  const contents = files.filter((file) => file !== "-").map((file) => readText(path.resolve(cwd, file)))
  const hit = FORBIDDEN.find(([re]) => re.test([...messages, ...contents].join("\n")))
  if (hit)
    return `Commit refused: the message contains ${hit[1]}. Commit messages carry no Co-Authored-By or "Generated with" line and never mention Claude or AI.`
}

// --- the chain -------------------------------------------------------------------------------------

export type Call = { tool: string; input: any }
export type Context = { cwd: string; seen: ReadonlySet<string>; classifyAll?: boolean; rules?: readonly Rule[] }

const real = (file: string) => {
  try {
    return realpathSync(file)
  } catch {
    return file
  }
}
export const absolute = (cwd: string, file: string) => real(path.resolve(cwd, file))

// A path as the rules name it: relative inside the project, absolute outside, as OpenCode did.
function ruleName(cwd: string, file: string): string {
  const abs = path.resolve(cwd, file)
  const rel = path.relative(cwd, abs)
  return rel.startsWith("..") || path.isAbsolute(rel) ? abs : rel
}

export const FILE_TOOLS = new Set(["read", "edit", "write"])

// Deny beats ask beats allow. `default` means no rule spoke: the call runs unless `classifyAll` sends
// every bash line that is not read-only to the classifier.
export function evaluate(call: Call, ctx: Context): Verdict {
  const rules = ctx.rules ?? RULES
  if (call.tool === "bash" && typeof call.input?.command === "string") {
    const line: string = call.input.command
    const refusal = commitRefusal(line, path.resolve(ctx.cwd, call.input.cwd ?? "."))
    if (refusal) return { effect: "deny", reason: refusal, source: "commit" }
    const rule = verdict("shell", resources(line), rules)
    if (rule) return { effect: rule.effect, reason: `rule: shell "${rule.resource}" is ${rule.effect}`, source: "rule" }
    const parsed = commands(line)
    if (parsed.every(readOnly)) return { effect: "allow", reason: "read-only", source: "read-only" }
    return ctx.classifyAll
      ? { effect: "ask", reason: "not read-only", source: "default" }
      : { effect: "allow", reason: "no rule", source: "default" }
  }
  if (FILE_TOOLS.has(call.tool) && typeof call.input?.path === "string") {
    const file: string = call.input.path
    if (call.tool !== "read") {
      const abs = absolute(ctx.cwd, file)
      if (existsSync(abs) && !ctx.seen.has(abs))
        return { effect: "deny", reason: `${file} has not been read in this session; read it first`, source: "read-first" }
    }
    const action = call.tool === "read" ? "read" : "edit"
    const rule = verdict(action, [ruleName(ctx.cwd, file)], rules)
    if (rule) return { effect: rule.effect, reason: `rule: ${action} "${rule.resource}" is ${rule.effect}`, source: "rule" }
  }
  return { effect: "allow", reason: "no rule", source: "default" }
}
