"""Install the checkout's root-owned configuration and enable its system units."""

import stat
from dataclasses import dataclass

from ..context import Options, confirm, interactive, mutating
from ..link import plan as link
from ..modules import catalog as modules
from ..modules import local_toml, selection
from ..paths import Paths
from ..sysio import proc as _proc
from ..txn import engine as txn
from ..txn.fs import Loc, TxnFs
from ..txn.op import TxnError
from ..txn.ops.system import same_content

UNITS = (
    ("greetd.service", "nothing will present a login prompt"),
    ("grub-btrfsd.service", "skipping it"),
    ("snapper-timeline.timer", "skipping it"),
    ("snapper-cleanup.timer", "snapshots would accumulate unbounded"),
    ("NetworkManager.service", "nothing will bring a network up"),
    ("bluetooth.service", "skipping it"),
    ("power-profiles-daemon.service", "skipping it"),
    ("systemd-timesyncd.service", "the clock will drift"),
    ("firewalld.service", "nothing will filter incoming connections"),
    ("pcscd.socket", "skipping it"),
)
SNAPPER_FILES = frozenset(
    {
        "etc/conf.d/snapper",
        "etc/default/grub-btrfs/config",
        "etc/snap-pac.ini",
        "etc/snapper/configs/root",
    }
)
SNAPPER_UNITS = frozenset(
    {
        "grub-btrfsd.service",
        "snapper-timeline.timer",
        "snapper-cleanup.timer",
    }
)
_ROOT = Loc("repo", "system")


def snapper_enabled(paths: Paths, *, etc: str = "/etc") -> bool:
    document, _ = local_toml.read(paths)
    listed = selection.listed(document)
    all_modules = modules.load_all(paths)
    if any(module.name == "snapper" for module in all_modules):
        return "snapper" in modules.enabled(
            all_modules, modules.distro(etc=etc), listed
        )
    return True if listed is None else "snapper" in listed


def install_op(src: Loc, rel: str, stamp: str) -> dict[str, object]:
    dest = Loc.parse({"root": "etc", "rel": rel})
    backup = Loc.parse({"root": "state", "rel": f"backup/{stamp}/etc/{rel}"})
    return {
        "op": "install_system_file",
        "src": src.wire(),
        "dest": dest.wire(),
        "backup": backup.wire(),
    }


@dataclass(frozen=True)
class SystemFile:
    dest: Loc
    backup: Loc
    op: dict[str, object]
    current: bool
    differs: bool


def plan(fs: TxnFs, stamp: str, *, include_snapper: bool = True) -> list[SystemFile]:
    meta = fs.lstat(_ROOT)
    if meta is None or not stat.S_ISDIR(meta.st_mode):
        return []
    files = []
    for src, meta in fs.walk(_ROOT):
        if stat.S_ISDIR(meta.st_mode):
            continue
        if not src.rel.startswith("system/etc/"):
            raise TxnError(
                f"{src.rel} would install outside /etc; only /etc is managed"
            )
        if not include_snapper and src.rel.removeprefix("system/") in SNAPPER_FILES:
            continue
        rel = src.rel.removeprefix("system/etc/")
        op = install_op(src, rel, stamp)
        dest, backup = Loc.parse(op["dest"]), Loc.parse(op["backup"])
        current = same_content(fs, src, dest)
        files.append(
            SystemFile(dest, backup, op, current, not current and fs.exists(dest))
        )
    return files


def unit_installed(unit: str) -> bool:
    try:
        out = _proc.run(["systemctl", "list-unit-files", "--no-legend", unit])
    except _proc.ProcError:
        return False
    return bool(out.stdout.strip())


def run(paths: Paths, command: str, options: Options) -> int:
    def log(level: str, message: str) -> None:
        options.log(level, message, scope="system")

    def apply(ops: list[dict[str, object]]) -> None:
        txn.run(
            paths,
            "system",
            command,
            ops,
            dry_run=options.dry_run,
            locked=not options.dry_run,
            report=True,
        )

    fs = TxnFs(paths)
    with mutating(paths, options):
        with_snapper = snapper_enabled(paths)
        files = plan(fs, link.stamp(), include_snapper=with_snapper)
        if not files:
            log("info", f"no system files in {fs.show(_ROOT)}")
            return 0
        changed = 0
        for file in files:
            name = f"/etc/{file.dest.rel}"
            if file.current:
                log("info", f"{name} is current")
            elif file.differs:
                verb = "would back it up" if options.dry_run else "backing it up"
                log(
                    "warn",
                    f"{name} differs from the repository, {verb} to {fs.show(file.backup)}",
                )
                changed += 1
        if (
            changed
            and not options.dry_run
            and not options.yes
            and interactive(options)
            and not confirm(
                f"replace {changed} changed file(s) in /etc, keeping backups?", True
            )
        ):
            raise TxnError("nothing installed; the changed files are left as they are")
        apply([file.op for file in files])
        log("info", f"{len(files)} system file(s) checked")

        if not _proc.which("systemctl"):
            log("warn", "no systemctl; enable the system units by hand")
            return 0
        for unit, missing in UNITS:
            if not with_snapper and unit in SNAPPER_UNITS:
                continue
            if not unit_installed(unit):
                log("warn", f"{unit} is not installed; {missing}")
                continue
            try:
                # A broken unit does not take the other units or files back.
                apply([{"op": "enable_unit", "unit": unit, "user": False}])
            except (OSError, TxnError) as error:
                log("debug", str(error))
                log("warn", f"could not enable {unit}; enable it before rebooting")
    return 0
