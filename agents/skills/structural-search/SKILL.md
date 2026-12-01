---
name: structural-search
description: "Find or rewrite code by syntax, not text: every call of a function, a pattern across files, a codemod. Uses ast-grep; rewrites only after a dry run."
license: MIT
---

# structural-search

`ast-grep` matches the syntax tree, so whitespace, line breaks and comments do not break a
match, and strings or comments do not give false ones. Use `rg` for plain text and names;
use this for code shapes.

## Search

```sh
ast-grep run -p 'console.log($A)' -l ts --json=compact src/ \
  | jq -c '.[] | {f:.file, l:(.range.start.line+1), t:.text}' | head -40
```

- `$A` matches one node, `$$$ARGS` any number (`foo($$$ARGS)` matches every call of `foo`).
  Reusing a name (`$A == $A`) requires both to be the same code.
- `-l` sets the language (`ts`, `tsx`, `js`, `py`, `rs`, `go`, `c`, `cpp`, `java`, ...);
  without it, ast-grep goes by file extension.
- `--json=compact` needs the `=`. Line numbers in the JSON are 0-based.
- `--files-with-matches` lists files only; `--globs '!**/vendor/**'` excludes paths; `-C 2` adds
  context to the plain output.
- A pattern must parse as code on its own. For a fragment, such as a method inside a class,
  write the surrounding code and pick the node with `--selector <kind>`.

Conditions a pattern cannot express (inside, not inside, has) go in an inline rule:

```sh
ast-grep scan --inline-rules '{id: un-awaited, language: TypeScript,
  rule: {pattern: "fetchUser($$$)", not: {inside: {kind: await_expression}}}}' --json=compact src/
```

## Rewrite

1. Dry run: `-r` without `-U` prints a diff and changes nothing.
   ```sh
   ast-grep run -p 'console.log($$$ARGS)' -r 'logger.info($$$ARGS)' -l ts src/
   ```
2. Read the whole diff. Check the match count against a search, and look for matches you did
   not intend.
3. Apply only then, with the same command plus `-U` (`--update-all`).
4. Run the `diagnostics` skill on the changed files.
