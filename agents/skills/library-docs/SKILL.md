---
name: library-docs
description: "Current docs for a library, framework or SDK: API usage, version differences, upgrade guides. Uses Context7 (npx ctx7), falls back to webfetch."
license: MIT
---

# library-docs

Use this before writing code against a library API you are unsure of, or one that changed
across versions. Training data lags; the docs for the version the project uses do not.

## Privacy

Queries go to Context7's servers. Send only the public library name and a generic question
("useEffect cleanup"). Never send project names, file paths, code from the project, or
anything identifying the user. Always set `CTX7_TELEMETRY_DISABLED=1`.

## Steps

1. Find the version the project uses: the lockfile or manifest (`package.json`,
   `pyproject.toml`, `Cargo.toml`, `go.mod`).
2. Resolve the library ID:
   ```sh
   CTX7_TELEMETRY_DISABLED=1 npx --yes ctx7 library react "useEffect cleanup"
   ```
   Pick the entry whose title and description match, preferring high source reputation and
   the versions you need. `--json` gives machine-readable output.
3. Query the docs, one concept per query:
   ```sh
   CTX7_TELEMETRY_DISABLED=1 npx --yes ctx7 docs /reactjs/react.dev "useEffect cleanup" --tag 18
   ```
   `--tag <version>` serves that version or the closest one; `--language <name>` ranks code
   examples in that language first.
4. Other commands, same rules: `ctx7 get-upgrade-guide <id> <from> [to]` for breaking changes
   between versions, `ctx7 code <id> [pattern]` to search the library's source.
5. When Context7 has no match, or the answer looks wrong for the version: webfetch the
   official docs or changelog for that version, then the package registry page.

State in your answer which source and version the information came from.
