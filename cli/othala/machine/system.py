"""Install the checkout's root-owned configuration and enable its system units."""

import stat
from dataclasses import dataclass
from pathlib import Path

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


def _enabled_with_options(
    paths: Paths, *, etc: str = "/etc"
) -> tuple[list[modules.Module], dict[str, list[str]]]:
    all_modules = modules.load_all(paths)
    if not any(
        module.system_env is not None or module.system_service is not None
        for module in all_modules
    ):
        return [], {}
    document, _ = local_toml.read(paths)
    enabled_names = modules.enabled(
        all_modules, modules.distro(etc=etc), selection.listed(document)
    )
    resolved = selection.resolved_options(
        all_modules, selection.listed_options(document)
    )
    return [modules.find(all_modules, name) for name in enabled_names], resolved


def module_system_files(paths: Paths, *, etc: str = "/etc") -> list[tuple[str, bytes]]:
    """Generated `/etc/<rel>` files declared by enabled modules' `system_env`."""
    enabled_mods, resolved = _enabled_with_options(paths, etc=etc)
    out: list[tuple[str, bytes]] = []
    for module in enabled_mods:
        if module.system_env is None:
            continue
        rendered = module.render_system_env(resolved.get(module.name))
        assert rendered is not None
        out.append((module.system_env.file, rendered.encode()))
    return out


def _systemd_running() -> bool:
    return Path("/run/systemd/system").is_dir()


def _unit_active(unit: str) -> bool:
    try:
        return _proc.run(["systemctl", "is-active", "--quiet", unit]).code == 0
    except _proc.ProcError:
        return False


def module_system_units_with_env(
    paths: Paths, *, etc: str = "/etc"
) -> list[tuple[str, str, str | None]]:
    """System units declared by enabled modules, paired with their optional `system_env.file`."""
    enabled_mods, _ = _enabled_with_options(paths, etc=etc)
    return [
        (
            module.system_service,
            f"module {module.name} will not start until installed",
            None if module.system_env is None else module.system_env.file,
        )
        for module in enabled_mods
        if module.system_service is not None
    ]


def module_system_units(paths: Paths, *, etc: str = "/etc") -> list[tuple[str, str]]:
    """System units declared by enabled modules' `system_service`."""
    return [
        (unit, missing)
        for unit, missing, _ in module_system_units_with_env(paths, etc=etc)
    ]


def unit_file_query(unit: str) -> str:
    """The unit-file pattern `systemctl list-unit-files` matches (template for `@instance`)."""
    head, sep, tail = unit.partition("@")
    if sep and tail and not tail.startswith(".") and "." in tail:
        return f"{head}@.{tail.rsplit('.', 1)[-1]}"
    return unit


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


def plan_generated(
    fs: TxnFs,
    stamp: str,
    generated: list[tuple[str, bytes]],
    static_rels: set[str],
) -> list[SystemFile]:
    files: list[SystemFile] = []
    for rel, content in generated:
        if rel in static_rels:
            raise TxnError(
                f"/etc/{rel} is both a static file under system/ and a module system_env file"
            )
        src = Loc("cache", f"system/{rel}")
        fs.write_file(src, content, 0o644, parents_mode=0o700)
        op = install_op(src, rel, stamp)
        dest, backup = Loc.parse(op["dest"]), Loc.parse(op["backup"])
        current = same_content(fs, src, dest)
        files.append(
            SystemFile(dest, backup, op, current, not current and fs.exists(dest))
        )
    return files


def unit_installed(unit: str) -> bool:
    queries = [unit]
    template = unit_file_query(unit)
    if template != unit:
        queries.append(template)
    for query in queries:
        try:
            out = _proc.run(["systemctl", "list-unit-files", "--no-legend", query])
        except _proc.ProcError:
            return False
        if out.stdout.strip():
            return True
    return False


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
        stamp = link.stamp()
        files = plan(fs, stamp, include_snapper=with_snapper)
        generated = module_system_files(paths)
        generated_files = (
            plan_generated(fs, stamp, generated, {f.dest.rel for f in files})
            if generated
            else []
        )
        changed_env = {f.dest.rel for f in generated_files if not f.current}
        files.extend(generated_files)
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
        units: list[tuple[str, str]] = [
            (unit, missing)
            for unit, missing in UNITS
            if with_snapper or unit not in SNAPPER_UNITS
        ]
        seen = {unit for unit, _ in units}
        module_env_by_unit: dict[str, str | None] = {}
        for unit, missing, env_file in module_system_units_with_env(paths):
            module_env_by_unit[unit] = env_file
            if unit not in seen:
                units.append((unit, missing))
                seen.add(unit)
        for unit, missing in units:
            if not unit_installed(unit):
                log("warn", f"{unit} is not installed; {missing}")
                continue
            try:
                # A broken unit does not take the other units or files back.
                apply([{"op": "enable_unit", "unit": unit, "user": False}])
            except (OSError, TxnError) as error:
                log("debug", str(error))
                log("warn", f"could not enable {unit}; enable it before rebooting")
                continue
            if unit not in module_env_by_unit or not _systemd_running():
                continue
            env_file = module_env_by_unit[unit]
            verb = (
                "start"
                if not _unit_active(unit)
                else "restart"
                if env_file is not None and env_file in changed_env
                else None
            )
            if verb is None:
                continue
            try:
                apply(
                    [
                        {
                            "op": "exec",
                            "what": f"{verb} {unit}",
                            "argv": {
                                "program": "systemctl",
                                "args": [verb, unit],
                                "privileged": True,
                            },
                            "visible": False,
                            "tty": False,
                        }
                    ]
                )
            except (OSError, TxnError) as error:
                log("debug", str(error))
                log(
                    "warn", f"could not {verb} {unit}; run sudo systemctl {verb} {unit}"
                )
    return 0
