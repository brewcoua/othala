"""Ops that run a package tool or git: exec, package_install, npm_install, uv_install, clone_into.

Wire formats and semantics are Rust's (`src/txn/ops/{exec,pkg,recipe}.rs`), so a
journal written by either implementation rolls back with the other.
"""

import os
import re
import stat
import tempfile
from collections.abc import Callable, Mapping
from typing import Any

from ...sysio import net as _net
from ...sysio import proc as _proc
from ..fs import Loc, TxnFs
from ..op import Action, TxnError, missing_dirs, path_undo

_KEY_CAP = 64 * 1024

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


# --- pgp_key_import ---------------------------------------------------------


def _need_gpg() -> None:
    if _proc.which("gpg") is None:
        raise TxnError("gpg is missing", "install gnupg and run again")


def _has_pgp_key(fingerprint: str) -> bool:
    return _run(["gpg", "--batch", "--no-tty", "--list-keys", fingerprint]).code == 0


def pgp_key_import_action(_fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    url = _text(spec, "url")
    fingerprint = _text(spec, "fingerprint").upper()

    def already_done() -> bool:
        _need_gpg()
        return _has_pgp_key(fingerprint)

    def apply(_: dict[str, Any]) -> None:
        _need_gpg()
        try:
            key = _net.get(url, _KEY_CAP)
        except OSError as error:
            raise TxnError(f"downloading pgp key {url}: {error}") from error
        with tempfile.TemporaryDirectory(prefix="othala-pgp-") as directory:
            key_file = os.path.join(directory, "key.asc")
            with open(key_file, "wb") as handle:
                handle.write(key)
            os.chmod(key_file, 0o600)
            out = _run(
                [
                    "gpg",
                    "--batch",
                    "--no-tty",
                    "--status-fd",
                    "1",
                    "--import",
                    key_file,
                ],
                env={"GNUPGHOME": directory},
            )
            if out.code != 0:
                stderr = out.stderr.decode(errors="replace").strip()
                raise TxnError(f"gpg could not read key from {url}: {stderr}")
            imported = [
                fields[1].upper()
                for line in out.lines()
                if line.startswith("[GNUPG:] IMPORT_OK ")
                and len(fields := line.removeprefix("[GNUPG:] IMPORT_OK ").split()) > 1
            ]
            if not imported or any(f != fingerprint for f in imported):
                got = ", ".join(imported) or "nothing"
                raise TxnError(
                    f"the key at {url} is {got}, not {fingerprint}; refusing to import"
                )
            _check(["gpg", "--batch", "--no-tty", "--import", key_file])

    def verify() -> None:
        if not _has_pgp_key(fingerprint):
            raise TxnError(f"pgp key {fingerprint} is not in the keyring after import")

    return Action(
        {"op": "pgp_key_import", "url": url, "fingerprint": fingerprint},
        lambda: f"import pgp key {fingerprint} from {url}",
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        verify,
    )


# --- package_install --------------------------------------------------------


def _tool(spec: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    tool = spec["tool"]
    match tool:
        case {"tool": "pacman"}:
            return {"tool": "pacman"}, "pacman"
        case {"tool": "helper", "name": str(name)}:
            return {"tool": "helper", "name": name}, name
    raise ValueError("unknown package tool")


def _installed(packages: list[str]) -> bool:
    return _run(["pacman", "-T", *packages]).code == 0


def package_install_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    tool, name = _tool(spec)
    packages = _strings(spec, "packages")
    noconfirm = _flag(spec, "noconfirm")
    count = len(packages)

    def already_done() -> bool:
        if _proc.which("pacman") is None:
            raise TxnError(
                "pacman is missing; this package set is for a different distribution"
            )
        if _proc.which(name) is None:
            raise TxnError(f"{name} is not installed")
        return _installed(packages)

    def apply(_: dict[str, Any]) -> None:
        if tool["tool"] == "pacman":
            command, privileged = ["pacman", "-S", "--needed"], True
        else:
            command, privileged = [name, "-S", "--needed"], False
        if noconfirm:
            command.append("--noconfirm")
        _check(
            [*command, *packages],
            privileged=privileged,
            stdin="inherit",
            output="inherit",
        )

    def verify() -> None:
        if not _installed(packages):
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
    privileged = tool["tool"] != "helper"
    command = [name, "-Syu"]
    if noconfirm:
        command.append("--noconfirm")

    def already_done() -> bool:
        if _proc.which("pacman") is None:
            raise TxnError(
                "pacman is missing; this system upgrade is for a different distribution"
            )
        if _proc.which(name) is None:
            raise TxnError(f"{name} is not installed")
        return False

    def apply(_: dict[str, Any]) -> None:
        _check(command, privileged=privileged, stdin="inherit", output="inherit")

    def verify() -> None:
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
            raise TxnError(
                f"{manager} is missing", f"install it ({manager} on Arch) and run again"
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
        raise TxnError("uv is missing", "install it (uv on Arch) and run again")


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


# --- flatpak_install and flatpak_update -------------------------------------


def _need_flatpak() -> None:
    if _proc.which("flatpak") is None:
        raise TxnError(
            "flatpak is missing", "install it (flatpak on Arch) and run again"
        )


def _flatpak_installed() -> set[str]:
    out = _run(["flatpak", "list", "--user", "--app", "--columns=application"])
    if out.code != 0:
        return set()
    return {line.strip() for line in out.lines() if line.strip()}


def flatpak_install_action(_fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    remote = _text(spec, "remote")
    remote_url = _text(spec, "remote_url")
    packages = _strings(spec, "packages")

    def already_done() -> bool:
        if _proc.which("flatpak") is None:
            return False
        have = _flatpak_installed()
        return all(p in have for p in packages)

    def apply(_: dict[str, Any]) -> None:
        _need_flatpak()
        _check(
            [
                "flatpak",
                "remote-add",
                "--user",
                "--if-not-exists",
                remote,
                remote_url,
            ],
            output="inherit",
        )
        have = _flatpak_installed()
        todo = [p for p in packages if p not in have]
        if todo:
            _check(
                ["flatpak", "install", "--user", "--noninteractive", remote, *todo],
                output="inherit",
            )

    def verify() -> None:
        have = _flatpak_installed()
        if left := [p for p in packages if p not in have]:
            raise TxnError(
                f"{left[0]} is not installed as a user flatpak after flatpak install"
            )

    return Action(
        {
            "op": "flatpak_install",
            "remote": remote,
            "remote_url": remote_url,
            "packages": packages,
        },
        lambda: f"install user flatpak from {remote}: {' '.join(packages)}",
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        verify,
    )


def flatpak_update_action(_fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    remote = _text(spec, "remote")
    packages = _strings(spec, "packages")

    def already_done() -> bool:
        if _proc.which("flatpak") is None:
            return True
        have = _flatpak_installed()
        return not any(p in have for p in packages)

    def apply(_: dict[str, Any]) -> None:
        _need_flatpak()
        have = _flatpak_installed()
        if present := [p for p in packages if p in have]:
            _check(
                ["flatpak", "update", "--user", "--noninteractive", *present],
                output="inherit",
            )

    return Action(
        {"op": "flatpak_update", "remote": remote, "packages": packages},
        lambda: f"update user flatpak from {remote}: {' '.join(packages)}",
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


# --- registry ---------------------------------------------------------------

BUILDERS: dict[str, Builder] = {
    "exec": exec_action,
    "pgp_key_import": pgp_key_import_action,
    "package_install": package_install_action,
    "system_upgrade": system_upgrade_action,
    "npm_install": npm_install_action,
    "npm_update": npm_update_action,
    "uv_install": uv_install_action,
    "uv_update": uv_update_action,
    "flatpak_install": flatpak_install_action,
    "flatpak_update": flatpak_update_action,
    "clone_into": clone_into_action,
    "pull_in": pull_in_action,
}
REVERTERS: dict[str, Reverter] = {
    "clone_into": revert_clone_into,
    # Nothing to put back: a snapshot is the way back, or there was nothing to undo.
    **{
        kind: (lambda *_args: lambda: None)
        for kind in (
            "exec",
            "pgp_key_import",
            "package_install",
            "system_upgrade",
            "npm_install",
            "npm_update",
            "uv_install",
            "uv_update",
            "flatpak_install",
            "flatpak_update",
            "pull_in",
        )
    },
}
