"""Twin machines: the same command run by Rust and by Python on identical fixture trees.

`/etc`, `/proc/cpuinfo` and `/sys/bus/pci/devices` are the host's, and both
implementations hard-code them. Each run therefore happens inside `bwrap`, with
the whole filesystem read-only, the sandbox directory writable, and those three
paths replaced by directories of the sandbox. HOME and the XDG directories are
temporary, `PATH` holds only stubs, and `sudo` is a stub that runs its command
as the user inside that namespace. Nothing reaches the machine.

`sudo install -o root` cannot be done by a user, so the `install` stub drops
`-o` and `-g`; the installed file is then not root-owned, and an op that checks
for that fails after applying and rolls back, identically on both sides. A
file that is already current is a no-op on both.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass, field
from pathlib import Path

import _guard
import stubs

CLI = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).resolve().parent / "fixtures/config"
RUST = Path(os.environ.get("OTHALA_RUST_BIN") or CLI / "target/debug/othala")
TXN = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")
STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ|(?<!\d)\d{8}-\d{6}(?!-)")

BWRAP = shutil.which("bwrap") or "bwrap"


def _available() -> bool:
    if not shutil.which(BWRAP) or not RUST.is_file() or os.geteuid() == 0:
        return False
    return (
        subprocess.run(
            [BWRAP, "--unshare-net", "--ro-bind", "/", "/", "--", "/usr/bin/true"],
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )


AVAILABLE = _available()
needs_twin = unittest.skipUnless(
    AVAILABLE, "needs bwrap, the Rust binary (OTHALA_RUST_BIN) and a non-root user"
)

# Programs run by `sudo`: found on PATH by name, so each needs a stub that runs the real one.
_WRAPPED = ("install", "cp", "rm", "rmdir", "cmp")
_INSTALL = """
n=$#; i=0
while [ $i -lt $n ]; do
  a=$1; shift; i=$((i+1))
  case "$a" in -o|-g) shift; i=$((i+1));; *) set -- "$@" "$a";; esac
done
exec /usr/bin/install "$@"
"""
_SYSTEMCTL = """
[ "$1" = --user ] && shift
case "$1" in
  is-enabled)
    if [ -f "$S/unit.$2" ]; then st=$(cat "$S/unit.$2"); else st=disabled; fi
    echo "$st"
    case "$st" in enabled*|static|indirect|alias|generated) exit 0;; *) exit 1;; esac;;
  enable) echo enabled > "$S/unit.$2"; exit 0;;
  disable) echo disabled > "$S/unit.$2"; exit 0;;
  list-unit-files) for u; do :; done
    grep -qx -- "$u" "$S/units.known" 2>/dev/null && echo "$u enabled"; exit 0;;
esac
exit 0
"""
_KSCREEN = """
[ "$1" = -j ] && { cat "$S/kscreen.json"; exit 0; }
exit 0
"""
_PGREP = '[ -f "$S/pgrep.ok" ]\n'
_FC_LIST = """
[ "$1" = -q ] && grep -qx -- "$2" "$S/fonts" 2>/dev/null
"""

# Run the Python platform APIs while CLI dispatch is being ported separately.
_PLATFORM = """
import sys
from functools import partial
from othala import cli, txn, {module}
from othala.cmd_txn import Options, forward_logs
from othala.paths import PathError, Paths

args = sys.argv[1:]
paths = Paths.from_env()
log = partial(cli._log, color="never")
options = Options("--dry-run" in args, "--yes" in args, True, "never", log)
command = " ".join(["othala", *args])
try:
    with forward_logs(log):
        sys.exit({entry})
except (OSError, PathError, txn.TxnError) as error:
    sys.exit(cli._fail(str(error), getattr(error, "hint", None), "never"))
"""

PCI_AMD, PCI_INTEL, PCI_NVIDIA = "0x1002", "0x8086", "0x10de"
VGA, DISPLAY_3D, BRIDGE = "0x030000", "0x038000", "0x060000"


@dataclass
class Machine:
    """What a sandbox holds before the command runs; each side gets its own copy."""

    os_id: str = "arch"
    cpu: str | None = "AuthenticAMD"
    pci: list[tuple[str, str, str]] = field(
        default_factory=lambda: [("0000:00:02.0", VGA, PCI_AMD)]
    )
    units: tuple[str, ...] = ()
    fonts: tuple[str, ...] = ()
    files: dict[str, str] = field(default_factory=dict)


class Side:
    """One sandbox, driven by one implementation."""

    def __init__(self, test: unittest.TestCase, launcher: list[str], machine: Machine):
        self.root = Path(
            test.enterContext(tempfile.TemporaryDirectory(prefix="othala-twin-"))
        ).resolve()
        self.launcher = launcher
        self.home = self.root / "home"
        self.repo = self.root / "repo"
        self.etc = self.root / "etc"
        self.state = self.home / ".local/state/othala"
        shutil.copytree(FIXTURE, self.repo)
        for directory in (self.home / ".config/othala", self.etc, self.root / "run"):
            directory.mkdir(parents=True)
        (self.home / ".config/othala/local.toml").write_text(
            '[modules]\nenabled = ["starship", "foot"]\n'
        )
        (self.etc / "os-release").write_text(f"ID={machine.os_id}\n")
        self.machine = machine
        for where, text in machine.files.items():
            self.put(where, text)
        cpuinfo = "vendor_id\t: " + machine.cpu + "\n" if machine.cpu else ""
        (self.root / "cpuinfo").write_text(f"processor\t: 0\n{cpuinfo}")
        for name, klass, vendor in machine.pci:
            device = self.root / "pci" / name
            device.mkdir(parents=True)
            (device / "class").write_text(klass + "\n")
            (device / "vendor").write_text(vendor + "\n")
        (self.root / "pci").mkdir(exist_ok=True)

        self.stubs = stubs.install(self.root / "stubs")
        for name in _WRAPPED:
            body = _INSTALL if name == "install" else f'exec /usr/bin/{name} "$@"\n'
            self.stubs.replace(name, body)
        for name, body in (
            ("systemctl", _SYSTEMCTL),
            ("kscreen-doctor", _KSCREEN),
            ("pgrep", _PGREP),
            ("fc-list", _FC_LIST),
            ("mkinitcpio", "exit 0\n"),
            ("grub-mkconfig", "exit 0\n"),
        ):
            self.stubs.replace(name, body)
        (self.stubs.state / "units.known").write_text(
            "".join(f"{u}\n" for u in machine.units)
        )
        (self.stubs.state / "fonts").write_text(
            "".join(f"{f}\n" for f in machine.fonts)
        )
        self.env = {
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_STATE_HOME": str(self.home / ".local/state"),
            "XDG_DATA_HOME": str(self.home / ".local/share"),
            "XDG_CACHE_HOME": str(self.home / ".cache"),
            "XDG_RUNTIME_DIR": str(self.root / "run"),
            "TMPDIR": str(self.root / "run"),
            "TMUX_TMPDIR": str(self.root / "run"),
            "OTHALA_ROOT": str(self.repo),
            "OTHALA_OS_ID": machine.os_id,
            "PATH": str(self.stubs.bin),
            "PYTHONPATH": str(CLI),
            "PYTHONDONTWRITEBYTECODE": "1",
            "NO_COLOR": "1",
            "LC_ALL": "C",
            "CI": "1",
        }

    def put(self, where: str, text: str, mode: int = 0o644) -> Path:
        """`etc/x`, `repo/x` or `home/x`: a file of the sandbox."""
        path = self.root / where
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(mode)
        return path

    def pgrep(self, running: bool = True) -> None:
        marker = self.stubs.state / "pgrep.ok"
        marker.touch() if running else marker.unlink(missing_ok=True)

    def monitors(self, *names: str) -> None:
        outputs = [
            {
                "name": name,
                "connected": True,
                "enabled": True,
                "priority": i + 1,
                "pos": {"x": 1920 * i, "y": 0},
                "scale": 1,
                "rotation": 1,
                "currentModeId": "1",
                "size": {"width": 1920, "height": 1080},
                "modes": [],
            }
            for i, name in enumerate(names)
        ]
        (self.stubs.state / "kscreen.json").write_text(json.dumps({"outputs": outputs}))
        self.pgrep()

    def unit(self, name: str, state: str) -> None:
        (self.stubs.state / f"unit.{name}").write_text(state + "\n")

    def run(
        self,
        *args: str,
        code: int | None = 0,
        launcher: list[str] | None = None,
        stdin: str | None = None,
    ) -> "Result":
        program = launcher or self.launcher
        _guard.check_env([*program, *args], self.env)
        argv = [
            BWRAP,
            "--die-with-parent",
            "--ro-bind", "/", "/",
            "--dev", "/dev",
            "--unshare-pid",
            "--unshare-net",
            "--proc", "/proc",
            "--bind", str(self.root), str(self.root),
            "--bind", str(self.etc), "/etc",
            "--ro-bind", str(self.root / "cpuinfo"), "/proc/cpuinfo",
            "--ro-bind", str(self.root / "pci"), "/sys/bus/pci/devices",
            "--chdir", str(self.root),
            *program,
            *args,
        ]  # fmt: skip
        done = subprocess.run(
            argv,
            env=self.env,
            input=stdin or "",
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        result = Result(
            done.returncode,
            self.scrub(done.stdout),
            self.scrub(done.stderr),
            self.calls(),
        )
        if code is not None and done.returncode != code:
            raise AssertionError(
                f"{argv[-len(args) - 1 :]!r} exited {done.returncode}, not {code}\n"
                f"stdout: {result.stdout}\nstderr: {result.stderr}"
            )
        return result

    def scrub(self, text: str) -> str:
        return STAMP.sub(
            "<stamp>", TXN.sub("<txn>", text.replace(str(self.root), "<sb>"))
        )

    def platform(
        self, module: str, entry: str, *args: str, code: int | None = 0
    ) -> "Result":
        script = _PLATFORM.format(module=module, entry=entry)
        return self.run(*args, code=code, launcher=[sys.executable, "-c", script])

    def calls(self) -> list[str]:
        return [
            self.scrub(line).replace("<sb>/stubs/bin", "<bin>")
            for line in self.stubs.calls()
        ]

    def clear_calls(self) -> None:
        (self.stubs.state / "calls").unlink(missing_ok=True)

    def tree(self, *, under: str = "") -> dict[str, tuple[int, object]]:
        """Every file of the sandbox that a command can change, by content and mode."""
        out: dict[str, tuple[int, object]] = {}
        for top in ("home", "etc"):
            base = self.root / top
            for path in sorted(base.rglob("*")):
                relative = f"{top}/{path.relative_to(base)}"
                if path.name == "othala.lock" or not relative.startswith(under):
                    continue
                if path.is_relative_to(self.state / "txn"):
                    continue
                mode = path.lstat().st_mode
                if path.is_symlink():
                    content: object = os.readlink(path)
                elif path.is_dir():
                    content = None
                else:
                    content = self.scrub(path.read_text(errors="replace"))
                out[relative] = (stat.S_IMODE(mode), content)
        return out

    def journals(self) -> list[dict]:
        """Every journal in the order it ran, with ids and clocks scrubbed."""
        out = []
        for path in sorted((self.state / "txn").glob("*/journal.json")):
            journal = json.loads(path.read_text())
            out.append(
                (
                    journal["started"],
                    json.loads(self.scrub(json.dumps(journal, sort_keys=False))),
                )
            )
        out.sort(key=lambda item: item[0])
        scrubbed = []
        for _, journal in out:
            for key in ("id", "started"):
                journal.pop(key)
            scrubbed.append(journal)
        return scrubbed

    def txn_ids(self) -> list[str]:
        return sorted(p.name for p in (self.state / "txn").glob("*"))


@dataclass
class Result:
    code: int
    stdout: str
    stderr: str
    calls: list[str]


class Twins:
    """Rust and Python sides of one machine."""

    def __init__(self, test: unittest.TestCase, machine: Machine | None = None):
        machine = machine or Machine()
        self.rust = Side(test, [str(RUST)], machine)
        self.python = Side(test, [sys.executable, "-m", "othala"], machine)
        self.sides = (self.rust, self.python)

    def each(self, method: str, *args, **kwargs):
        return [getattr(side, method)(*args, **kwargs) for side in self.sides]
