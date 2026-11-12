---
name: docs-lookup
description: Read current, version-accurate library and framework documentation from Context7 over curl, before answering any question about an API, a function signature, a configuration key, or a framework convention. Use whenever the answer depends on how a third-party library actually behaves today, and always before falling back to a general web search.
license: MIT
---

# docs-lookup

Your training data is stale. A signature you remember may have changed, and a
confident wrong answer about an API costs more than the lookup. Check first.

Two unauthenticated endpoints. No MCP server, no API key.

## 1. Resolve the library to an ID

```bash
curl -s "https://context7.com/api/v1/search?query=LIBRARY" \
  | jq -r '.results[] | "\(.id)\t\(.trustScore)\t\(.title)"' | head -5
```

Pick by name match first, `trustScore` second. IDs look like `/reactjs/react.dev`
or `/vercel/next.js`. An empty `results` array means Context7 has no entry — say so
and fall back.

## 2. Fetch the documentation

```bash
curl -s "https://context7.com/api/v1LIBRARY_ID?type=txt&topic=TOPIC&tokens=2000"
```

The `LIBRARY_ID` already starts with `/`, so the path reads
`.../api/v1/reactjs/react.dev`.

- `topic` narrows to a section. ALWAYS pass it. Without it you get the whole library.
- `tokens` caps the response. Start at `2000`. Raise to `5000` only when the first
  response was genuinely too narrow to answer the question.

Worked example:

```bash
curl -s "https://context7.com/api/v1/reactjs/react.dev?type=txt&topic=useEffect%20cleanup&tokens=2000"
```

## Rules

ALWAYS run this before answering a version-specific question about a third-party
library, and before writing code that calls one you have not already read in this
session.
ALWAYS pass `topic` and `tokens`. An uncapped fetch can return hundreds of
thousands of tokens.
ALWAYS name your source in the answer: "per Context7 `/vercel/next.js`" or "not in
Context7, from `nextjs.org` via web search".
ALWAYS say so when the documentation contradicts what you expected. That is the
whole point of checking.
NEVER fall back to `websearch` without trying step 1 first.
NEVER quote a signature from memory when Context7 has the library.

`jq` is optional — drop the pipe and read the raw JSON if it is not installed.
