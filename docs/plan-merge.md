# Plan: keep or take, for merged keys

Status: planned, nothing implemented (2026-11-25). When it lands, its contract moves to
[cli.md](cli.md) (Merged files) and this page is removed.

Goal: a setting changed in System Settings, or in any program whose file othala merges into,
survives an update unless the user chooses othala's value. Today `link`, `module add`, `setup`,
`update` and a theme apply set every key a fragment names, so a hand edit of one of those keys is
overwritten with a backup and no question.

## 1. What counts as a user edit

Each merged key has three values:

| Value | Where it comes from |
|---|---|
| ours | the module's fragment, or the rendered emitter output, now |
| written | what othala last wrote for the key, from the record (section 2) |
| live | the target file in `$HOME`, now |

| Case | Action |
|---|---|
| live = ours | nothing |
| no record yet, or live = written | write ours, as today: the module changed, or the key is new |
| live differs from written and from ours | a user edit: ask (section 3) |
| the key is gone from live but is in the record | a user edit: System Settings deletes a key when it is reset to its default |

A key whose name is on the keep list (section 4) is never written and never asked about.

## 2. The record

`~/.local/state/othala/merged.json`, written in the same transaction as the target file:

```json
{
  ".config/kglobalshortcutsrc": {
    "[services][foot.desktop] _launch": "Meta+Shift+Return"
  },
  ".pi/agent/settings.json": {
    "theme": "\"othala\""
  }
}
```

A KConfig key is `<group path> <key>`. A JSON key is the top-level key, its value the compact
JSON text, so one comparison serves both kinds. Only keys othala wrote or confirmed are recorded.
A missing record means "never written", which is the case today on every machine, so the first
run after the upgrade asks nothing and only fills the record.

## 3. The question

Asked before the transaction runs, once per edited key, grouped by file:

```text
~/.config/kglobalshortcutsrc [services][foot.desktop] _launch
  yours  Meta+Shift+T
  ours   Meta+Shift+Return
keep yours (k), keep yours always (K), take ours (t)?
```

- `k` leaves the key alone this run and asks again next time ours differs.
- `K` leaves it alone and adds it to the keep list.
- `t` writes ours.

Without a terminal (`--no-input`, `CI`, a pipe), the key is kept and a warning names it, since
keeping loses nothing. `--yes` does not answer it: it confirms destructive actions, and taking ours
is the destructive choice here.

## 4. The keep list

In `local.toml`, beside `[overrides]`:

```toml
[merge.keep]
".config/kglobalshortcutsrc" = ["[services][foot.desktop] _launch"]
```

Removing an entry by hand hands the key back to the module; the next run asks again if the
values differ.

## 5. Where it reaches

| Command | Change |
|---|---|
| `link`, `module add`, `setup`, `update` | `merge::plan` asks before building the writes |
| theme apply (emitters with `merge = "kconfig"`) | `render::merged` goes through the same check, so a font set in System Settings is asked about too |
| `diff` | shows each edited key with yours and ours, and kept keys as kept |
| `doctor` | lists kept keys under links, and warns about a kept key the module no longer sets |
| `unlink`, `module remove` | drop the module's keys from the record; the files stay as they are |

## 6. Open questions

- Is a kept key per machine (`local.toml`, as written above) the right place, or should a key
  kept on every machine move into the module instead? Per machine is assumed.
- The one JSON merge today, `pi`'s `.pi/agent/settings.json`, is in scope above. pi rewrites the
  file as it runs, so it may ask more often than Plasma; drop JSON merges if that proves noisy.
