"""Stand-ins for every program an install recipe can run: pacman, paru, dnf, rpm, sudo, npm, pnpm, uv, git, curl, systemctl, gpg.

`install(root)` writes the stubs to `root/bin` and keeps their state under
`root/state`; put `root/bin` alone on `PATH`. Each call is appended to
`state/calls` as `<program> <arguments>`, and the stubs keep just enough state
(installed packages, cloned directories, node packages) for prechecks and
verifications to see what an install did. Nothing here reaches the machine.
"""

import os
import stat
from pathlib import Path

_HEAD = """#!/bin/sh
PATH=/usr/bin:/bin
S='{state}'
printf '%s\\n' "$(basename "$0") $*" >> "$S/calls"
"""

_BODIES = {
    "pacman": """
case "$1" in
  -Qq) cat "$S/pacman.installed" 2>/dev/null; exit 0;;
  -T) shift; miss=0
      for p; do grep -qx -- "$p" "$S/pacman.installed" 2>/dev/null || { echo "$p"; miss=1; }; done
      [ $miss = 0 ] && exit 0; exit 127;;
  -S) shift; for p; do case "$p" in -*) ;; *) echo "$p" >> "$S/pacman.installed";; esac; done; exit 0;;
esac
exit 0
""",
    "rpm": """
shift; [ "$1" = --qf ] && shift 2
miss=0
for p; do
  if grep -qx -- "$p" "$S/rpm.installed" 2>/dev/null; then echo "$p"
  else echo "package $p is not installed"; miss=1; fi
done
exit $miss
""",
    "dnf": """
case "$1" in
  install) shift; for p; do case "$p" in -*) ;; *) echo "$p" >> "$S/rpm.installed";; esac; done;;
  config-manager) echo "$*" >> "$S/repos";;
esac
exit 0
""",
    "npm": """
shift; [ "$1" = --global ] && shift
[ "$1" = --prefix ] && P="$2" && shift 2
for p; do mkdir -p "$P/lib/node_modules/$p"; echo '{}' > "$P/lib/node_modules/$p/package.json"; done
exit 0
""",
    "pnpm": """
shift 2; [ "$1" = --dir ] && P="$2" && shift 2
for p; do mkdir -p "$P/node_modules/$p"; echo '{}' > "$P/node_modules/$p/package.json"; done
exit 0
""",
    "uv": """
[ "$2" = install ] || exit 0
for p; do P="$p"; done
mkdir -p "$HOME/.local/share/uv/tools/$P"
exit 0
""",
    "git": """
while [ "$1" = -c ]; do shift 2; done
case "$1" in
  clone)
    while [ "$#" -gt 2 ]; do shift; done
    url="$1"; dest="$2"; mkdir -p "$dest/.git"; echo "$url" > "$dest/.git/url"
    while read -r rel; do
      [ -n "$rel" ] || continue
      mkdir -p "$dest/$rel"; echo x > "$dest/$rel/.keep"
    done < "$S/clone.dirs" 2>/dev/null
    exit 0;;
  -C) dir="$2"; shift 2
      case "$1" in remote) cat "$dir/.git/url"; exit 0;; esac
      exit 0;;
esac
exit 0
""",
    "sudo": """
[ "$1" = -- ] && shift
exec "$@"
""",
    "systemctl": "exit 0\n",
    "curl": "exit 0\n",
    "gpg": "exit 1\n",
    "snapper": "exit 0\n",
}
_BODIES["paru"] = _BODIES["pacman"].replace(
    'case "$1" in', 'case "$1" in\n  --version) echo stub 1.0; exit 0;;', 1
)
_BODIES["yay"] = _BODIES["paru"]


class Stubs:
    def __init__(self, root: Path):
        self.root = root
        self.bin = root / "bin"
        self.state = root / "state"

    def calls(self) -> list[str]:
        """The calls so far, with the stub directory written `<bin>`."""
        try:
            lines = (self.state / "calls").read_text().splitlines()
        except FileNotFoundError:
            return []
        return [line.replace(str(self.bin), "<bin>") for line in lines]

    def installed(self, manager: str = "pacman") -> list[str]:
        try:
            return (self.state / f"{manager}.installed").read_text().split()
        except FileNotFoundError:
            return []

    def have(self, *packages: str, manager: str = "pacman") -> None:
        with (self.state / f"{manager}.installed").open("a") as file:
            file.writelines(f"{p}\n" for p in packages)

    def clone_dirs(self, *rel: str) -> None:
        """What a stubbed `git clone` creates inside the clone."""
        (self.state / "clone.dirs").write_text("".join(f"{r}\n" for r in rel))

    def replace(self, name: str, body: str) -> None:
        """A different stub for one program, keeping the call log."""
        self._write(name, body)

    def _write(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(_HEAD.format(state=self.state) + body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def install(root: Path, *, skip: tuple[str, ...] = ()) -> Stubs:
    stubs = Stubs(root)
    stubs.bin.mkdir(parents=True, exist_ok=True)
    stubs.state.mkdir(parents=True, exist_ok=True)
    for name, body in _BODIES.items():
        if name not in skip:
            stubs._write(name, body)
    return stubs


def env_for(root: Path) -> dict[str, str]:
    """An environment that resolves only the stubs."""
    return {"PATH": str(root / "bin"), "OTHALA_STUB_ROOT": str(root)} | {
        k: v for k, v in os.environ.items() if k in ("LANG", "LC_ALL")
    }
