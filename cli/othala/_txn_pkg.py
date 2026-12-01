"""Ops that run a package tool or git: exec, package_install, npm_install, uv_install, clone_into, add_repo.

Wire formats and semantics are Rust's (`src/txn/ops/{exec,pkg,recipe}.rs`), so a
journal written by either implementation rolls back with the other.
"""

import os
import re
import stat
from collections.abc import Callable, Mapping
from typing import Any

from . import _proc
from ._txn_fs import Loc, TxnFs
from ._txn_op import (
    Action,
    TxnError,
    missing_dirs,
    path_undo,
)

ETC = "/etc"
Builder = Callable[[TxnFs, Mapping[str, Any]], Action]
Reverter = Callable[
    [TxnFs, str, int, dict[str, Any], dict[str, Any]], Callable[[], None]
]


def quote(text: str) -> str:
    if text and re.fullmatch(r"[A-Za-z0-9\-_./=:,+@%^]+", text):
        return text
    return "'" + text.replace("'", "'\\''") + "'"


def _show(argv: list[str], privileged: bool = False) -> str:
    return " ".join([*(["sudo"] if privileged else []), *(quote(a) for a in argv)])


def _run(argv: list[str], **options: Any) -> _proc.Out:
    try:
        return _proc.run(argv, **options)
    except _proc.ProcError as error:
        raise TxnError(error.chain()) from error


def _check(argv: list[str], **options: Any) -> _proc.Out:
    try:
        return _proc.check(argv, **options)
    except _proc.ProcError as error:
        raise TxnError(error.chain()) from error


def _strings(spec: Mapping[str, Any], key: str) -> list[str]:
    value = spec[key]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise TypeError(f"expected a list of strings for {key}")
    return value


def _opt_loc(spec: Mapping[str, Any], key: str) -> Loc | None:
    value = spec.get(key)
    return None if value is None else Loc.parse(value)


def _flag(spec: Mapping[str, Any], key: str, default: bool = False) -> bool:
    value = spec.get(key, default)
    if not isinstance(value, bool):
        raise TypeError(f"expected a boolean for {key}")
    return value


def _text(spec: Mapping[str, Any], key: str) -> str:
    value = spec[key]
    if not isinstance(value, str):
        raise TypeError(f"expected a string for {key}")
    return value


# --- exec -------------------------------------------------------------------


def _argv(
    spec: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str], bool, dict[str, str], str | None]:
    raw = spec["argv"]
    if not isinstance(raw, dict):
        raise TypeError("expected argv")
    command = [_text(raw, "program"), *_strings({"a": raw.get("args", [])}, "a")]
    env = {}
    for pair in raw.get("env", []):
        if not (
            isinstance(pair, list)
            and len(pair) == 2
            and all(isinstance(v, str) for v in pair)
        ):
            raise TypeError("expected env pairs")
        env[pair[0]] = pair[1]
    cwd = raw.get("cwd")
    if cwd is not None and not isinstance(cwd, str):
        raise TypeError("expected a cwd string")
    return raw, command, _flag(raw, "privileged"), env, cwd


def exec_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    raw, command, privileged, env, cwd = _argv(spec)
    what = _text(spec, "what")
    visible, tty = _flag(spec, "visible"), _flag(spec, "tty")
    wire = {
        "op": "exec",
        "what": what,
        "argv": {
            "program": command[0],
            "args": command[1:],
            **({"env": raw["env"]} if raw.get("env") else {}),
            **({"cwd": cwd} if cwd is not None else {}),
            **({"privileged": True} if privileged else {}),
        },
        "visible": visible,
        "tty": tty,
    }

    def apply(_: dict[str, Any]) -> None:
        try:
            out = _proc.run(
                command,
                privileged=privileged,
                env=env,
                cwd=cwd,
                stdin="inherit" if tty else "null",
                output="inherit" if visible else "null",
            )
        except _proc.ProcError as error:
            raise TxnError(f"failed ({error.chain()})") from error
        if out.code != 0:
            code = out.code if out.code is not None else 1
            raise TxnError(f"failed (status {code})")

    return Action(
        wire,
        lambda: f"{what}: {_show(command, privileged)}",
        lambda: False,
        lambda _id, _index: {"undo": "nothing"},
        lambda undo: apply(undo),
        lambda: None,
    )


# --- package_install --------------------------------------------------------


def _tool(spec: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    tool = spec["tool"]
    match tool:
        case {"tool": "pacman"}:
            return {"tool": "pacman"}, "pacman"
        case {"tool": "dnf"}:
            return {"tool": "dnf"}, "dnf"
        case {"tool": "helper", "name": str(name)}:
            return {"tool": "helper", "name": name}, name
    raise ValueError("unknown package tool")


def _installed(tool: dict[str, Any], packages: list[str]) -> bool:
    program = ["rpm", "-q"] if tool["tool"] == "dnf" else ["pacman", "-T"]
    return _run([*program, *packages]).code == 0


def package_install_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    tool, name = _tool(spec)
    packages = _strings(spec, "packages")
    noconfirm = _flag(spec, "noconfirm")
    database = "rpm" if tool["tool"] == "dnf" else "pacman"
    count = len(packages)

    def already_done() -> bool:
        if _proc.which(database) is None:
            raise TxnError(
                f"{database} is missing; this package set is for a different distribution"
            )
        if _proc.which(name) is None:
            raise TxnError(f"{name} is not installed")
        return _installed(tool, packages)

    def apply(_: dict[str, Any]) -> None:
        match tool["tool"]:
            case "pacman":
                command, privileged = ["pacman", "-S", "--needed"], True
            case "dnf":
                command, privileged = ["dnf", "install"], True
            case _:
                command, privileged = [name, "-S", "--needed"], False
        if noconfirm:
            command.append("--assumeyes" if tool["tool"] == "dnf" else "--noconfirm")
        _check(
            [*command, *packages],
            privileged=privileged,
            stdin="inherit",
            output="inherit",
        )

    def verify() -> None:
        if not _installed(tool, packages):
            raise TxnError(
                f"{name} reported success, but some packages are still missing"
            )

    return Action(
        {
            "op": "package_install",
            "tool": tool,
            "packages": packages,
            "noconfirm": noconfirm,
        },
        lambda: (
            f"install {count} package{'' if count == 1 else 's'} with {name}: {' '.join(packages)}"
        ),
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        verify,
    )


def system_upgrade_action(_fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    tool, name = _tool(spec)
    noconfirm = _flag(spec, "noconfirm")
    fedora = tool["tool"] == "dnf"
    database = "rpm" if fedora else "pacman"
    privileged = tool["tool"] != "helper"
    command = [name, "upgrade" if fedora else "-Syu"]
    if noconfirm:
        command.append("--assumeyes" if fedora else "--noconfirm")

    def already_done() -> bool:
        if _proc.which(database) is None:
            raise TxnError(
                f"{database} is missing; this system upgrade is for a different distribution"
            )
        if _proc.which(name) is None:
            raise TxnError(f"{name} is not installed")
        return False

    def apply(_: dict[str, Any]) -> None:
        _check(command, privileged=privileged, stdin="inherit", output="inherit")

    def verify() -> None:
        if fedora:
            out = _run(["dnf", "check-update", "--quiet"])
            left = out.lines() if out.code == 100 else []
        else:
            left = [
                line
                for line in _run(["pacman", "-Qu"]).lines()
                if line.strip() and "[ignored]" not in line
            ]
        if left:
            raise TxnError(
                f"{name} reported success, but {len(left)} package(s) are still out of date"
            )

    return Action(
        {"op": "system_upgrade", "tool": tool, "noconfirm": noconfirm},
        lambda: f"upgrade every package with {_show(command, privileged)}",
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        verify,
    )


# --- npm_install and npm_update ---------------------------------------------


def _prefix(prefix: Loc | None) -> Loc:
    return Loc("home", ".local") if prefix is None else prefix


def _prefix_text(prefix: Loc | None) -> str:
    return f"~/{'.local' if prefix is None else prefix.rel}"


def _modules(manager: str) -> str:
    return "node_modules" if manager == "pnpm" else "lib/node_modules"


def _package_dir(manager: str, prefix: Loc | None, package: str) -> Loc:
    base = _prefix(prefix)
    return Loc(base.root, f"{base.rel}/{_modules(manager)}/{package}")


def _manager(spec: Mapping[str, Any]) -> str:
    manager = spec.get("manager", "npm")
    if manager not in ("npm", "pnpm"):
        raise ValueError("unknown node package manager")
    return manager


def npm_install_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    packages = _strings(spec, "packages")
    prefix = _opt_loc(spec, "prefix")
    manager = _manager(spec)

    def missing() -> list[str]:
        return [p for p in packages if not fs.exists(_package_dir(manager, prefix, p))]

    def already_done() -> bool:
        if not missing():
            return True
        if _proc.which(manager) is None:
            what = (
                "nodejs-npm on Fedora, npm on Arch"
                if manager == "npm"
                else "pnpm on Arch"
            )
            raise TxnError(
                f"{manager} is missing", f"install it ({what}) and run again"
            )
        return False

    def apply(_: dict[str, Any]) -> None:
        base = _prefix(prefix)
        if manager == "pnpm":
            # pnpm refuses a --dir that does not exist.
            fs.make_parents(Loc(base.root, f"{base.rel}/x"))
            command = ["pnpm", "add", "--config.strict-dep-builds=false", "--dir"]
        else:
            command = ["npm", "install", "--global", "--prefix"]
        _check([*command, fs.abs(base), *packages], output="inherit")

    def verify() -> None:
        if left := missing():
            raise TxnError(
                f"{left[0]} is not under {_prefix_text(prefix)}/{_modules(manager)} after {manager} install"
            )

    return Action(
        {
            "op": "npm_install",
            "packages": packages,
            "prefix": prefix.wire() if prefix else None,
            "manager": manager,
        },
        lambda: (
            f"install with {manager} into {_prefix_text(prefix)}: {' '.join(packages)}"
        ),
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        verify,
    )


def npm_update_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    packages = _strings(spec, "packages")
    prefix = _opt_loc(spec, "prefix")
    manager = _manager(spec)

    def installed() -> list[str]:
        return [
            p
            for p in packages
            if fs.lstat(_package_dir(manager, prefix, p)) is not None
        ]

    def already_done() -> bool:
        if not installed():
            return True
        if _proc.which(manager) is None:
            raise TxnError(f"{manager} is missing")
        return False

    def apply(_: dict[str, Any]) -> None:
        where = fs.abs(_prefix(prefix))
        args = (
            ["--config.strict-dep-builds=false", "--dir", where, "--latest"]
            if manager == "pnpm"
            else ["--global", "--prefix", where]
        )
        if present := installed():
            _check([manager, "update", *args, *present], output="inherit")

    return Action(
        {
            "op": "npm_update",
            "packages": packages,
            "prefix": prefix.wire() if prefix else None,
            "manager": manager,
        },
        lambda: (
            f"update with {manager} in {_prefix_text(prefix)}: {' '.join(packages)}"
        ),
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        lambda: None,
    )


# --- uv_install and uv_update -----------------------------------------------

# Where `uv tool install` puts each tool, one environment per package.
_UV_TOOLS = ".local/share/uv/tools"


def _uv_installed(fs: TxnFs, packages: list[str]) -> list[str]:
    return [p for p in packages if fs.exists(Loc("home", f"{_UV_TOOLS}/{p}"))]


def _need_uv() -> None:
    if _proc.which("uv") is None:
        raise TxnError(
            "uv is missing", "install it (uv on Arch and Fedora) and run again"
        )


def uv_install_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    packages = _strings(spec, "packages")
    python = spec.get("python")
    if python is not None and not isinstance(python, str):
        raise ValueError("python must be a string")

    def missing() -> list[str]:
        installed = _uv_installed(fs, packages)
        return [p for p in packages if p not in installed]

    def already_done() -> bool:
        if not missing():
            return True
        _need_uv()
        return False

    def apply(_: dict[str, Any]) -> None:
        pinned = ["--python", python] if python else []
        for package in missing():
            _check(["uv", "tool", "install", *pinned, package], output="inherit")

    def verify() -> None:
        if left := missing():
            raise TxnError(
                f"{left[0]} is not under ~/{_UV_TOOLS} after uv tool install"
            )

    return Action(
        {"op": "uv_install", "packages": packages, "python": python},
        lambda: f"install with uv tool: {' '.join(packages)}",
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        verify,
    )


def uv_update_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    packages = _strings(spec, "packages")

    def already_done() -> bool:
        if not _uv_installed(fs, packages):
            return True
        _need_uv()
        return False

    def apply(_: dict[str, Any]) -> None:
        if present := _uv_installed(fs, packages):
            _check(["uv", "tool", "upgrade", *present], output="inherit")

    return Action(
        {"op": "uv_update", "packages": packages},
        lambda: f"update with uv tool: {' '.join(packages)}",
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        lambda: None,
    )


# --- clone_into -------------------------------------------------------------


def _same_url(a: str, b: str) -> bool:
    def norm(url: str) -> str:
        return url.strip().rstrip("/").removesuffix(".git")

    return norm(a) == norm(b)


def _in_managed_checkout(fs: TxnFs, dest: Loc) -> bool:
    # After the cutover the agents clone's path links into the managed
    # checkout, which `self update` moves: there is nothing to clone or pull.
    checkout = fs.paths.managed_checkout
    if checkout is None:
        return False
    real = os.path.realpath(fs.abs(dest))
    root = os.path.realpath(checkout)
    return real == root or real.startswith(root + os.sep)


def clone_into_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    url = _text(spec, "url")
    dest = Loc.parse(spec["dest"])
    shown = fs.show(dest)
    git = ["git", "-c", "core.hooksPath=/dev/null"]
    hint = "move it aside, or change dest in the module"

    def already_done() -> bool:
        if _in_managed_checkout(fs, dest):
            return True
        meta = fs.lstat(dest)
        if meta is None:
            return False
        if not stat.S_ISDIR(meta.st_mode):
            raise TxnError(f"{shown} exists and is not a directory")
        if fs.exists(Loc(dest.root, f"{dest.rel}/.git")):
            out = _run([*git, "-C", fs.abs(dest), "remote", "get-url", "origin"])
            if out.code == 0 and _same_url(out.stdout.decode(errors="replace"), url):
                return True
            raise TxnError(f"{shown} is a clone of something other than {url}", hint)
        if not fs.listdir(dest):
            return False
        raise TxnError(f"{shown} exists and is not a clone of {url}", hint)

    def prepare(_id: str, _index: int) -> dict[str, Any]:
        if fs.lstat(dest) is not None:
            return path_undo([], {"was": "dir"})
        return path_undo(missing_dirs(fs, dest))

    def apply(_: dict[str, Any]) -> None:
        _check(
            [*git, "clone", "--quiet", "--depth", "1", "--", url, fs.abs(dest)],
            output="inherit",
        )

    def verify() -> None:
        if not fs.exists(Loc(dest.root, f"{dest.rel}/.git")):
            raise TxnError(f"{shown} is not a clone after git clone")

    return Action(
        {"op": "clone_into", "url": url, "dest": dest.wire()},
        lambda: f"clone {url} into {shown}",
        already_done,
        prepare,
        apply,
        verify,
    )


def revert_clone_into(
    fs: TxnFs, _txn: str, _index: int, op: dict[str, Any], undo: dict[str, Any]
) -> Callable[[], None]:
    dest = Loc.parse(op["dest"])
    made = [Loc.parse(loc) for loc in undo["made"]]
    absent = undo["prev"] == {"was": "absent"}

    def revert() -> None:
        if fs.lstat(dest) is not None:
            if absent:
                fs.remove_tree(dest, ("home", "data", "state", "cache"), depth=1)
            elif fs.exists(Loc(dest.root, f"{dest.rel}/.git")):
                # It was an empty directory: put it back that way.
                for name in fs.listdir(dest):
                    fs.remove_tree(
                        Loc(dest.root, f"{dest.rel}/{name}"),
                        ("home", "data", "state", "cache"),
                    )
        fs.remove_made(made)

    return revert


def pull_in_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    dest = Loc.parse(spec["dest"])
    meta = Loc(dest.root, f"{dest.rel}/.git")

    def already_done() -> bool:
        if _in_managed_checkout(fs, dest) or not fs.exists(meta):
            return True
        if _proc.which("git") is None:
            raise TxnError("git is missing")
        return False

    def apply(_: dict[str, Any]) -> None:
        _check(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "-C",
                fs.abs(dest),
                "pull",
                "--ff-only",
                "--quiet",
            ],
            output="inherit",
        )

    return Action(
        {"op": "pull_in", "dest": dest.wire()},
        lambda: f"fast-forward the clone at {fs.show(dest)}",
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        lambda: None,
    )


# --- add_repo ---------------------------------------------------------------


def parse_repo(text: str) -> list[dict[str, Any]]:
    """The sections of a `.repo` file with their `baseurl` and `gpgkey` values."""
    out: list[dict[str, Any]] = []
    key = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped[0] in "#;":
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            out.append({"id": stripped[1:-1].strip(), "baseurls": [], "gpgkeys": []})
            key = ""
            continue
        if not out:
            continue
        if line[:1] in (" ", "\t") and key:
            values = stripped
        elif "=" in stripped:
            name, _, values = stripped.partition("=")
            key = name.strip().lower()
        else:
            continue
        current = out[-1]
        if key == "baseurl":
            current["baseurls"].extend(u.rstrip("/") for u in values.split())
        elif key == "gpgkey":
            current["gpgkeys"].extend(values.split())
    return out


def installed_repo(wanted: list[dict[str, Any]]) -> str | None:
    """The installed repository, if any, that has the id or a base URL of one of `wanted`."""
    directory = os.path.join(ETC, "yum.repos.d")
    try:
        names = sorted(os.listdir(directory))
    except FileNotFoundError:
        return None
    for name in (n for n in names if n.endswith(".repo")):
        try:
            with open(os.path.join(directory, name), "rb") as file:
                text = file.read().decode("utf-8", errors="replace")
        except OSError:
            continue
        for have in parse_repo(text):
            for want in wanted:
                if have["id"] == want["id"]:
                    return f"{name} has [{have['id']}]"
                for base in want["baseurls"]:
                    if base in have["baseurls"]:
                        return f"{name} has [{have['id']}] at {base}"
    return None


def _sections(spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for section in spec["sections"]:
        if not isinstance(section, dict):
            raise TypeError("expected repository sections")
        out.append(
            {
                "id": _text(section, "id"),
                "baseurls": _strings(section, "baseurls"),
                "gpgkeys": _strings(section, "gpgkeys"),
            }
        )
    return out


def add_repo_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    url = _text(spec, "url")
    sections = _sections(spec)

    def already_done() -> bool:
        if installed_repo(sections) is not None:
            return True
        if _proc.which("dnf") is None:
            raise TxnError("dnf is missing; repository recipes are Fedora-only")
        return False

    def apply(_: dict[str, Any]) -> None:
        _check(
            ["dnf", "config-manager", "addrepo", f"--from-repofile={url}"],
            privileged=True,
            stdin="inherit",
            output="inherit",
        )

    def verify() -> None:
        if installed_repo(sections) is None:
            raise TxnError(
                f"no repository from {url} is configured after dnf config-manager addrepo"
            )

    return Action(
        {"op": "add_repo", "url": url, "sections": sections},
        lambda: f"add the dnf repository {url}",
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        verify,
    )


# --- registry ---------------------------------------------------------------

BUILDERS: dict[str, Builder] = {
    "exec": exec_action,
    "package_install": package_install_action,
    "system_upgrade": system_upgrade_action,
    "npm_install": npm_install_action,
    "npm_update": npm_update_action,
    "uv_install": uv_install_action,
    "uv_update": uv_update_action,
    "clone_into": clone_into_action,
    "pull_in": pull_in_action,
    "add_repo": add_repo_action,
}
REVERTERS: dict[str, Reverter] = {
    "clone_into": revert_clone_into,
    # Nothing to put back: a snapshot is the way back, or there was nothing to undo.
    **{
        kind: (lambda *_args: lambda: None)
        for kind in (
            "exec",
            "package_install",
            "system_upgrade",
            "npm_install",
            "npm_update",
            "uv_install",
            "uv_update",
            "pull_in",
            "add_repo",
        )
    },
}
