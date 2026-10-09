# othala shell

The Quickshell desktop for [othala](https://gitlab.com/futharkd/othala/cli). One directory per
shell; `astral` is the only one today.

```
lib/              common QML library shared by the shells, linked per file into $HOME (profile `lib`)
shells/<name>/
  profile.json    packages, start/stop/reload steps, Hyprland programs and layer rules
  stow/           the shell's files, linked into $HOME
.ci/              static checks
othala.toml       which othala binary and layout schema this checkout needs
```

othala finds this checkout at `OTHALA_SHELL_ROOT` (default `~/.local/share/othala/shell`) and
reads `shells/<name>/profile.json` from it; `othala shell use <name>` installs the profile's
packages, links its `stow/` and starts it. Appearance comes from the state files the CLI
writes (`theme.json`, `themes.json`), and the shell changes anything by calling the `othala`
binary. Both directions are specified in
[`docs/contract.md`](https://gitlab.com/futharkd/othala/cli/-/blob/master/docs/contract.md) in the
cli repository.

The theme data lives in the [config repository](https://gitlab.com/futharkd/othala/config).

Checks: `.ci/check.sh` (pre-commit: QML syntax, no colour literals, shell scripts).
