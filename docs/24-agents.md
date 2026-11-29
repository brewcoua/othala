# Claude Code

The `claude` module installs Claude Code and links its rules, skills and subagents from the
[agents repository](https://github.com/brewcoua/agents); Pi ([`25-pi.md`](25-pi.md)) loads the
same repository. Its `settings.json` stays in this repository.

```
modules/tools/claude/module.json   # the release recipe, and a git recipe: the clone and its links
  ~/.claude/CLAUDE.md            -> AGENTS.md, the working rules
  ~/.claude/skills/<name>        -> skills/<name>: grill, handoff, docs-writing, terse-output, simplify, documents
  ~/.claude/agents/<name>.md     -> claude/agents/<name>.md: locate, scout, review, research, implement, refactor

modules/tools/claude/home/.claude/
└── settings.json
```

Claude Code is not a package. The `claude` module's `release` recipe downloads Anthropic's own
build, on Arch and Fedora alike, and checks its sha256 against a manifest that Anthropic signs; the
module pins the signing key's fingerprint, and gpg verifies in a temporary keyring, so yours is
never touched. The binary lands in `~/.local/share/claude/versions/<version>` and `~/.local/bin/claude`
points at it. Nothing is pinned to a version: `othala update` installs the latest and removes the
previous one. `othala module show claude` prints the method and the fingerprint.

## Rules, skills and subagents

The links point into the clone at `~/.local/share/othala/agents`, which `othala update`
fast-forwards. To add a skill or a subagent, add it to the agents repository and its link to the
`claude` module's `module.json`.

**Rules.** `AGENTS.md` carries the commit rule: no `Co-Authored-By`, no "Generated with", no
mention of Claude, Pi or AI in a commit message.

**Documents.** The `documents` skill tells an agent which tool to use for a file that is not text
([`skills.md`](https://github.com/brewcoua/agents/blob/master/docs/skills.md#documents)). The tools are large, LibreOffice above all, so they come with
the opt-in `documents` module, which installs packages and links nothing; without it the skill says
which module is missing.

**Through Pi.** Pi's Claude bridge runs a Claude Code child that loads no `CLAUDE.md`, skills or
subagents, and Pi runs the tools. These links serve Claude Code run on its own.

## OpenCode and OpenChamber

The `agents` module installs OpenCode, the OpenChamber web UI on top of it, the command-line
tools agents call, and the agents repository's configuration for OpenCode. It runs on Arch only,
and requires `claude`, whose binary OpenCode's Claude bridge runs, and `zsh`, whose packages
include `fd` and `ripgrep`.

```
modules/tools/agents/module.json   # packages, a pnpm recipe, and a git recipe: the clone and its links
  ~/.config/opencode/AGENTS.md   -> AGENTS.md, the working rules
  ~/.config/opencode/agents      -> agents/, the subagents
  ~/.config/opencode/commands    -> commands/
  ~/.config/opencode/plugins     -> plugins/
  ~/.agents/skills/<name>        -> skills/<name>, one link per skill

modules/tools/agents/home/.config/systemd/user/
└── openchamber.service
```

OpenCode is the `opencode` package. OpenChamber is not packaged: an `npm` recipe with
`"manager": "pnpm"` installs `@openchamber/web` into `~/.local/share/openchamber/node_modules`, and
`othala update` updates it with `pnpm update --latest`. pnpm does not run the build scripts of
`node-pty` and `@parcel/watcher`, and neither needs them on Linux: both ship prebuilt binaries.

The directories are linked whole, so a subagent, command or plugin added to the agents repository
appears after the next `othala update`. Skills are linked one at a time: to add one, add it to the
agents repository and its link to the module's `module.json`. A link whose skill the clone does not
have yet is skipped, with a warning from `othala link`.

`openchamber.service` runs `openchamber serve --foreground --port 3000 --host 127.0.0.1`, the same
command `openchamber startup enable` writes into its own unit, and `module add agents` enables and
starts it. Open `http://127.0.0.1:3000`. OpenChamber starts and stops its own OpenCode server, as a
child in the unit. That server is separate from the one the `opencode` command starts, which is
`opencode serve --service`, launched in the background the first time `opencode` runs and shared by
every later `opencode`. To use one server for both, turn on **Use shared OpenCode service** in
OpenChamber's settings, under General, OpenCode Server. If no `opencode` has started that service
yet, OpenChamber starts it as a child in the unit, and stopping the unit stops it.

```sh
othala module status agents          # systemctl --user status openchamber.service
journalctl --user -u openchamber     # its log
```

## Claude Code settings

`settings.json` (in the `claude` module) holds the model, `env` and `permissions`. `env`
sets `DISABLE_AUTOUPDATER` to `1`: `othala update` is what updates Claude Code, through the same
signed-release recipe, and Claude Code's own updater would replace the binary without that check. In the permissions,
read-only commands and git queries are allowed, history rewrites and pushes ask, and `rm -rf`,
`sudo`, `git reset --hard` and the like are denied. Secrets (`.env`, keys, certificates, SSH
identities) are denied to `Read`. Two of the rules of Pi's guardrails extension have no equivalent:

- Piping into an interpreter (`curl … | sh`). Claude Code permission rules match command
  prefixes, so nothing here catches a pipe in the middle of a command.
- The `Read` deny does not stop `cat .env` through `Bash`. That needs a hook.

Claude Code installs no plugin or marketplace, and `attribution` is empty for commits and pull
requests. It writes `settings.json` itself, for example from `/config`. Those writes go through the link into the repository and show up in `git diff`.
Commit them or revert them.

## Removed modules

`agents-common` became part of `claude`, and `opencode` was removed. `othala update` rewrites a
`local.toml` that names them. The opencode package stays installed, since `othala sync` never
removes anything; `pacman -Rs opencode` removes it on Arch. Claude Code is the `claude` module's
`release` recipe, not the AUR's `claude-code`; a machine that still has that package keeps it too.
