# Plan: modules, portable setup, and Pi

Status: steps 1 to 5 of section 8 are implemented; the rest is planned. This page records the decisions taken
so far and what is still open or unverified. It spans all three repositories; when a part lands, its contract moves to
[cli.md](cli.md), [contract.md](contract.md) or the config repository's SPECS.md, and the part is
removed from here. Sections 2 (the picker) and 3 (installing) have landed and are gone; the others
keep their numbers, which the task list refers to.

Goals:

1. Use part of othala on a machine othala did not provision, for example a Fedora laptop running
   KDE that only wants the zsh, nvim and agent configuration.
2. Install only what a selected piece of configuration needs: the opencode config brings opencode,
   the nvim config brings neovim.
3. A full Pi configuration, with our own extensions and skills, on Claude (through Claude Code),
   Codex, Gemini and ollama.

## 1. Modules

Landed: the layout (`modules/<layer>/<name>/{module.json,home,emit}`), the manifest, the
`[modules] enabled` selection, `othala module` and its service verbs, `link`, `sync pkg`, `theme
reapply` and `doctor` acting on enabled modules only, and the migration ([cli.md](cli.md#modules));
`Distro` `arch` or `fedora`, per-distribution package lists and the `npm`, `git`, `repo` and
`release` recipes, which add up ([cli.md](cli.md#recipes)); `GuardFiles` and `othala heal`
([cli.md](cli.md#transactions)); `bootstrap` cut to the system layer, `othala setup` and its picker,
and `install.sh` on any distribution ([cli.md](cli.md#bootstrap-installer-and-releases)); and
`CONFIG_SCHEMA` 6 ([contract.md](contract.md) section 2). What is not implemented:

- The layout holds no `install/` directory for recipe data (keys, unit files, settings templates),
  and one planned module is not there: `system/aur-helper`.
- Services: `module add` enables and starts a module's service, and `module rm` stops it (0.16.0).
  The plan had `add` start nothing; the one service, SearXNG's socket, costs nothing until used.
- Debian and Ubuntu: an `apt` backend, official repositories only. A third `Distro`, a `debian`
  list beside `arch` and `fedora`, and the layer rule for it.
- The picker shows a label column and no description pane, on the belief that
  `inquire::MultiSelect` has no hook for the focused option. Not checked against inquire's source.

### Decisions kept

A repository other than the distribution's is one more party trusted with root, so only a
project's own, official repository is used (LibreWolf's on Fedora), never a third party's rebuild.

There is no recipe that runs an upstream install script. If a module ever has no other way, the kind
is added then.

Claude Code is the first `release` module, on Arch and Fedora alike: Anthropic signs `manifest.json`
for releases from 2.1.89 onward, and the manifest holds each platform's sha256. `othala update`
updates it through the same recipe, so the module sets `DISABLE_AUTOUPDATER=1` in Claude Code's
`settings.json`; Claude Code's own updater would replace the binary without the check.

Interruption: the guard and a recipe's install prefix are journalled before the recipe runs, so a
Ctrl+C or a kill leaves what `othala heal` or the next command's rollback restores.

## 4. The theme off Hyprland

Done in 0.13.0. The theme engine needed no change; each `tools` module that includes a generated
file ships a fallback, and none requires `theme` any more. See [cli.md](cli.md#the-linker)
(Fallback outputs) and the config repository's SPECS.md.

## 5. Coding agents

Done in 0.13.0: `agents` split into `agents-common`, `opencode` and `claude`; the plugins and the
futhark default are gone, and the commit rule is in `AGENTS.md`. See the config repository's
`docs/24-agents.md`, and [cli.md](cli.md#modules) (Renamed modules) for the migration.

## 6. Pi

Done in 0.14.0: the `pi` module (Pi 1.5, the Claude bridge, the question UI, offline by default),
and the `guardrails`, `lsp`, `memory`, `btw`, `simplify`, `models-discovery`, `budget` and `tasks`
extensions. See the config repository's `docs/25-pi.md`, and [cli.md](cli.md) for merged JSON files
and the npm `prefix` the module relies on. Decisions are in
[plan-modules-tasks.md](plan-modules-tasks.md) (Phase 5). What is not done:

- An in-Pi plan view (`j`/`k`, `v` to select, `c` to comment, `a` to approve), if reviewing in
  `$EDITOR` gets in the way.
- Pi 1.5 does not run extension commands in print mode, so `/tasks` needs the TUI or RPC.

## 7. SearXNG

Done in 0.15.0, with the `web` extension. See the config repository's `docs/26-searxng.md`, and
[plan-modules-tasks.md](plan-modules-tasks.md) (Phase 6) for what changed from this plan.

`modules/tools/searxng`, a Podman quadlet run as a systemd user service. Podman is in the official
repositories of Arch and Fedora, so the module behaves the same on both.

- Image `docker.io/searxng/searxng`, pinned by digest.
- Bound to `127.0.0.1` only. Limiter and Valkey off: one local user.
- `settings.yml` in the module: `use_default_settings: true`, the engines kept under
  `engines: keep_only`, and `search.formats: [html, json]`, since the agent reads JSON.

It starts when used and stops when idle, through socket activation, so no client tracks it and any
number of Pi sessions can share it:

```text
searxng.socket          ListenStream=127.0.0.1:8888, always on
searxng-proxy.service   systemd-socket-proxyd --exit-idle-time=15min 127.0.0.1:8889
                        Requires= and After=searxng.service
searxng.service         the container on 127.0.0.1:8889, StopWhenUnneeded=yes
```

The first search after an idle stop waits for the container to start, so the `web` extension's
timeout covers it. `othala module stop searxng` stops the socket too.

## 8. Order of work

1. Done: module manifests, `othala module` and its alias, `link` and `sync pkg` per module, the
   migration, schema 5. Arch only. See [cli.md](cli.md#modules).
2. Done: `bootstrap` split from `setup`; `install.sh` on any distribution; the dnf backend; recipes
   that add up with `release` verification, `GuardFiles`, `othala heal`; schema 6. See
   [cli.md](cli.md#recipes).
3. Done: the picker and `othala setup`. See [cli.md](cli.md#setup).
4. Done: the agents split and cleanup; the `theme` module off Hyprland; renamed modules and
   fallback outputs. See [cli.md](cli.md#modules).
5. Done: Pi, its configuration and extensions. See the config repository's `docs/25-pi.md`.
6. Done: SearXNG and the `web` extension; the `documents` skill. See the config repository's
   `docs/26-searxng.md`.

## 9. Open and unverified

- That Pi's `tool_call` hooks fire for calls Claude makes through the bridge. The bridge's source
  says so (it hands Pi's active tools to Claude and Pi runs every call); not yet seen with a
  Claude login.
- The `searxng` and `documents` modules on Fedora: the package names (`poppler-utils`,
  `python3-docx`, `libreoffice-writer` and the rest) and SELinux with the `z` volume option.
- The Agent SDK billing change Anthropic announced and reportedly withdrew; today bridge usage counts
  against the Claude subscription.
