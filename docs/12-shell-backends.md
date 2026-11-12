# Shell backends

A backend is a whole shell implementation — bar, launcher, notifications, lock. This axis is the
escape hatch from lock-in, and it changes rarely. It is not the Settings app: a *preset* changes what
the desktop looks like, a *backend* changes what draws it.

```sh
othala shell list        # backends, marking the active one
othala shell show        # what is active and what it provides
othala shell use astral
othala shell restart
othala shell stop
```

One ships: `astral` (Quickshell), described in the [astral specification](https://gitlab.com/futharkd/othala/shell/-/blob/master/docs/astral.md).

Backends live in the **shell repository**, not this one: `OTHALA_SHELL_ROOT`, by default
`~/.local/share/othala/shell`. `othala shell use` reads `shells/<name>/profile.json` from there.

## Anatomy

```
shells/<name>/
├── profile.json     # what it is, what it needs, how to start it
└── stow/            # its own stow directory, one package per entry
```

The implementation lives *inside* the stow directory rather than beside it, so the files that
run are the files in the checkout — for astral, `stow/astral/.config/quickshell/astral/`, which
is what `qs -c astral` resolves to. Editing a QML file and restarting the shell needs no copy
step. QML shared between shells lives in the shell repository's `lib/`, which the profile's `lib`
field links under `$HOME`.

`profile.json` is checked on read, and an unknown key is an error. The authoritative field list
is section 3 of the [contract](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/contract.md); the fields are:

| Key | Meaning |
|---|---|
| `name`, `description` | What `othala shell list` prints |
| `components` | Which of bar, launcher, notifications, osd, lock, session, settings, dashboard, utilities, clipboard, capture it provides. Informational |
| `packages` | What it needs, inline: a list as in a module's `install` recipe: names, or `{"name": …, "aur": true}`, installed by `othala shell use` |
| `stow` | Its stow packages. Defaults to every directory in its `stow/` |
| `lib` | A `$HOME`-relative directory the shell repository's `lib/` is linked into, file by file |
| `start`, `stop`, `reload` | Lists of steps, each an argv run without a shell: `["qs", "-c", "astral"]`, or `{"run": [...], "may_fail": true}` for one whose failure is expected and not worth a warning. Best-effort: none of them may fail a switch |
| `programs` | Entries for the `othala` table in `hyprland.lua`, replacing the defaults |
| `layer_rules` | `hl.layer_rule` entries matching the backend's own layershell namespaces |
| `replaces` | Applications that must not run alongside it |

`start`, `stop`, `reload` and `programs` may use two placeholders: `{bin}`, the absolute path of
the running `othala`, and `{shell_root}`, the shell checkout. Any other `{name}` is an error.
astral's `start` uses the first: `["env", "OTHALA_BIN={bin}", "qs", "-c", "astral", "-d", "-n"]`,
so the shell calls the same binary that started it.

## Switching

`othala shell use <name>`:

1. unlinks the old backend's packages — exactly the links that point into them, so the swap
   leaves no orphans;
2. links the new one's packages, with the same backups as `othala link`;
3. regenerates `~/.local/state/othala/generated/hypr-shell.lua`;
4. `hyprctl reload`, then rebuilds `~/.local/share/applications/mimeinfo.cache` with
   `update-desktop-database`, because GIO, and so Thunar's "Open With", reads a backend's desktop
   entries through that cache;
5. runs the new backend's `start`.

Its `packages` are installed first. `othala sync pkg` installs the active backend's inline
packages along with the enabled modules' packages, and no other backend's.

`hypr-shell.lua` is the **only** place Hyprland learns which shell is running, which keeps
`hyprland.lua` and `conf.d/` backend-agnostic. It is written from `profile.json` and holds three
things: the `othala` table overrides, the layer rules, and one `hl.on("hyprland.start", …)` that
runs `start`. That handler does not displace the one in `conf.d/60-autostart.lua` — Hyprland
keeps a vector of callbacks per event and runs all of them.

It is written by `othala shell use`, not by an emitter, because it changes when the backend
changes and emitters run on every theme switch.

Nothing in the `hyprland` module, `presets/`, `schemes/` or the emitters changes when the backend does. If a
backend needs one of them edited, the abstraction has sprung a leak.

## Writing a new one

1. `shells/<name>/profile.json` in the shell repository. Declare `components` honestly: a component you do not provide
   falls back to the default program, and one you claim and do not have is a dead keybind.
2. `shells/<name>/stow/<pkg>/…` mirroring `$HOME`, laid out like a module's `home/` ([`02-stow.md`](02-stow.md)). No colour,
   radius or font in any of it.
3. The `packages` field of the profile, for what it needs.
4. `replaces` for anything that must not run alongside it. `othala doctor` reports a conflict;
   two notification daemons is the case worth naming, because neither can detect the other and
   the only symptom is notifications going somewhere nobody is looking.
5. `othala shell use <name>`, then `othala doctor`.

If any step required editing something outside `shells/` and `lib/` in the shell repository,
that is the finding — write it down rather than working around it.
