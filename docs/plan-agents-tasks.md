# Tasks: the agents repository and provider profiles

The work of [plan-agents.md](plan-agents.md), cut into tasks, in the form of
[plan-modules-tasks.md](plan-modules-tasks.md). Phase 1 is cut in full; later phases are cut when
the phase before them lands.

The CLI gate: `cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test
--locked`. The config gate: `.ci/check.sh` with `OTHALA_BIN` built from the CLI at the same step.
The agents gate: the `lint`, `test` and `load` jobs of the agents repository's `.github/workflows/ci.yml`, run
locally with the same commands.

## Phase 1: the agents repository

No change in behaviour: Pi loads the same extensions, rules and skills, from the clone.

### Wave 1a (parallel)

**1.1 Recipe clones count as checkouts** (cli)
- Files: `src/link/`, `src/doctor/checks.rs`, `docs/cli.md`.
- D1, option A. The `dest` of every `git` recipe of an enabled module counts as a checkout for the
  linker: a module's `home/` may hold a link that resolves into it, `unlink` removes such a link,
  and `doctor` reports one that does not resolve.
- Verify: `cargo test link`.
- Accept: a module whose `home/` links into a `git` recipe's `dest` is linked and unlinked like any
  other; with the clone missing, `link` reports it and changes nothing.

**1.2 The repository, with history** (agents)
- The repository exists: `github.com/brewcoua/agents`, sha1, empty, at `../agents`.
- In a scratch clone of config, with `git filter-branch --index-filter`, keep `modules/tools/pi/home/.pi/agent/extensions/`, `modules/tools/pi/test/`,
  `modules/tools/agents-common/home/.config/agents/AGENTS.md` and
  `modules/tools/agents-common/home/.claude/skills/`, and move them to `extensions/`, `test/`,
  `AGENTS.md` and `skills/`. `docs/24-agents.md` and `docs/25-pi.md` go to `docs/`, kept to what
  the repository holds. Then `git fast-export --all | git fast-import` into `../agents`.
- Verify: `node --test test/` passes with the moved files; `git log --follow` on a moved file
  reaches its first config commit.
- Accept: every moved file has its history; nothing else from config is in the repository.

### Wave 1b, after 1.2

**1.3 Package and CI** (agents)
- Files: `package.json`, `package-lock.json`, `tsconfig.json`, `.github/workflows/ci.yml`,
  `test/fake-pi.ts`, `test/load.test.ts`, `README.md`.
- `package.json`: `"pi": {"extensions": [...], "skills": ["./skills"]}`; devDependencies
  `@earendil-works/pi-coding-agent` pinned to the installed version (1.5.2 on 2026-11-13) and
  `typebox`. The three jobs of plan-agents.md section 1.
- Verify: the agents gate, locally and in a GitHub Actions run.
- Accept: the pipeline is green; breaking an extension's import fails `lint`, and an extension that
  throws on load fails `load`.

### Wave 1c, after 1.1 and 1.3

**1.4 Config loads the clone** (config)
- Files: `modules/tools/pi/`, `modules/tools/agents-common/`, `modules/tools/claude/`,
  `.ci/check-pi.sh` (removed), `.ci/check.sh`, `docs/24-agents.md`, `docs/25-pi.md`, SPECS.md,
  README, `othala.toml` (`cli` requirement).
- `pi`: a `git` recipe to `~/.local/share/othala/agents`; the merge's `packages` names the clone and
  the bridge; `extensions/` and `test/` leave the module; `AGENTS.md` and the `~/.agents/skills`
  link point into the clone, unless the package's `skills` field makes the second unnecessary.
  `agents-common`'s `AGENTS.md` and skills become links into the clone; the module goes in phase 2,
  with `RENAMED`, which names it. `tasks.json` stays until phase 3.
- Verify: the config gate; on this machine `othala sync pkg pi && othala link`, then `pi` starts
  and `/budget`, `/tasks`, `/memory`, `/guardrails` and `/btw` respond.
- Accept: the same extensions, rules and skills load as before; `git status` is clean in config
  after a `/model`.

### Wave 1d

**1.5 Release.** CLI release with 1.1; config's `cli` requirement raised to it.
