---
name: diagnostics
description: "After editing code: type-check and lint only the changed files, per language (ruff, ty, pyright, tsc, biome, shellcheck, cargo, go vet), as compact JSON. Never auto-fixes."
license: MIT
---

# diagnostics

Run after an edit, before reporting the change. Check only the files you changed, read
the output in a compact form, and fix what your change caused.

Never run a fixer (`ruff check --fix`, `biome check --write`, `shfmt -w`, `cargo fix`,
`gofmt -w`) unless the user asks: it rewrites lines the change did not touch.
Prefer the project's own commands when it has them (`package.json` scripts, `Makefile`,
`justfile`, CI config): they carry the project's config and versions.

## Changed files

```sh
{ git diff --name-only --diff-filter=d HEAD; git ls-files --others --exclude-standard; } | sort -u
```

Filter by extension, for example `| rg '\.py$'`, and pass the list to the tools below with
`xargs`. If nothing changed in a language, skip it.

## Per language

Each command prints one line per diagnostic: file, line, code, message. Cap at 40 lines.

| Language | Command |
|---|---|
| Python, lint | `ruff check --output-format json FILES \| jq -c '.[] \| {f:.filename, l:.location.row, c:.code, m:.message}' \| head -40` |
| Python, types | `ty check --output-format concise FILES \| head -40` (no JSON format) |
| Python, types, when the project uses pyright | `pyright --outputjson FILES \| jq -c '.generalDiagnostics[] \| {f:.file, l:.range.start.line, s:.severity, m:.message}' \| head -40` (lines are 0-based) |
| TypeScript, types | `tsc --noEmit --pretty false -p . \| head -40` (whole project; tsc has no JSON output) |
| JS/TS, lint | `biome lint --reporter=json FILES 2>/dev/null \| jq -c '.diagnostics[] \| {f:.location.path, l:.location.start.line, c:.category, m:.message}' \| head -40` |
| Shell | `shellcheck -f json1 FILES \| jq -c '.comments[] \| {f:.file, l:.line, c:.code, m:.message}' \| head -40` |
| Shell, format | `shfmt -d FILES \| head -40` (prints a diff; exit 1 when one is needed) |
| Rust | `cargo check --message-format short 2>&1 \| head -40`, then `cargo clippy --message-format short 2>&1 \| head -40` |
| Go | `go vet ./... 2>&1 \| head -40` and `gofmt -l FILES` |
| C/C++ | `clang-tidy --quiet FILES -- 2>&1 \| head -40`; without a `.clang-tidy` file add `-checks='-*,clang-analyzer-*,bugprone-*'`; with a `compile_commands.json`, drop the `--` |

`tsc`, `cargo` and `go vet` check the whole package, not single files. Keep the files you
changed in view when reading their output, and filter with `rg` on the path if it is long.

## Reading the result

- A diagnostic on a line your change touched: fix it.
- One that was there before your change: leave it, and mention it once if it matters.
- A tool that is not installed or not configured for the project: say so; do not install it.
- More than 40 lines: fix the first ones and rerun; later diagnostics often follow from them.
