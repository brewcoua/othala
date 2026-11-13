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

**1.1 Links into a recipe's clone** (cli)
- Files: `src/module.rs`, `src/recipe.rs`, `src/link/`, `docs/cli.md`.
- D1: `links` on the `git` recipe, placed by the linker, the clone counted as a checkout.
- Verify: the CLI gate.
- Accept: a module's clone links are created, relinked from elsewhere in the clone, left alone on
  a second `link`, and removed by `unlink`; a clone file not there yet is skipped; a path also in
  a `home/` is refused; a link outside `~/` or a file outside the clone fails the manifest.
- Status: done.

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
- Status: done. The docs became `docs/extensions.md` and `docs/skills.md`; the test of the shipped
  `tasks.json` stays out until phase 3, since the file stays in config.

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
- Status: done; the first GitHub Actions run passed on `78a5178`. The load test is
  `test/load.ts`, outside the unit glob. `test/fake-pi.ts` comes with the first test that needs it.
  Pi's host packages are `peerDependencies` (`"*"`), pinned only in `devDependencies`. tsc uses
  `module: preserve`, as Pi's jiti loads JSON imports without an attribute.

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
- Status: done in config `12d3a8b`, not pushed. Checked in a throwaway HOME: the clone, its links,
  and Pi loading every extension command and the six skills from the package. Two CLI changes came
  with it: modules sharing a clone clone and pull it once (`agents-common` and `pi` both name it),
  and `link` sweeps subtrees that left a package and replaces a directory of stale links (the old
  `~/.pi/agent/extensions/`, `~/.agents/skills` and `~/.claude/skills/<name>/`). The pre-push
  test hook for the extensions left config with `.ci/check-pi.sh`.

### Wave 1d

**1.5 Release.** CLI release with 1.1; config's `cli` requirement raised to it.
- Status: 0.17.0 tagged, not pushed; config requires `>=0.17.0`.
