# Rules and skills

`AGENTS.md` is the working rules file. `skills/` holds the skills; each exists once, here, and is
linked into every harness's skill directory. Every directory in `skills/` is linked, so adding a
skill takes no other change.

## Rules

The rules carry the commit rule: no `Co-Authored-By`, no "Generated with", no mention of Claude, Pi
or AI in a commit message. Section 10 names the delegation paths: Paseo profiles, the harness's own
subagents, and the `dispatch`, `research` and `paseo-*` skills. What differs between harnesses
(their subagents, sandbox, compaction, wording for their models) is in each one's harness notes;
[`harnesses.md`](harnesses.md) lists them.

## How the harnesses read a skill

Every harness reads the same `skills/<id>/SKILL.md` in the Agent Skills format: Codex, Pi and Vibe
from `~/.agents/skills`, Claude Code from `~/.claude/skills`, Antigravity from
`~/.gemini/config/skills`.

- The skill ID is the directory name; `name` must equal it (lowercase, digits, hyphens).
- `name`, `description`, `license`, `metadata` and `allowed-tools` are the portable keys.
- A user-invoked skill stays out of the prompt; only the user starts it by name. It says so twice,
  once per form the harnesses read:

  | Harness | Reads |
  |---|---|
  | Claude Code, Pi, Vibe, Antigravity | `disable-model-invocation: true` in `SKILL.md` |
  | Codex (and Vibe) | `agents/openai.yaml`: `policy:` / `allow_implicit_invocation: false` |

  The othala checkout's `skill-invocation` pre-commit hook fails when a skill has one without the
  other. `paseo-plugin` and `writing-skills` are user-invoked.
- Every other skill's description is in every prompt, so each stays under 200 characters with its
  trigger words first. `writing-skills` holds the full authoring rules.

## Skills

| Skill | Source | Why |
|---|---|---|
| `grill` | local; glossary and ADR formats from mattpocock domain-modeling | Settle a plan round by round before costly work, checking terms and claims against `GLOSSARY.md`, ADRs and the code |
| `handoff` | local | Let a fresh session continue the work |
| `docs-writing` | local | One standard for prose docs |
| `terse-output` | local | Long form of AGENTS.md section 7 |
| `simplify` | local | Review a diff against AGENTS.md sections 3 and 4 |
| `documents` | local | Tools for PDF, Office and OpenDocument files, and `rga` to search them; see below |
| `zotero-cli` | local, moved from `~/.claude/skills` | The user's Zotero library from the shell |
| `research` | local, formerly the research agent | A broad question split into independent perspectives |
| `dispatch` | obra/superpowers dispatching-parallel-agents, rewritten | When and how to delegate, to which provider, and what to do when one runs out |
| `verify` | obra/superpowers verification-before-completion | Evidence before any claim of done; AGENTS.md section 6 with a claim/proof table |
| `debug` | mattpocock diagnosing-bugs | Feedback loop first, then the root cause; starts as INVESTIGATE and stops at the proposed fix |
| `tdd` | mattpocock tdd | Red-green at agreed seams; a bug fix starts with a failing test |
| `review-feedback` | obra/superpowers receiving-code-review | Check review feedback against the code before acting on it |
| `writing-skills` | mattpocock writing-for-agents and anthropics skill-creator (authoring parts) | Writing a skill for every harness; user-invoked |
| `gh-fix-ci` | openai/skills gh-fix-ci | Failing GitHub Actions checks: logs, fix plan, approval |
| `improve` | shadcn/improve | Read-only audit that writes self-contained plans for another agent |
| `forge` | local | `gh` with `--json`/`--jq`, read-only unless asked |
| `diagnostics` | local | Lint and type-check the changed files after an edit, in compact output |
| `structural-search` | local | `ast-grep` search and dry-run rewrites |
| `library-docs` | local | Current library docs through Context7, without project details |
| `review-diff` | local | `difftastic` for reading a diff without formatting noise |
| `repo-orient` | local | First look at an unfamiliar repo: `tokei`, `tree`, `ctags`, `rg --files` |
| `run-tests` | local | Quiet runner flags; long suites in the background |
| `structured-data` | local | `jq`, and kislyuk `yq`, `tomlq`, `xq`, which take jq syntax |
| `browser-check` | local | Paseo's browser tools, headless Playwright otherwise |
| `paseo-plugin` | getpaseo/paseo | Writing Paseo plugins; user-invoked |

The Paseo daemon installs `paseo`, `paseo-advisor`, `paseo-committee`, `paseo-handoff` and
`paseo-help` into every harness's skill directory, at its version; they are not kept here.
`paseo-plugin` is kept here, user-invoked, and the daemon is told to skip it.

A vendored skill keeps the upstream license file and a `VENDOR` file with the URL, the commit and
the local edits. The pinned commits:

| Upstream | Commit | License |
|---|---|---|
| https://github.com/obra/superpowers | `22f0b463e7a5e579904dd6211a520321035526f7` | MIT |
| https://github.com/mattpocock/skills | `255351f0a1d3a3a1b6fcf87200c1110f5e8c5777` | MIT |
| https://github.com/anthropics/skills | `e4bb5d960d87126ff3b3a8af1a104b7db67560ba` | Apache-2.0 |
| https://github.com/openai/skills | `49f948faa9258a0c61caceaf225e179651397431` | Apache-2.0 |
| https://github.com/shadcn/improve | `cac56e1ebd3c279aa9153616cfeac7b174ab90f9` | MIT |
| https://github.com/getpaseo/paseo | `5adfd4961c6049c0a4107f38d9e62ff3e4d8b059` | Apache-2.0 |

`forge` is written here rather than vendored from trailofbits' gh-cli skill, which is CC-BY-SA and
would bind its edits to share-alike.

## Documents

The `documents` skill tells an agent which tool to use for a file that is not text. The tools are
large, LibreOffice above all, so they come with othala config's opt-in `documents` module, which
installs packages and links nothing; without it the skill says which module is missing.

| Format | Tools |
|---|---|
| PDF | `pdftotext`, `pdftoppm`, `pdfinfo` (poppler), `qpdf`, pypdf, `tesseract` for scans |
| Word | `pandoc`, python-docx |
| Spreadsheets | openpyxl |
| Slides | `pandoc` to write them, the raw XML to edit them |
| All | LibreOffice (`soffice --headless`) to convert, and to render a file to check how it looks |

`SKILL.md` is a short router; the commands for each format sit in `references/<format>.md`, which
an agent reads only for the format at hand. python-pptx and pdfplumber are not in Arch's official
repositories, and Fedora does not package python-docx either, so the skill does without them and
falls back to the raw XML.
