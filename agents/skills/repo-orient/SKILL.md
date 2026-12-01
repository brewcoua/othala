---
name: repo-orient
description: "Orient in an unfamiliar repo: languages and size, layout, entry points, where symbols are defined. tokei, tree, ctags, rg --files."
license: MIT
---

# repo-orient

The first few minutes in a repository you do not know. Each command prints a bounded
summary; read those before opening files.

```sh
tokei -C .                                   # languages, files, lines of code
tree -L 2 -d --gitignore . | head -60        # directory layout, ignored dirs left out
rg --files | head -100                       # tracked-looking files (respects .gitignore)
rg --files | rg -i test | head -20            # where tests live
git log --oneline -15                        # what is moving
```

Then read, in this order: `README`, `AGENTS.md`, the manifest (`package.json`,
`pyproject.toml`, `Cargo.toml`, `go.mod`), CI config (`.github/workflows/`), and the entry
point the manifest names.

## Symbols in a file or directory

```sh
ctags --output-format=json --fields=+n -f - src/server.ts \
  | jq -r '"\(.line) \(.kind) \(.name)"' | head -60
ctags --output-format=json --fields=+n -R -f - src/ | jq -r 'select(.name=="handleRequest") | "\(.path):\(.line)"'
```

`--fields=+n` adds line numbers. For callers and references, use `rg` or the
`structural-search` skill; for a broad question about the codebase, an `explore` subagent.
