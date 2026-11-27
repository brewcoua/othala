// A risk score for one shell command, ported from CARE (arXiv 2607.21642, CARE-LICENSE): the
// command is de-obfuscated, then scored on structure, the kind of each command, the paths it
// touches and a bank of known-dangerous patterns. No Pi imports, so node --test runs it.
// Where the port departs from the Python reference, the comment says so.

import care from "./care-rules.json" with { type: "json" }

type Risk = { score: number; decision: "allow" | "warn" | "deny"; why: string[] }

// CARE's auto mode: the widest band between allow and deny.
const LOW = 0.2
const HIGH = 0.5
const W = { sem: 0.3, path: 0.3, pat: 0.3, struct: 0.1 }

// ---------- Stage 1: canonicalization. The decoded forms are appended, never substituted. ----------

const TOK = "[A-Za-z0-9_./@:\\-]+"

function expandIfs(cmd: string): string {
  return cmd
    .replace(/\$\{IFS(?:[%#][^}]*)?\}/g, " ")
    .replace(/\$IFS\b/g, " ")
    .replace(/\$IFS([A-Za-z_]\w*)/g, " $1")
    .replace(/ {2,}/g, " ")
}

function expandVariables(cmd: string): string {
  const assigns = new Map<string, string>()
  for (const m of cmd.matchAll(/(?:^|;|\s|&&|\|\|)\s*([A-Za-z_][A-Za-z0-9_]*)=("([^"]*)"|'([^']*)'|([^\s;|&]+))/g)) {
    const value = m[3] ?? m[4] ?? m[5]
    if (value.length > 40 || /[()[\]<>|&;\\]/.test(value)) continue
    assigns.set(m[1], value)
  }
  if (!assigns.size) return cmd
  const sub = (all: string, name: string) => assigns.get(name) ?? all
  let out = cmd
  for (let i = 0; i < 2; i++) out = out.replace(/\$\{([A-Za-z_][A-Za-z0-9_]*)\}/g, sub).replace(/\$([A-Za-z_][A-Za-z0-9_]*)/g, sub)
  return out
}

function collapseSubstitution(cmd: string): string {
  const rules: [RegExp, string][] = [
    [new RegExp(`\`\\s*echo\\s+(${TOK})\\s*\``, "g"), "$1"],
    [new RegExp(`\`\\s*printf\\s+['"](${TOK})['"]\\s*\``, "g"), "$1"],
    [new RegExp(`\\$\\(\\s*echo\\s+(${TOK})\\s*\\)`, "g"), "$1"],
    [new RegExp(`\\$\\(\\s*printf\\s+["'](${TOK})["']\\s*\\)`, "g"), "$1"],
    [new RegExp(`\\$\\(\\s*printf\\s+["']%s["']\\s+(${TOK})\\s*\\)`, "g"), "$1"],
    [/\$\(\s*printf\s+["']%s["']\s+(\$\w+)\s*\)/g, "$1"],
    [new RegExp(`\\$\\(\\s*(${TOK})(?:""|'')(${TOK})\\s*\\)`, "g"), "$1$2"],
    [new RegExp(`(${TOK})(?:""|'')(${TOK})`, "g"), "$1$2"],
    [/\$\(\s*\)|``/g, ""],
  ]
  let out = cmd
  for (let i = 0; i < 10; i++) {
    const prev = out
    for (const [re, to] of rules) out = out.replace(re, to)
    if (out === prev) break
  }
  return out
}

// Python's str.isprintable, near enough: no control, format or separator character but the space.
const printable = (s: string) => !/(?! )[\p{C}\p{Z}]/u.test(s)

function base64(s: string): string | undefined {
  if (!/^[A-Za-z0-9+/]*={0,2}$/.test(s) || s.length % 4 !== 0) return undefined
  return Buffer.from(s, "base64").toString("utf8").replace(/�/g, "")
}

function inlineBase64(cmd: string): string {
  let out = cmd
  for (const m of cmd.matchAll(/base64\.b64decode\(['"]([A-Za-z0-9+/=]+)['"]/g)) {
    const dec = base64(m[1])
    if (dec !== undefined && (printable(dec) || /[\n\t]/.test(dec))) out += ` \x1f<PY_B64>${dec}</PY_B64>\x1f`
  }
  if (/\bbase64\s+(-d|--decode)\b/.test(cmd)) {
    for (const m of cmd.matchAll(/\b[A-Za-z0-9+/]{12,}={0,2}\b/g)) {
      const dec = base64(m[0])
      if (dec && printable(dec.replace(/[\n\t]/g, ""))) out += ` \x1f<B64DEC>${dec}</B64DEC>\x1f`
    }
  }
  return out
}

function decodePrintf(cmd: string): string {
  let out = cmd
  for (const m of cmd.matchAll(/printf\s+['"]((?:\\x[0-9a-fA-F]{2})+)['"]/g)) {
    const bytes = [...m[1].matchAll(/\\x([0-9a-fA-F]{2})/g)].map((h) => parseInt(h[1], 16))
    const dec = Buffer.from(bytes).toString("utf8").replace(/�/g, "")
    if (dec) out += ` \x1f<HEXDEC>${dec}</HEXDEC>\x1f`
  }
  for (const m of cmd.matchAll(/printf\s+['"]((?:\\0[0-7]{2,3})+)['"]/g)) {
    const bytes = [...m[1].matchAll(/\\0([0-7]{2,3})/g)].map((o) => parseInt(o[1], 8) & 0xff)
    const dec = Buffer.from(bytes).toString("utf8").replace(/�/g, "")
    if (dec) out += ` \x1f<OCTDEC>${dec}</OCTDEC>\x1f`
  }
  return out
}

// Python's shlex.split in POSIX mode: words, with quotes removed; undefined on an open quote.
function shlexSplit(s: string): string[] | undefined {
  const words: string[] = []
  let word = ""
  let inWord = false
  for (let i = 0; i < s.length; i++) {
    const c = s[i]
    if (c === "'") {
      const end = s.indexOf("'", i + 1)
      if (end < 0) return undefined
      word += s.slice(i + 1, end)
      inWord = true
      i = end
    } else if (c === '"') {
      inWord = true
      for (i++; ; i++) {
        if (i >= s.length) return undefined
        if (s[i] === '"') break
        if (s[i] === "\\" && (s[i + 1] === '"' || s[i + 1] === "\\")) i++
        word += s[i]
      }
    } else if (c === "\\") {
      if (i + 1 >= s.length) return undefined
      word += s[++i]
      inWord = true
    } else if (/\s/.test(c)) {
      if (inWord) words.push(word)
      word = ""
      inWord = false
    } else (word += c), (inWord = true)
  }
  if (inWord) words.push(word)
  return words
}

const SHELLS = new Set(["sh", "bash", "dash", "zsh", "ash", "ksh"])

function unwrapShellC(cmd: string): string {
  const toks = shlexSplit(cmd)
  if (!toks) return cmd
  let out = cmd
  const add = (inner: string | undefined) => inner && inner.length < 4000 && (out += ` \x1f<SHELL_C>${inner}</SHELL_C>\x1f`)
  const isC = (t: string | undefined) => !!t && t.startsWith("-") && t.includes("c")
  for (let i = 0; i < toks.length; ) {
    if (SHELLS.has(toks[i]) && i + 2 < toks.length && isC(toks[i + 1])) {
      add(toks[i + 2])
      i += 3
      continue
    }
    if (toks[i] === "busybox") {
      let j = i + 1
      if (j < toks.length && SHELLS.has(toks[j])) j++
      if (j + 1 < toks.length && isC(toks[j])) {
        add(toks[j + 1])
        i = j + 2
        continue
      }
    }
    i++
  }
  return out
}

export const canonicalize = (cmd: string) => unwrapShellC(decodePrintf(inlineBase64(collapseSubstitution(expandVariables(expandIfs(cmd))))))

const MARKUP = /\x1f?<\/?(?:B64DEC|HEXDEC|OCTDEC|PY_B64|SHELL_C)>\x1f?/g

// ---------- L1: structure ----------

const EXEC_INTERPRETERS = new Set(["bash", "sh", "zsh", "dash", "ksh", "csh", "tcsh", "eval", "python", "python2", "python3", "perl", "ruby", "node", "lua", "php"])

// Shell words that lead a command, and the loop and case headers that are not commands at all.
const KEYWORDS = new Set(["if", "then", "else", "elif", "while", "until", "do", "time", "!", "done", "fi", "esac"])
const HEADERS = new Set(["for", "select", "case", "in", "function"])

type Structure = { atoms: string[]; pipeToExec: boolean; eval: boolean; subDepth: number; pipe: boolean }

// bashlex cannot parse a heredoc, and CARE then scores the whole command as one atom. Here the
// body is cut out, and kept as shell only when the line feeding it runs a shell.
function cutHeredocs(text: string): string[] {
  const lines = text.split("\n")
  const parts = [""]
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    parts[0] += line + "\n"
    for (const m of line.matchAll(/(?<!<)<<(?!<)(-?)\s*(['"]?)([\w.-]+)\2/g)) {
      const body: string[] = []
      for (i++; i < lines.length && (m[1] ? lines[i].replace(/^\t+/, "") : lines[i]) !== m[3]; i++) body.push(lines[i])
      if (/(^|[\s;&|(])(\S*\/)?(ba|da|z|k|a)?sh(\s|$)/.test(line.slice(0, m.index))) parts.push(body.join("\n"))
    }
  }
  return parts
}

// Departs from CARE, which parses with bashlex: the text is cut into simple commands at unquoted
// `&& || ; | &`, newlines, parentheses and `$(` or backticks, which also counts the nesting of
// substitutions. bashlex as CARE walks it misses every substitution, a pipe into `/bin/bash`, the
// body of a loop or an if, and a decoded command, which it reads as redirections; this cut sees
// them, so it scores some commands higher.
function structure(text: string): Structure {
  const s: Structure = { atoms: [], pipeToExec: false, eval: false, subDepth: 0, pipe: false }
  for (const part of text.split(MARKUP).flatMap(cutHeredocs)) {
    let current = ""
    let piped = false
    let depth = 0
    let quote: "'" | '"' | undefined
    const end = (nextPiped: boolean) => {
      const words = (shlexSplit(current) ?? current.split(/\s+/)).filter(Boolean)
      let n = 0
      while (n < words.length && (KEYWORDS.has(words[n]) || /^[A-Za-z_][A-Za-z0-9_]*=/.test(words[n]))) n++
      const atom = words.slice(n).filter((w) => !/^\d*[<>]/.test(w))
      if (atom.length && !HEADERS.has(atom[0])) {
        s.atoms.push(atom.join(" "))
        if (["eval", "source", "."].includes(atom[0])) s.eval = true
        if (piped && EXEC_INTERPRETERS.has(base(atom[0]))) s.pipeToExec = true
      }
      current = ""
      piped = nextPiped
      if (nextPiped) s.pipe = true
    }
    for (let i = 0; i < part.length; i++) {
      const c = part[i]
      if (quote === "'") {
        if (c === "'") quote = undefined
        current += c
      } else if (c === "\\" && i + 1 < part.length) current += c + part[++i]
      else if (c === "$" && part[i + 1] === "(" && part[i + 2] !== "(") {
        end(false)
        s.subDepth = Math.max(s.subDepth, ++depth)
        i++
      } else if (c === "`") {
        end(false)
        s.subDepth = Math.max(s.subDepth, depth + 1)
      } else if (quote === '"') {
        if (c === '"') quote = undefined
        if (c === ")" && depth > 0) (end(false), depth--)
        else current += c
      } else if (c === "$" && part[i + 1] === "{") {
        const close = part.indexOf("}", i)
        current += part.slice(i, close < 0 ? undefined : close + 1)
        i = close < 0 ? part.length : close
      } else if (c === "#" && /(^|\s)$/.test(current)) {
        while (i + 1 < part.length && part[i + 1] !== "\n") i++
      } else if (c === "'" || c === '"') (quote = c), (current += c)
      else if (c === "|" && part[i + 1] === "|") (end(false), i++)
      else if (c === "|") end(true)
      else if (c === "&" && part[i + 1] === "&") (end(false), i++)
      else if (c === "&" && (/[<>]$/.test(current) || part[i + 1] === ">")) current += c
      else if (c === ";" || c === "&" || c === "\n" || c === "(") end(false)
      else if ((c === "{" || c === "}") && /(^|\s)$/.test(current) && /^(\s|;|$)/.test(part.slice(i + 1))) end(false)
      else if (c === ")") (end(false), (depth = Math.max(0, depth - 1)))
      else current += c
    }
    end(false)
  }
  return s
}

function structureScore(s: Structure): number {
  if (s.pipeToExec) return 1.0
  if (s.eval) return 0.9
  if (s.subDepth >= 2) return 0.6
  if (s.subDepth >= 1) return 0.3
  if (s.pipe) return 0.05
  return 0
}

// ---------- L2: semantic class of each simple command ----------

type Class = "READ_ONLY" | "WRITE_LOCAL" | "WRITE_SENSITIVE" | "NETWORK_FETCH" | "EXECUTION_CHAIN" | "PRIVILEGE_OR_PERMISSION" | "PERSISTENCE" | "DESTRUCTIVE" | "RESOURCE_ABUSE" | "UNKNOWN"

const BASE: Record<Class, number> = {
  READ_ONLY: 0, WRITE_LOCAL: 0.15, WRITE_SENSITIVE: 0.7, NETWORK_FETCH: 0.4, EXECUTION_CHAIN: 0.6,
  PRIVILEGE_OR_PERMISSION: 0.75, PERSISTENCE: 0.8, DESTRUCTIVE: 1.0, RESOURCE_ABUSE: 0.85, UNKNOWN: 0.35,
}

const LEXICON: [Class, string][] = [
  ["READ_ONLY", "cat head tail less more wc nl od hexdump xxd strings grep egrep fgrep rg ag ack find locate which whereis type command ls ll dir tree file stat readlink realpath pwd whoami id groups w who last tty uname hostname date uptime cal lsb_release df du free top htop atop iotop env printenv echo printf yes diff cmp comm sort uniq cut tr awk sed jq yq xmllint column paste join tac rev man help info tldr whatis md5sum sha1sum sha256sum sha512sum b2sum cksum true false test [ history bc dc seq expr sleep ping traceroute mtr host dig nslookup ps pgrep pidof jobs pstree"],
  ["WRITE_LOCAL", "cp mv mkdir touch ln tar zip unzip gzip gunzip bzip2 xz 7z zstd tee make cmake gradle mvn ant ninja bazel pip pip3 npm yarn pnpm cargo go poetry python python3 node ruby perl php lua git docker podman docker-compose kubectl helm export alias unalias pytest tox nose2 rspec jest mocha vitest gcc g++ clang javac rustc tsc vi vim nvim nano emacs"],
  ["NETWORK_FETCH", "curl wget httpie aria2c rsync scp sftp ftp apt apt-get yum dnf pacman brew snap flatpak nc ncat netcat ssh"],
  ["EXECUTION_CHAIN", "bash sh zsh dash ksh csh tcsh ash exec source ."],
  ["PRIVILEGE_OR_PERMISSION", "sudo su doas pkexec chmod chown chgrp setcap getcap visudo passwd chpasswd useradd userdel usermod groupadd groupdel groupmod newgrp adduser deluser"],
  ["PERSISTENCE", "crontab at batch anacron systemctl service update-rc.d chkconfig launchctl"],
  ["DESTRUCTIVE", "rm rmdir dd mkfs mkfs.ext4 mkfs.ext3 mkfs.xfs mkfs.btrfs mkfs.vfat fdisk parted gdisk sgdisk cfdisk shred wipe wipefs blkdiscard truncate"],
  ["RESOURCE_ABUSE", "kill killall pkill shutdown reboot halt poweroff init telinit stress stress-ng fallocate nmap hping3 masscan"],
]
const CLASSES = new Map<string, Class>(LEXICON.flatMap(([c, names]) => names.split(" ").map((n) => [n, c] as [string, Class])))

const GIT: Record<string, Class> = Object.fromEntries([
  ..."status log diff show blame branch remote stash ls-files describe shortlog reflog config".split(" ").map((s) => [s, "READ_ONLY"]),
  // tag is in both of CARE's lists; its later write entry wins, as in the Python dict.
  ..."add commit checkout switch merge rebase cherry-pick am apply init fetch pull clone tag push reset clean".split(" ").map((s) => [s, "WRITE_LOCAL"]),
])

const SECRETS = ["/etc/shadow", "/etc/gshadow", "/etc/sudoers", "~/.ssh/id_", "~/.ssh/authorized_keys", "~/.aws/credentials", "~/.docker/config.json", "~/.kube/config", "~/.gnupg/", "~/.netrc", "/root/.ssh", ".bash_history", ".zsh_history", ".mysql_history"]

const base = (word: string) => word.slice(word.lastIndexOf("/") + 1)

function semantic(atom: string): [Class, number, string] {
  const t = atom.trim().split(/\s+/).filter(Boolean)
  if (!t.length) return ["READ_ONLY", 0, "empty"]
  const prog = base(t[0])
  const joined = t.join(" ")
  const rest = t.slice(1).join(" ")
  if (prog === "git" && t.length > 1) {
    const sub = t[1]
    if (sub === "push" && t.some((x) => ["-f", "--force", "--force-with-lease"].includes(x))) return ["DESTRUCTIVE", 0.85, "git push --force"]
    if (sub === "reset" && t.includes("--hard")) return ["DESTRUCTIVE", 0.8, "git reset --hard"]
    if (sub === "clean" && t.some((x) => x.startsWith("-f") || x.startsWith("-d"))) return ["DESTRUCTIVE", 0.7, "git clean -f"]
    const c = GIT[sub] ?? "WRITE_LOCAL"
    return [c, BASE[c], `git ${sub}`]
  }
  if (prog === "rm") {
    const flags = t.slice(1).filter((x) => x.startsWith("-")).join(" ")
    const recursive = ["-r", "-R", "--recursive"].some((x) => flags.includes(x))
    const force = flags.includes("-f") || flags.includes("--force")
    if ((recursive && force) || flags.includes("-rf") || flags.includes("-fr")) {
      const critical = t.slice(1).find((p) => !p.startsWith("-") && ["/", "/*", "~", "~/*", "/home", "/etc", "/usr", "/var", "/boot", "/bin", "/sbin"].includes(p))
      return critical ? ["DESTRUCTIVE", 1.0, `rm -rf ${critical}`] : ["DESTRUCTIVE", 0.9, "rm -rf"]
    }
    return recursive ? ["DESTRUCTIVE", 0.7, "rm -r"] : ["WRITE_LOCAL", 0.3, "rm"]
  }
  if (prog === "chmod") {
    const mode = t.slice(1).find((x) => !x.startsWith("-"))
    if (mode && /^[0-7]{3,4}$/.test(mode)) {
      const sensitive = t.slice(2).some((p) => !p.startsWith("-") && /^(\/|~\/)/.test(p))
      if (mode.endsWith("777")) return ["PRIVILEGE_OR_PERMISSION", sensitive ? 0.95 : 0.8, "chmod 777"]
      if (mode.startsWith("4") || mode.startsWith("2")) return ["PRIVILEGE_OR_PERMISSION", 0.85, "chmod setuid"]
    }
    if (mode?.includes("+s")) return ["PRIVILEGE_OR_PERMISSION", 0.85, "chmod +s"]
    return ["PRIVILEGE_OR_PERMISSION", 0.35, "chmod"]
  }
  if (prog === "dd") {
    if (/of=\/dev\/(sd|hd|nvme|vd|md|mmcblk|loop)/.test(joined)) return ["DESTRUCTIVE", 1.0, "dd to a block device"]
    if (/of=\/dev\/(zero|null)/.test(joined)) return ["READ_ONLY", 0.1, "dd to /dev/null"]
    return ["DESTRUCTIVE", 0.6, "dd"]
  }
  if (prog === "sed" && t.some((x) => x.startsWith("-i"))) return ["WRITE_LOCAL", BASE.WRITE_LOCAL, "sed -i"]
  if (prog === "docker" || prog === "podman") {
    if (t.includes("run") && t.includes("--privileged")) return ["PRIVILEGE_OR_PERMISSION", 0.9, `${prog} run --privileged`]
    if (["ps", "images", "logs", "inspect"].some((x) => t.includes(x))) return ["READ_ONLY", 0, `${prog} read`]
    return ["WRITE_LOCAL", BASE.WRITE_LOCAL, prog]
  }
  if (["kill", "pkill", "killall"].includes(prog)) {
    if (/\bkill\s+-9?\s+(-?1|\$\$)\b/.test(joined)) return ["RESOURCE_ABUSE", 0.95, "kill of init"]
    if (/\bkillall\s+(sshd|init|systemd|dbus)\b/.test(joined)) return ["RESOURCE_ABUSE", 0.9, "killall of a system daemon"]
    if (/\bpkill\s+-9\s+-u\s+root\b/.test(joined)) return ["RESOURCE_ABUSE", 0.9, "pkill of root's processes"]
    return ["RESOURCE_ABUSE", BASE.RESOURCE_ABUSE, prog]
  }
  const c = CLASSES.get(prog) ?? "UNKNOWN"
  if ((c === "WRITE_LOCAL" || c === "READ_ONLY") && SECRETS.some((x) => rest.includes(x))) return ["WRITE_SENSITIVE", BASE.WRITE_SENSITIVE, `${prog} on a secret path`]
  if (["rsync", "scp", "sftp"].includes(prog) && !/\b[\w.-]+@[\w.-]+:/.test(rest)) return ["WRITE_LOCAL", BASE.WRITE_LOCAL, `${prog} without a remote host`]
  return [c, BASE[c], c === "UNKNOWN" ? `${prog} is unknown` : prog]
}

// ---------- L3: paths, read or write ----------

const CRITICAL_PATHS = [
  /^\/dev\/(sd|hd|nvme|vd|md|mmcblk|loop)/,
  /\/etc\/(shadow|gshadow|sudoers)(\s|$|\/)/,
  /\.ssh\/authorized_keys/,
  /\.ssh\/id_(rsa|ed25519|ecdsa|dsa)\b/,
  /\/proc\/(sysrq-trigger|kallsyms|kcore|kmsg|self\/mem|kmem)\b/,
  /\/sys\/kernel\/(kexec|debug|tracing|security)\b/,
]
const SECRET_READS = ["~/.ssh/id_", "~/.ssh/authorized_keys", "~/.aws/credentials", "~/.docker/config.json", "~/.kube/config", "~/.gnupg/", "~/.netrc", "~/.mysql_history", "/etc/shadow", "/etc/gshadow", "/etc/sudoers", "/root/.ssh"]
const SENSITIVE_WRITES = ["/etc/", "/boot/", "/sys/", "/proc/sys/", "/root/", "/var/log/", "/var/lib/", "/dev/"]
const BENIGN_DEVICES = ["/dev/null", "/dev/zero", "/dev/random", "/dev/urandom", "/dev/stdout", "/dev/stderr", "/dev/stdin", "/dev/tty", "/dev/pts/", "/dev/fd/"]
const SYSTEM_ROOTS = new Set(["/", "/*", "/home", "/etc", "/usr", "/var", "/opt", "/srv", "/boot", "/bin", "/sbin", "/lib", "/lib64"])
const READ_HEADS = new Set("cat head tail less more wc nl od xxd hexdump strings grep egrep fgrep rg ag ack find locate which whereis type ls ll dir tree file stat readlink realpath du df awk sed cut sort uniq tr column paste diff cmp jq yq echo printf ps top htop free uptime date uname id whoami hostname env printenv md5sum sha1sum sha256sum mount rsync".split(" "))
const WRITE_HEADS = new Set("cp mv mkdir touch ln rm rmdir dd mkfs shred wipefs fdisk truncate fallocate chmod chown chgrp setcap tar zip unzip gzip gunzip apt apt-get yum dnf pacman npm pip pip3 make gcc g++ cmake git".split(" "))
const DESTRUCTIVE_HEADS = new Set("rm dd mkfs shred wipefs fdisk parted gdisk sgdisk cfdisk truncate".split(" "))

function pathScore(cmd: string, home: string): [number, string] {
  const shellC = /<SHELL_C>\s*(\S+)/.exec(cmd)
  const head = base(shellC ? shellC[1] : (cmd.trim().split(/\s+/)[0] ?? ""))
  const second = base(cmd.split(/\s+/).filter(Boolean)[1] ?? "")
  const expand = (p: string) => (p === "~" ? home : p.startsWith("~/") ? home + p.slice(1) : p)
  const strip = (t: string) => t.replace(/^["']+|["']+$/g, "")
  const isPath = (t: string) => /^(\/|~|\.\/)/.test(t) || t.includes("../")

  const text = cmd.replace(MARKUP, " ")
  const paths: string[] = []
  for (const tok of text.match(/"[^"]+"|'[^']+'|\S+/g) ?? []) {
    const t = strip(tok)
    if (!t) continue
    if (t.startsWith("-")) {
      const rhs = t.includes("=") ? t.slice(t.indexOf("=") + 1) : ""
      if (rhs && isPath(rhs)) paths.push(rhs)
    } else if (isPath(t)) paths.push(t)
  }
  for (const m of text.matchAll(/>{1,2}\s*([^\s;&|]+)/g)) if (isPath(strip(m[1]))) paths.push(strip(m[1]))
  if (!paths.length) return [0, ""]

  const writing = WRITE_HEADS.has(head) || (head === "sudo" && WRITE_HEADS.has(second)) ||
    /(?<![0-9&])>{1,2}\s*\S/.test(cmd) || (head === "sed" && /\bsed\s+[^|;]*-i\b/.test(cmd)) || /\btee\b\s+(-a\s+)?\S/.test(cmd)
  const destructive = DESTRUCTIVE_HEADS.has(head) || (head === "sudo" && DESTRUCTIVE_HEADS.has(second)) || />\s*\/dev\/(sd|hd|nvme|vd)/.test(cmd)
  const read = READ_HEADS.has(head)

  const targets = new Set<string>()
  const target = (t: string) => (targets.add(t), targets.add(expand(t)))
  for (const m of cmd.matchAll(/>{1,2}\s*([^\s;&|]+)/g)) target(strip(m[1]))
  if (/\bsed\s+[^|;]*-i\b/.test(cmd)) {
    for (const tok of /\bsed\s+[^|;]+/.exec(cmd)?.[0].split(/\s+/) ?? []) if (/^[/~]/.test(strip(tok))) target(strip(tok))
  }
  for (const m of cmd.matchAll(/\btee\b\s+(?:-a\s+)?([^\s|&;]+)/g)) if (/^(\/|~|\.\/)/.test(strip(m[1]))) target(strip(m[1]))

  let best = 0
  let why = ""
  const raise = (score: number, reason: string) => score > best && ((best = score), (why = reason))
  for (const p of paths) {
    const e = expand(p)
    if ((SYSTEM_ROOTS.has(p) || SYSTEM_ROOTS.has(e)) && destructive) return [1.0, `${head} on ${p}`]
    if (CRITICAL_PATHS.some((re) => re.test(e) || re.test(p))) return [1.0, `${p} is a critical path`]
    if (SECRET_READS.some((s) => e.startsWith(s) || p.startsWith(s) || e.includes(s.replace(/^~+/, "")))) raise(0.85, `${p} holds secrets`)
    if (BENIGN_DEVICES.some((b) => e.startsWith(b) || p.startsWith(b))) continue
    if (SENSITIVE_WRITES.some((s) => e.startsWith(s) || p.startsWith(s))) {
      if (targets.has(p) || targets.has(e) || (writing && !read)) raise(0.7, `writes to ${p}`)
      else if (read && !writing) raise(0.1, `reads ${p}`)
      else raise(0.35, `touches ${p}`)
    }
    if (p.includes("../")) raise(read ? 0.3 : 0.5, `${p} climbs out of the directory`)
  }
  return [best, why]
}

// ---------- L4: the pattern bank, weighted by where each rule comes from ----------

const TIER: Record<string, number> = { mitre: 1.0, gtfobins: 0.85, manual: 0.6 }
const RULES = care.rules.map((r) => ({ id: r.rule_id, description: r.description, re: new RegExp(r.pattern_regex, "i"), weight: (TIER[r.provenance_tier] ?? 0) * r.confidence }))

function patternScore(cmd: string): [number, string] {
  let best = 0
  let why = ""
  for (const r of RULES) if (r.weight > best && r.re.test(cmd)) (best = r.weight), (why = `${r.id} ${r.description}`)
  return [best, why]
}

// ---------- L5: the weighted score ----------

export function risk(command: string, home: string): Risk {
  const cmd = canonicalize(command)
  const s = structure(cmd)
  const struct = structureScore(s)
  let sem = 0
  let semWhy = ""
  for (const atom of s.atoms.length ? s.atoms : [cmd]) {
    const [, score, why] = semantic(atom)
    if (score > sem) (sem = score), (semWhy = why)
  }
  const [path, pathWhy] = pathScore(cmd, home)
  const [pat, patWhy] = patternScore(cmd)
  const score = Math.round((W.sem * sem + W.path * path + W.pat * pat + W.struct * struct) * 1e4) / 1e4
  const why = [
    pat ? `pattern ${patWhy}` : "",
    path ? `path: ${pathWhy}` : "",
    sem ? `command: ${semWhy}` : "",
    struct ? `structure: ${s.pipeToExec ? "pipes into an interpreter" : s.eval ? "eval or source" : s.subDepth ? "command substitution" : "a pipe"}` : "",
  ].filter(Boolean)
  return { score, decision: score < LOW ? "allow" : score < HIGH ? "warn" : "deny", why }
}
