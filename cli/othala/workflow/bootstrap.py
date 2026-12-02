"""Provision the base Arch system and the managed checkout."""

import os
from functools import partial
from pathlib import Path

from .. import compat
from ..commands import repo as cmd_repo
from ..commands.txn import Options, _confirm, interactive, mutating
from ..machine import hardware, system
from ..modules import catalog as modules
from ..modules import recipe
from ..paths import PathError, Paths
from ..sysio import proc as _proc
from ..txn import engine as txn
from ..txn.fs import Loc, TxnFs, show_path
from ..txn.ops.checkout import GIT, destination
from . import steps as cmd_steps

ORDER = ("base", "helper", "checkout", "hardware", "system")
_PARU = "https://aur.archlinux.org/paru.git"
_URL = "https://gitlab.com/futharkd/othala/cli.git"


def checkout(paths: Paths, command: str, options: Options) -> Paths:
    if paths.managed_checkout is not None:
        try:
            cmd_repo.pull(paths, command, options)
        except cmd_steps.STEP_ERRORS as error:
            options.log(
                "warn",
                f"could not update the checkout ({error}); bootstrapping it as it is",
                scope="repo",
            )
    elif not os.environ.get("OTHALA_ROOT") and not Path(paths.root).is_dir():
        txn.run(
            paths,
            "repo",
            command,
            [
                {
                    "op": "clone",
                    "checkout": "config",
                    "url": os.environ.get("OTHALA_REPO") or _URL,
                }
            ],
            dry_run=options.dry_run,
            locked=not options.dry_run,
            report=True,
        )
        if options.dry_run:
            return paths
        dest = destination(paths)
        paths = Paths.from_env()
        if paths.managed_checkout is None:
            raise PathError(
                f"{show_path(dest, paths.home)} is not a managed Othala checkout",
                "use the monorepo URL and resolve any legacy checkout before running setup",
            )
        options.log(
            "info",
            f"to push the managed checkout from this machine: git -C {show_path(dest, paths.home)} "
            "remote set-url origin git@gitlab.com:futharkd/othala/cli.git",
            scope="repo",
        )
    compat.require(paths)
    return paths


def _helper(paths: Paths, command: str, options: Options) -> None:
    if helper := recipe._helper():
        options.log("info", f"{helper} is already installed", scope="pkg")
        return
    candidates = dict.fromkeys((os.environ.get("OTHALA_AUR_HELPER"), "paru", "yay"))
    broken = next((name for name in candidates if name and _proc.which(name)), None)
    if broken:
        options.log(
            "warn",
            f"{broken} is installed but will not run; rebuilding paru from source",
            scope="pkg",
        )
    fs = TxnFs(paths)
    target = Loc("cache", "build/paru")
    if not options.dry_run:
        if fs.lstat(target) is not None:
            fs.remove_tree(target, ("cache",))
        fs.make_parents(target, 0o700)
    path = fs.abs(target)
    if _proc.which("rustup"):
        try:
            cargo = _proc.run(["cargo", "--version"]).code == 0
        except _proc.ProcError:
            cargo = False
        if not cargo:
            options.log(
                "warn",
                "cargo does not run; rustup default stable, then othala bootstrap --only helper",
                scope="pkg",
            )
    txn.run(
        paths,
        "pkg",
        command,
        [
            {
                "op": "exec",
                "what": "paru",
                "visible": True,
                "tty": False,
                "argv": {
                    "program": GIT[0],
                    "args": [
                        *GIT[1:],
                        "clone",
                        "--quiet",
                        "--depth",
                        "1",
                        "--",
                        _PARU,
                        path,
                    ],
                },
            },
            {
                "op": "exec",
                "what": "paru",
                "visible": True,
                "tty": True,
                "argv": {"program": "makepkg", "args": ["-si"], "cwd": path},
            },
        ],
        dry_run=options.dry_run,
        locked=not options.dry_run,
        report=True,
    )
    if not options.dry_run and recipe._helper() is None:
        options.log(
            "warn",
            "paru could not be installed; othala sync will skip the AUR packages",
            scope="pkg",
        )


def run(
    paths: Paths,
    command: str,
    options: Options,
    *,
    start: str | None,
    only: str | None,
) -> None:
    os_id = (
        os.environ.get("OTHALA_OS_ID") or modules._os_release_id("/etc") or "unknown"
    )
    if os_id != "arch":
        raise PathError(
            f"othala bootstrap provisions Arch (this is {os_id})",
            "see docs/00-arch-install.md",
        )
    if _proc.which("sudo") is None:
        raise PathError(
            "sudo is required to install packages",
            "install sudo, and add yourself to wheel",
        )
    with mutating(paths, options):
        todo, done = cmd_steps.selected(paths, "bootstrap", ORDER, start, only, options)
        if interactive(options) and not options.yes:
            options.log("info", f"steps: {', '.join(todo)}", scope="bootstrap")
            if not _confirm("run these steps?", True):
                raise PathError("bootstrap cancelled")
        with cmd_steps.open_log(paths, "bootstrap", options) as log:
            steps = cmd_steps.Steps("bootstrap", options, len(todo), log)
            for step in todo:
                steps.next(step)
                resume = f"fix it, then run othala bootstrap (or othala bootstrap --from {step})"
                if step == "checkout":
                    paths = steps.must(
                        resume, partial(checkout, paths, command, options)
                    )
                    if options.dry_run and not Path(paths.root).exists():
                        break
                else:
                    steps.must(
                        resume, partial(_run_step, step, paths, command, options)
                    )
                if step not in done:
                    done.append(step)
                cmd_steps.record(paths, "bootstrap", done, options)
            options.log("info", "bootstrap complete", scope="bootstrap")
            options.log("info", "next: othala setup", scope="bootstrap")


def _run_step(step: str, paths: Paths, command: str, options: Options) -> None:
    if step == "base":
        txn.run(
            paths,
            "pkg",
            command,
            [
                {
                    "op": "package_install",
                    "tool": {"tool": "pacman"},
                    "packages": ["base-devel", "git"],
                    "noconfirm": options.yes or recipe._flag("OTHALA_NOCONFIRM"),
                }
            ],
            dry_run=options.dry_run,
            locked=not options.dry_run,
            report=True,
        )
    elif step == "helper":
        _helper(paths, command, options)
    else:
        compat.require(paths)
        if (hardware.run if step == "hardware" else system.run)(
            paths, command, options
        ):
            raise PathError("the step did not succeed")
