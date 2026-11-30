"""Read-only checks and reports for `othala doctor`."""

import json
import os
import re
import stat
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, NotRequired, TextIO, TypedDict

from . import (
    __version__,
    _doctor_host,
    _theme_files,
    cmd_module,
    compat,
    link,
    modules,
    resolve,
    theme,
)
from ._txn_fs import Loc, TxnFs, show_path
from .cmd_diff import _merge_rows, _theme_rows
from .cmd_txn import _MARKS
from .paths import PathError, Paths
from .snapshot import _display, _which
from .txn import JournalStore, TxnError

Level = Literal["ok", "warn", "problem"]


class Finding(TypedDict):
    level: Level
    message: str
    details: NotRequired[list[str]]


@dataclass
class Section:
    name: str
    findings: list[Finding] = field(default_factory=list)

    def add(self, level: Level, message: str, *, details: list[str] | None = None):
        item: Finding = {"level": level, "message": message}
        if details:
            item["details"] = details
        self.findings.append(item)


@dataclass
class Report:
    sections: list[Section]

    @property
    def problems(self) -> int:
        return self._count("problem")

    @property
    def warnings(self) -> int:
        return self._count("warn")

    def _count(self, level: Level) -> int:
        return sum(f["level"] == level for s in self.sections for f in s.findings)

    def json(self) -> str:
        value = {
            "sections": [
                {"name": s.name, "findings": s.findings} for s in self.sections
            ],
            "problems": self.problems,
            "warnings": self.warnings,
        }
        return json.dumps(value, ensure_ascii=False, indent=2) + "\n"

    def text(self, *, color: bool = False, utf8: bool = False, home: str = "") -> str:
        marks = {"ok": "ok", "warn": "warn", "problem": "failed"}
        plain = {"ok": "ok", "warn": "warn", "problem": "error"}

        def glyph(level: Level) -> str:
            unicode, ascii_, style = _MARKS[marks[level]]
            return f"{style}{unicode if utf8 else ascii_}\x1b[0m"

        lines = []
        for section in self.sections:
            if not section.findings:
                continue
            lines.append(f"\x1b[1m{section.name}\x1b[0m" if color else section.name)
            for item in section.findings:
                level, message = item["level"], item["message"]
                if color:
                    lines.append(f"  {glyph(level)} {_highlight(message, home)}")
                    lines.extend(
                        f"      \x1b[2m{d}\x1b[0m" for d in item.get("details", [])
                    )
                else:
                    lines.append(f"  {plain[level]}: {message}")
                    lines.extend(f"      {d}" for d in item.get("details", []))
        problems, warnings = self.problems, self.warnings
        problem_text = f"{problems} problem(s)" if problems else "no problems"
        warning_text = f"{warnings} warning(s)"
        if color:
            level = "problem" if problems else "ok"
            style = _MARKS[marks[level]][2]
            if warnings:
                warning_text = f"{_MARKS['warn'][2]}{warning_text}\x1b[0m"
            lines.append(
                f"\n{glyph(level)} {style}{problem_text}\x1b[0m, {warning_text}"
            )
        else:
            prefix = "error" if problems else "info"
            lines.append(f"{prefix}: {problem_text}, {warning_text}")
        return "\n".join(lines) + "\n"


_HIGHLIGHTS = (
    (
        r"((config repo )?SPECS\.md §[0-9.]+|docs/[0-9a-z-]+\.md( §[0-9.]+)?)",
        "\x1b[2m\\1\x1b[22m",
    ),
    (r"(^|[ (=])((~|/)[^ ;,)]*)", "\\1\x1b[4m\\2\x1b[24m"),
    (r"^([A-Za-z0-9._-]+):( |$)", "\x1b[1m\\1\x1b[22m:\\2"),
    (r"(^|[ (])([0-9]+ [a-z-]+(\([a-z]+\))?)", "\\1\x1b[35m\\2\x1b[39m"),
    (r"(; install )([^ ;,()]+)", "\\1\x1b[36m\\2\x1b[39m"),
    (
        r"(run |\()((sudo [^ ;,()]+|othala|oth|snapper)( [^ ;,()]+)+)",
        "\\1\x1b[36m\\2\x1b[39m",
    ),
)


def _highlight(message: str, home: str) -> str:
    if len(home) > 1:
        message = message.replace(f"{home}/", "~/")
    for pattern, replacement in _HIGHLIGHTS:
        message = re.sub(pattern, replacement, message)
    return message


def _deps(_paths: Paths, section: Section) -> None:
    if _which("git"):
        section.add("ok", "git present")
    else:
        section.add("problem", "required command missing: git")


def _checkout(paths: Paths) -> tuple[Path, tuple[str, ...]]:
    # Legacy config is its own repo. Source installations and developer clones
    # track config/ in the parent; constrain the installer probe to that payload.
    if paths.managed_checkout:
        return Path(paths.managed_checkout), ("config/modules",)
    root = Path(paths.root)
    source = Path(__file__).resolve().parents[2]
    if root == source / "config" and (source / ".git").exists():
        return source, ("config/modules",)
    return root, ("modules",)


def _repo_link(fs: TxnFs, loc: Loc) -> bool:
    target = fs.readlink(loc)
    return target is not None and Path(
        link.resolve(link.normalize(str(fs._path(loc))), target)
    ).is_relative_to(link.normalize(fs.paths.root))


def _repo(paths: Paths, section: Section, executable: Path | None) -> None:
    root = show_path(Path(paths.root), paths.home)
    checkout, _ = _checkout(paths)
    if (checkout / ".git").exists():
        section.add("ok", f"config checkout at {root}")
    else:
        section.add(
            "problem",
            f"{root} is not a git checkout of othala's config repository; run othala bootstrap",
        )
    try:
        manifest = compat.read(paths)
    except compat.CompatError as error:
        section.add("problem", str(error))
    else:
        if manifest is None:
            section.add(
                "warn",
                "the config checkout has no othala.toml, so compatibility is not checked; "
                "run othala repo pull",
            )
        elif (mismatch := compat.check_manifest(manifest)) is not None:
            section.add("problem", f"{mismatch}; {mismatch.hint}")
        else:
            section.add(
                "ok",
                f"othala {__version__} fits the config checkout "
                f"(needs {manifest.cli}, schema {manifest.schema})",
            )

    try:
        exe = (executable if executable is not None else Path(sys.argv[0])).resolve(
            strict=True
        )
    except (OSError, ValueError) as error:
        section.add("warn", f"cannot tell where this othala is: {error}")
    else:
        shown = show_path(exe, paths.home)
        if exe.parent == Path(paths.bin_dir):
            section.add("ok", f"othala {__version__} at {shown}")
        elif paths.managed_checkout and exe.is_relative_to(
            Path(paths.managed_checkout).resolve()
        ):
            # The launcher in bin_dir execs the checkout's Python; self update
            # moves the checkout, not a binary.
            section.add(
                "ok",
                f"othala {__version__} runs from the managed checkout "
                f"{show_path(Path(paths.managed_checkout), paths.home)}",
            )
        else:
            bindir = show_path(Path(paths.bin_dir), paths.home)
            section.add(
                "warn",
                f"othala runs from {shown}, not {bindir}; "
                "othala self update only replaces a binary there",
            )
        owner = _doctor_host.command("pacman", "-Qo", "--quiet", str(exe))
        if owner is not None and owner.returncode == 0:
            section.add(
                "warn",
                f"{shown} belongs to the {owner.stdout.strip()} package; "
                "update it with pacman, not othala self update",
            )
    fs = TxnFs(paths)
    for name in ("othala", "oth"):
        loc = Loc("home", str(Path(paths.bin_dir, name).relative_to(paths.home)))
        if _repo_link(fs, loc):
            section.add(
                "problem",
                f"{fs.show(loc)} is a link into the checkout, left from the shell othala; "
                "run install.sh again to replace it",
            )


def _enabled(
    paths: Paths,
) -> tuple[list[modules.Module], list[str], modules.Distro | None]:
    machine = modules.distro(etc=str(_doctor_host.ROOT / "etc"))
    installed = modules.load_all(paths)
    return installed, cmd_module.enabled(paths, installed, machine), machine


def _links(paths: Paths, section: Section) -> None:
    installed, enabled, machine = _enabled(paths)
    stow = link.StowDir.modules(paths, installed, enabled, machine)
    for pkg in stow.packages():
        try:
            counts = Counter(
                c.kind for c in link.link(paths, stow, [pkg], "doctor").pending()
            )
        except (link.LinkError, OSError) as error:
            section.add("problem", f"{pkg}: {error}")
            continue
        stale = counts["stale"] + counts["replace"]
        foreign, elsewhere, unlinked = (
            counts["conflict"],
            counts["relink"],
            counts["create"],
        )
        if stale:
            section.add(
                "problem",
                f"{pkg}: {stale} link(s) point at a missing file; run othala link",
            )
        if foreign:
            section.add(
                "problem",
                f"{pkg}: {foreign} path(s) occupied by something othala does not own; run othala link",
            )
        if elsewhere:
            section.add(
                "warn",
                f"{pkg}: {elsewhere} link(s) point elsewhere in the checkout; run othala link {pkg}",
            )
        if unlinked:
            section.add(
                "warn", f"{pkg}: {unlinked} file(s) not linked; run othala link {pkg}"
            )
        if not (stale or foreign or elsewhere or unlinked):
            section.add("ok", f"{pkg}: linked")
    fs = TxnFs(paths)
    try:
        rows = list(_merge_rows(fs, enabled))
    except (PathError, OSError, ValueError) as error:
        section.add("problem", f"merge: {error}")
    else:
        for row in rows:
            shown = show_path(Path(row.data["path"] or ""), paths.home)
            if row.data["change"] == "edited":
                section.add(
                    "warn",
                    f"{shown} {row.data['key']}: changed by hand; othala link asks whether to keep it",
                )
            else:
                section.add(
                    "warn",
                    f"{shown}: a module's keys are not merged in; run othala link",
                )


def _installer(paths: Paths, section: Section) -> None:
    fs = TxnFs(paths)
    if _repo_link(fs, Loc("home", ".zshenv")):
        for name in (".zshrc", ".zprofile", ".zlogin", ".zlogout"):
            loc = Loc("home", name)
            if fs.lstat(loc) is not None and not _repo_link(fs, loc):
                section.add(
                    "warn",
                    f"{fs.show(loc)} exists, and zsh never reads it: ZDOTDIR points at ~/.config/zsh. "
                    "An installer most likely wrote it; move anything worth keeping into "
                    "~/.config/zsh/conf.d/99-local.zsh and delete the file",
                )
    checkout, scoped = _checkout(paths)
    if not (checkout / ".git").exists() or not _which("git"):
        return
    args = (
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-C",
        str(checkout),
        "status",
        "--porcelain",
        "--",
        *scoped,
    )
    result = _doctor_host.command(*args, optional=False)
    if result is None:
        raise PathError(f"starting {_display(args)}")
    if result.returncode != 0:
        code = f"status {result.returncode}" if result.returncode > 0 else "a signal"
        detail = next(
            (line.strip() for line in result.stderr.splitlines() if line.strip()), ""
        )
        raise PathError(
            f"{_display(args)} failed with {code}" + (f": {detail}" if detail else "")
        )

    changes = [line for line in result.stdout.rstrip().splitlines() if line.strip()]
    if changes:
        section.add(
            "warn",
            "modules/ has uncommitted changes. If they are not yours, something wrote through a link:",
            details=changes,
        )


def _module_enabled(section: Section, name: str, enabled: list[str]) -> bool:
    if name in enabled:
        return True
    section.add("ok", f"the {name} module is not enabled; nothing to check")
    return False


def _theme(paths: Paths, section: Section) -> None:
    _, enabled, _ = _enabled(paths)
    if not _module_enabled(section, "theme", enabled):
        return
    raw = theme._state_value(paths)
    if raw is theme._MISSING:
        section.add("warn", "no preset applied yet; run othala preset use <name>")
        return
    recorded = theme._object(raw)
    active, applied = (recorded.get(key) for key in ("preset", "applied_at"))
    active = active if isinstance(active, str) else "?"
    applied = applied if isinstance(applied, str) else "?"
    if not modules.valid_name(active) or not _theme_files.exists(
        paths.root, f"presets/{active}/preset.json", required=True
    ):
        section.add(
            "problem",
            f"preset {active} is active but presets/{active} no longer exists; run othala preset use <name>",
        )
        return
    section.add("ok", f"preset {active} applied {applied}")
    try:
        pending = list(
            _theme_rows(TxnFs(paths), enabled, lambda _level, _message: None)
        )
    except (PathError, OSError, ValueError) as error:
        section.add("problem", f"the theme does not render: {error}")
        return
    stale = []
    for row in pending:
        shown = show_path(Path(row.data["path"] or ""), paths.home)
        if row.data["change"] == "create":
            section.add("problem", f"{shown} is missing; run othala theme reapply")
        else:
            stale.append(shown)
    if stale:
        section.add(
            "warn",
            f"{len(stale)} generated file(s) differ from what the theme renders now; run othala theme reapply",
            details=stale,
        )
    if not pending:
        section.add("ok", "every generated file is present and current")


def _assets(paths: Paths, section: Section) -> None:
    if not _module_enabled(section, "theme", _enabled(paths)[1]):
        return
    missing = wrong = 0
    for identifier, meta in resolve.read_manifest(paths).items():
        size = _wallpaper_size(paths, identifier)
        if size is None:
            missing += 1
        elif size != meta["bytes"]:
            wrong += 1
    if wrong:
        section.add(
            "problem",
            f"{wrong} wallpaper(s) are not the size the manifest records; run othala assets verify",
        )
    elif missing:
        section.add(
            "warn", f"{missing} wallpaper(s) are not installed; run othala assets fetch"
        )
    else:
        section.add("ok", "every wallpaper in the manifest is installed")

    if not _which("fc-list"):
        section.add(
            "warn",
            "fontconfig is not installed; cannot tell whether the themes' fonts are available",
        )
        return
    fonts = theme._read_json(paths.root, "assets/fonts.json", required=True)
    filename = _theme_files.shown(paths.root, "assets/fonts.json")
    if fonts is theme._MISSING:
        raise PathError(f"{show_path(Path(filename), paths.home)} is missing")
    fields = {"source", "package", "used_for"}
    if not isinstance(fonts, dict) or any(
        not isinstance(meta, dict)
        or meta.keys() != fields
        or not all(isinstance(value, str) for value in meta.values())
        for meta in fonts.values()
    ):
        raise PathError(
            f"{show_path(Path(filename), paths.home)} is not a font manifest"
        )
    unavailable = []
    for family, meta in fonts.items():
        result = _doctor_host.command("fc-list", "-q", family)
        if result is None or result.returncode != 0:
            unavailable.append(f"font {family} is missing; install {meta['package']}")
    for message in unavailable:
        section.add("warn", message)
    if not unavailable:
        section.add("ok", "every font the themes name is installed")


def _wallpaper_size(paths: Paths, identifier: str) -> int | None:
    package = ".local/share/wallpapers"
    if identifier:
        # The manifest names a location, not necessarily a preset-style identifier.
        package = Loc.parse({"root": "home", "rel": f"{package}/{identifier}"}).rel
    directory = f"{package}/contents/images"
    for name in _theme_files.names(paths.home, directory, required=True):
        with _theme_files._rooted_open(
            paths.home, f"{directory}/{name}", os.O_PATH, "inspecting", required=True
        ) as fd:
            if fd is not None:
                meta = os.fstat(fd)
                if stat.S_ISREG(meta.st_mode):
                    return meta.st_size
    return None


def _plasma(paths: Paths, section: Section) -> None:
    if not _module_enabled(section, "plasma", _enabled(paths)[1]):
        return
    probe = _doctor_host.command("pgrep", "-x", "plasmashell")
    if probe is not None and probe.returncode == 0 and probe.stdout.strip():
        section.add("ok", "a Plasma session is running")
    else:
        section.add(
            "warn",
            "no Plasma session is running; the reload hooks and display commands skip Plasma until one is",
        )


def _state(paths: Paths, section: Section) -> None:
    fs = TxnFs(paths)
    loc = Loc("config", "local.toml")
    shown = fs.show(loc)
    if fs.lstat(loc) is not None:
        section.add("ok", f"machine config at {shown}")
    else:
        section.add("warn", f"no {shown} yet (config repo SPECS.md §9)")
    for journal in JournalStore(paths.state, home=paths.home).pending():
        txn_id = journal["id"]
        section.add(
            "problem",
            f"transaction {txn_id} ({journal['command']}) did not finish; "
            f"run othala txn show {txn_id}, then othala txn rollback {txn_id}",
        )


def run(paths: Paths, *, executable: Path | None = None) -> Report:
    """Collect every section, turning a failed check into a finding."""
    sections = []
    checks: tuple[tuple[str, Callable[[Paths, Section], None]], ...] = (
        ("deps", _deps),
        ("repo", lambda paths, section: _repo(paths, section, executable)),
        ("platform", _doctor_host.platform),
        ("hardware", _doctor_host.hardware),
        ("links", _links),
        ("installer", _installer),
        ("theme", _theme),
        ("assets", _assets),
        ("plasma", _plasma),
        ("system", _doctor_host.system),
        ("boot", _doctor_host.boot),
        ("state", _state),
    )
    for name, check in checks:
        section = Section(name)
        try:
            check(paths, section)
        except (
            PathError,
            OSError,
            ValueError,
            TxnError,
            link.LinkError,
            modules.ModuleError,
            subprocess.SubprocessError,
        ) as error:
            section.add("problem", f"could not check: {error}")
        sections.append(section)
    return Report(sections)


def command(
    paths: Paths,
    *,
    as_json: bool,
    color: str = "auto",
    executable: Path | None = None,
    tee: TextIO | None = None,
) -> int:
    """Write the report to its CLI stream and return the process status."""
    report = run(paths, executable=executable)
    if as_json:
        sys.stdout.write(report.json())
    else:
        env = os.environ
        if color == "auto" and env.get("OTHALA_COLOR") in ("always", "never"):
            color = env["OTHALA_COLOR"]
        forced = (env.get("CLICOLOR_FORCE") or env.get("FORCE_COLOR") or "0") != "0"
        terminal = env.get("TERM") not in (None, "", "dumb") and sys.stderr.isatty()
        use_color = not env.get("NO_COLOR") and (
            color == "always" or (color == "auto" and (forced or terminal))
        )
        locale = env.get("LC_ALL") or env.get("LC_CTYPE") or env.get("LANG") or ""
        utf8 = "utf8" in locale.lower().replace("-", "")
        sys.stderr.write(report.text(color=use_color, utf8=utf8, home=paths.home))
        if tee is not None:
            with suppress(OSError):
                tee.write(report.text())
    return int(report.problems != 0)
