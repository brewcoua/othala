"""Emitters (config repo SPECS.md §3.5): the templates each application renders from the theme.

They live in `modules/<layer>/<module>/emit/<app>/`, and a module lists them in
its manifest's `emit`. Emitters only plan: they return the files to write and
the hooks to run; the theme command puts both in its transaction.

Templates are sandboxed Jinja2 set up to behave as the Rust binary's
minijinja: undefined values are errors, so a misspelt role fails the render
instead of writing an empty colour, and nothing is escaped, since every output
is a configuration file. What a template sees:

- the state's fields (`preset`, `name`, `scheme`, `variant`, `wallpaper`,
  `colors`, `shape`, `fonts`), and `c` for `colors`;
- `alpha`: the opacity as two hex digits; `icon_theme`, `gtk_prefer_dark`
  (0/1) and `color_scheme` (prefer-dark/prefer-light), from the variant;
- `paths.generated`, `paths.config_home`, `paths.home`;
- `input.<name>` for each `[[input]]`, `vars` from the output, and `profile`
  for per-profile outputs;
- the `hex` and `rgb` filters, and `header(prefix)`, the three banner lines
  every generated file starts with.
"""

import logging
import math
import os
import re
import stat
import tomllib
from collections.abc import Collection, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from os.path import join
from pathlib import PurePath
from typing import Any, cast

import jinja2
from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from . import _theme_files as files
from . import kconfig, modules
from ._theme_files import ThemeError
from ._txn_fs import Loc
from .kconfig import KconfigError
from .paths import Paths
from .resolve import (
    State,
    alpha_hex,
    is_light,
    read_local,
    tilde,
)
from .theme import _NAME, _invalid_type, _toml_to_json

_LOG = logging.getLogger(__name__)
# Generated files are readable by the applications that load them.
MODE = 0o644
_EACH = ("librewolf-profile", "preset")
_MERGE = ("kconfig",)
_OUTPUT_FIELDS = ("path", "template", "each", "vars", "fallback", "merge")
_INPUT_FIELDS = ("name", "path", "until")
_HOOKS = (
    "tmux",
    "nvim",
    "gsettings",
    "bat-cache",
    "makoctl",
    "signal",
    "kwin-reconfigure",
    "plasma-colorscheme",
    "plasma-wallpaper",
)
_HEX_CHANNEL = re.compile(r"\+?[0-9a-fA-F]{1,2}")


@dataclass(frozen=True)
class Input:
    name: str
    path: str
    until: str | None = None


@dataclass(frozen=True)
class Output:
    path: str
    template: str
    each: str | None = None
    vars: Mapping[str, Any] = field(default_factory=dict)
    fallback: str | None = None
    merge: str | None = None


@dataclass(frozen=True)
class Spec:
    input: tuple[Input, ...] = ()
    output: tuple[Output, ...] = ()
    reload: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = ()


@dataclass(frozen=True)
class Emitter:
    name: str
    module: str
    # Relative to the checkout: `modules/<layer>/<module>/emit/<name>`.
    directory: str
    spec: Spec


@dataclass(frozen=True)
class Write:
    """A file to write: where, what and its mode."""

    loc: Loc
    path: str
    content: bytes
    mode: int


@dataclass(frozen=True)
class Hook:
    """A reload hook with the values it needs filled in from the theme."""

    kind: str
    args: tuple[tuple[str, str], ...] = ()

    def get(self, key: str) -> str:
        return dict(self.args)[key]


@dataclass
class Rendered:
    """An emitter's files, rendered, and the hooks to run once they are written."""

    emitter: str
    files: list[Write] = field(default_factory=list)
    hooks: list[Hook] = field(default_factory=list)


# --- specs -----------------------------------------------------------------


def _relative(base: str, name: str) -> str:
    """`name` under `base`, refusing anything that could leave it."""
    parts = name.split("/")
    if not name or name.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise ThemeError(f"{name!r} is not a path inside {base}")
    return f"{base}/{name}"


def _expect(value: Any, kind: type, what: str) -> Any:
    if not isinstance(value, kind):
        expected = (
            "a string" if kind is str else "a map" if kind is dict else "a sequence"
        )
        raise _invalid_type(value, expected)
    return value


def _fields(table: Mapping[str, Any], allowed: Sequence[str], what: str) -> None:
    for key in table:
        if key not in allowed:
            listed = ", ".join(f"`{f}`" for f in allowed)
            raise ValueError(f"{what}: unknown field `{key}`, expected one of {listed}")


def _optional(table: Mapping[str, Any], key: str, what: str) -> str | None:
    return _expect(table[key], str, f"{what}.{key}") if key in table else None


def _choice(value: str | None, allowed: Sequence[str], what: str) -> str | None:
    if value is not None and value not in allowed:
        listed = ", ".join(f"`{a}`" for a in allowed)
        raise ValueError(f"{what}: unknown variant `{value}`, expected one of {listed}")
    return value


def _parse_spec(text: str) -> Spec:
    document = tomllib.loads(text.removeprefix("﻿"))
    _fields(document, ("input", "output", "reload"), "emit.toml")
    inputs, outputs, reloads = [], [], []
    for item in _expect(document.get("input", []), list, "input"):
        _expect(item, dict, "input")
        _fields(item, _INPUT_FIELDS, "input")
        for key in ("name", "path"):
            if key not in item:
                raise ValueError(f"input: missing field `{key}`")
        inputs.append(
            Input(
                _expect(item["name"], str, "input.name"),
                _expect(item["path"], str, "input.path"),
                _optional(item, "until", "input"),
            )
        )
    for item in _expect(document.get("output", []), list, "output"):
        _expect(item, dict, "output")
        _fields(item, _OUTPUT_FIELDS, "output")
        for key in ("path", "template"):
            if key not in item:
                raise ValueError(f"output: missing field `{key}`")
        extra = _expect(item.get("vars", {}), dict, "output.vars")
        outputs.append(
            Output(
                _expect(item["path"], str, "output.path"),
                _expect(item["template"], str, "output.template"),
                _choice(_optional(item, "each", "output"), _EACH, "output.each"),
                _toml_to_json(extra),
                _optional(item, "fallback", "output"),
                _choice(_optional(item, "merge", "output"), _MERGE, "output.merge"),
            )
        )
    for item in _expect(document.get("reload", []), list, "reload"):
        _expect(item, dict, "reload")
        hook = _choice(_optional(item, "hook", "reload"), _HOOKS, "reload.hook")
        if hook is None:
            raise ValueError("reload: missing field `hook`")
        allowed = ("hook", "process", "signal") if hook == "signal" else ("hook",)
        _fields(item, allowed, "reload")
        values: tuple[tuple[str, str], ...] = ()
        if hook == "signal":
            for key in ("process", "signal"):
                if key not in item:
                    raise ValueError(f"reload: missing field `{key}`")
            values = tuple(
                (k, _expect(item[k], str, f"reload.{k}")) for k in allowed[1:]
            )
        reloads.append((hook, values))
    return Spec(tuple(inputs), tuple(outputs), tuple(reloads))


def _load(paths: Paths, name: str, module: str, directory: str) -> Emitter:
    relative = f"{directory}/emit.toml"
    text = files.read(paths.root, relative)
    shown = files.shown(paths.root, relative)
    if text is None:
        raise ThemeError(f"{tilde(paths, shown)} is missing")
    try:
        spec = _parse_spec(text)
    except (ValueError, RecursionError) as error:
        raise ThemeError(
            f"{tilde(paths, shown)} is not an emitter spec (config repo SPECS.md §3.5): {error}"
        ) from error
    for output in spec.output:
        if output.fallback is None:
            continue
        target = _relative(directory, output.fallback)
        if not files.exists(paths.root, target, required=True):
            raise ThemeError(
                f"emitter {name} names the fallback {output.fallback}, "
                f"but {tilde(paths, files.shown(paths.root, target))} is missing"
            )
    return Emitter(name, module, directory, spec)


def _of_module(paths: Paths, module: modules.Module) -> list[Emitter]:
    base = f"modules/{module.layer}/{module.name}/emit"
    out: list[Emitter] = []
    for entry in files.names(paths.root, base):
        directory = f"{base}/{entry}"
        if not files.exists(paths.root, f"{directory}/emit.toml", required=True):
            continue
        if not modules.valid_name(entry):
            raise ThemeError(
                f"{tilde(paths, files.shown(paths.root, directory))}: invalid emitter name "
                f"{entry!r}: use lowercase letters, digits, '-' and '_', "
                "starting with a letter or digit"
            )
        out.append(_load(paths, entry, module.name, directory))
    listed = sorted(module.emit)
    found = sorted(e.name for e in out)
    if listed != found:
        raise ThemeError(
            f"module {module.name} lists emitters [{' '.join(listed)}] but "
            f"{tilde(paths, files.shown(paths.root, base))} holds [{' '.join(found)}]"
        )
    return out


def _scan(paths: Paths) -> list[Emitter]:
    out: list[Emitter] = []
    for module in modules.load_all(paths):
        for emitter in _of_module(paths, module):
            if (
                previous := next((p for p in out if p.name == emitter.name), None)
            ) is not None:
                raise ThemeError(
                    f"emitter {emitter.name} is in both module {previous.module} "
                    f"and module {emitter.module}"
                )
            out.append(emitter)
    out.sort(key=lambda e: e.name)
    return out


def emitters(paths: Paths, enabled: Collection[str] | None = None) -> list[Emitter]:
    """The emitters of the `enabled` modules (every module's when None), sorted by name."""
    return [e for e in _scan(paths) if enabled is None or e.module in enabled]


def find(paths: Paths, name: str) -> Emitter:
    """One emitter by name, whether or not its module is enabled."""
    found = _scan(paths)
    for emitter in found:
        if emitter.name == name:
            return emitter
    known = " ".join(e.name for e in found)
    raise ThemeError(f"no emitter named {name}", f"emitters: {known}")


# --- the template environment ------------------------------------------------


def _hex(value: str) -> str:
    return str(value).replace("#", "")


def _rgb(value: str) -> str:
    """KDE colour schemes take `r,g,b` in decimal; the input is `#rrggbb`."""
    raw = str(value).encode()
    channels: list[int] = []
    if len(raw) == 7:
        for at in (1, 3, 5):
            try:
                piece = raw[at : at + 2].decode()
            except UnicodeDecodeError:
                break
            if not _HEX_CHANNEL.fullmatch(piece):
                break
            channels.append(int(piece, 16))
    if len(channels) != 3:
        raise jinja2.TemplateRuntimeError(f"{value} is not #rrggbb")
    return ",".join(str(c) for c in channels)


def _round(value: Any, precision: int = 0, method: str = "common") -> Any:
    """minijinja's `round`: an integer stays, a float rounds half away from zero."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise jinja2.TemplateRuntimeError("cannot round value")
    if isinstance(value, int):
        return value
    scale = 10.0**precision
    scaled = value * scale
    rounded = math.copysign(math.floor(abs(scaled) + 0.5), scaled)
    return rounded / scale


def _starting(value: Any, prefix: str) -> bool:
    return isinstance(value, str) and value.startswith(prefix)


def _ending(value: Any, suffix: str) -> bool:
    return isinstance(value, str) and value.endswith(suffix)


class _Sandbox(SandboxedEnvironment):
    """A sandbox where `a.b` and `a["b"]` on a map read the key, never an attribute, as minijinja does."""

    def getattr(self, obj: Any, attribute: str) -> Any:
        if isinstance(obj, Mapping):
            return (
                obj[attribute]
                if attribute in obj
                else self.undefined(obj=obj, name=attribute)
            )
        return super().getattr(obj, attribute)

    def getitem(self, obj: Any, argument: Any) -> Any:
        if isinstance(obj, Mapping):
            return (
                obj[argument]
                if argument in obj
                else self.undefined(obj=obj, name=argument)
            )
        return super().getitem(obj, argument)


def _environment(state: State | None, *, templates: bool) -> SandboxedEnvironment:
    env = _Sandbox(
        undefined=StrictUndefined,
        autoescape=False,
        keep_trailing_newline=templates,
        trim_blocks=templates,
        lstrip_blocks=templates,
    )
    if state is not None:
        cast(dict[str, Any], env.filters).update(hex=_hex, rgb=_rgb, round=_round)
        cast(dict[str, Any], env.tests).update(
            startingwith=_starting, endingwith=_ending
        )

        def header(prefix: str) -> str:
            return (
                f"{prefix} Generated by othala. Do not edit: run othala preset use <name>.\n"
                f"{prefix} preset: {state['name']} ({state['preset']}), scheme: {state['scheme']}\n"
                f"{prefix} written: {state['applied_at']}"
            )

        cast(dict[str, Any], env.globals)["header"] = header
    return env


def _paths_value(paths: Paths) -> dict[str, str]:
    return {
        "generated": paths.generated,
        "config_home": paths.config_home,
        "home": paths.home,
    }


# --- inputs, outputs and where they may go -----------------------------------


def _read_bytes(root: str, relative: str) -> bytes | None:
    with files._rooted_open(root, relative, os.O_RDONLY, "reading") as fd:
        if fd is None:
            return None
        with open(fd, "rb", closefd=False) as source:
            return source.read()


def _read_input(paths: Paths, item: Input) -> str:
    """A checkout file a template reads, cut at its marker."""
    if os.path.isabs(item.path) or ".." in item.path.split("/"):
        raise ThemeError(f"{item.path!r} is not a path inside the checkout")
    text = files.read(paths.root, item.path)
    shown = files.shown(paths.root, item.path)
    if text is None:
        raise ThemeError(f"no input file at {shown}")
    if item.until is None:
        return text
    out: list[str] = []
    for line in _split_inclusive(text):
        if line.removesuffix("\n") == item.until:
            return "".join(out)
        out.append(line)
    raise ThemeError(f"{shown} has no '{item.until}' marker")


def _split_inclusive(text: str) -> list[str]:
    """`str::split_inclusive('\\n')`: only `\\n` ends a line."""
    parts = [f"{p}\n" for p in text.split("\n")]
    parts[-1] = parts[-1].removesuffix("\n")
    return parts if parts[-1] else parts[:-1]


def _is_dir(root: str, relative: str) -> bool:
    with files._rooted_open(
        root, relative, os.O_PATH, "inspecting", required=True
    ) as fd:
        return fd is not None and stat.S_ISDIR(os.fstat(fd).st_mode)


def _roots(paths: Paths) -> list[tuple[str, str]]:
    return [
        ("home", paths.home),
        ("repo", paths.root),
        ("state", paths.state),
        ("cache", paths.cache),
        ("config", paths.config),
        ("data", paths.data),
        ("etc", "/etc"),
    ]


def locate(paths: Paths, path: str) -> tuple[str, str] | None:
    """The most specific root an absolute path falls under, and the path below it."""
    if ".." in PurePath(path).parts:
        return None
    where = PurePath(path)
    best: tuple[str, PurePath] | None = None
    for name, root in _roots(paths):
        base = PurePath(root)
        if where.is_relative_to(base) and (
            best is None or len(base.parts) > len(best[1].parts)
        ):
            best = (name, base)
    if best is None:
        return None
    relative = str(where.relative_to(best[1]))
    return best[0], "" if relative == "." else relative


def _output_loc(paths: Paths, emitter: str, path: str) -> tuple[Loc, str]:
    """Where a rendered path may point: somewhere othala manages for the user, never the checkout or the system."""
    if not os.path.isabs(path):
        raise ThemeError(
            f"emitter {emitter} writes to {path}, which is not an absolute path"
        )
    found = locate(paths, path)
    if found is None:
        raise ThemeError(f"{path} is outside every directory othala manages")
    root, relative = found
    if root in ("repo", "etc"):
        raise ThemeError(
            f"emitter {emitter} writes to {path}, inside the checkout or /etc"
        )
    return Loc(root, relative), path


def _root_path(paths: Paths, root: str) -> str:
    return dict(_roots(paths))[root]


def _librewolf_profiles(paths: Paths) -> list[str]:
    """LibreWolf's profiles that exist, from `~/.librewolf/profiles.ini`.

    A profile deleted by hand leaves its entry behind, and a stale entry must
    not fail a theme switch. Silent when LibreWolf has never run.
    """
    home = join(paths.home, ".librewolf")
    ini = files.read(paths.home, ".librewolf/profiles.ini")
    if ini is None:
        return []
    found: list[str] = []
    path, relative = "", "1"

    def flush() -> None:
        nonlocal path, relative
        if path:
            found.append(path if relative == "0" else join(home, path))
        path, relative = "", "1"

    for line in _rust_lines(ini):
        if line.startswith("["):
            flush()
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key == "Path":
            path = value
        elif key == "IsRelative":
            relative = value
    flush()

    out: list[str] = []
    for candidate in found:
        where = locate(paths, candidate)
        if where is None or where[0] != "home":
            _LOG.warning(
                "skipping the LibreWolf profile %s: it is outside the home directory",
                candidate,
            )
            continue
        if _is_dir(paths.home, where[1]):
            out.append(candidate)
    return out


def _rust_lines(text: str) -> list[str]:
    return kconfig.rust_lines(text)


def shipped_names(paths: Paths) -> list[str]:
    """Every shipped preset, sorted: the directories under `presets/` holding a `preset.json`."""
    out: list[str] = []
    for name in files.names(paths.root, "presets", required=True):
        if not _NAME.fullmatch(name):
            _LOG.debug("skipping presets/%s: not a preset name", name)
            continue
        if files.exists(paths.root, f"presets/{name}/preset.json", required=True):
            out.append(name)
    return out


def _contexts(
    paths: Paths, base: Mapping[str, Any], output: Output
) -> list[dict[str, Any]]:
    """One context per file an output makes."""
    context = {**base, "vars": dict(output.vars)}
    if output.each is None:
        return [context]
    if output.each == "librewolf-profile":
        key, values = "profile", _librewolf_profiles(paths)
    else:
        key, values = "preset", shipped_names(paths)
    return [{**context, key: value} for value in values]


# --- hooks ---------------------------------------------------------------------


def _icon_theme(state: State) -> str:
    return "Papirus-Light" if is_light(state) else "Papirus-Dark"


def _color_scheme(state: State) -> str:
    return "prefer-light" if is_light(state) else "prefer-dark"


def plasma_wallpaper(paths: Paths, state: State) -> str:
    """What `plasma-apply-wallpaperimage` gets.

    The package directory when the wallpaper is an image inside one
    (`<dir>/<id>/contents/images/<file>`), else the image itself, so Plasma
    picks the size; empty when there is no wallpaper.
    """
    image = state["wallpaper"]["path"]
    if not image:
        return ""
    directory = PurePath(paths.home, ".local/share/wallpapers")
    with suppress(ValueError):
        parts = PurePath(image).relative_to(directory).parts
        if len(parts) == 4:
            return str(directory / parts[0])
    return image


def _hook(
    paths: Paths,
    spec: tuple[str, tuple[tuple[str, str], ...]],
    state: State,
    first: str | None,
) -> Hook:
    kind, values = spec
    if kind == "tmux":
        if first is None:
            raise ThemeError("the tmux hook sources an output, and there is none")
        return Hook(kind, (("conf", first),))
    if kind == "gsettings":
        fonts = state["fonts"]
        return Hook(
            kind,
            (
                ("color_scheme", _color_scheme(state)),
                ("icon_theme", _icon_theme(state)),
                ("font", f"{fonts['ui']} {fonts['size']}"),
            ),
        )
    if kind == "plasma-wallpaper":
        return Hook(kind, (("path", plasma_wallpaper(paths, state)),))
    return Hook(kind, values)


def _fallback_hook(
    spec: tuple[str, tuple[tuple[str, str], ...]], first: str | None
) -> Hook | None:
    """The hooks that do not read the theme; the wallpaper and GNOME settings ones wait for one."""
    kind, values = spec
    if kind in ("gsettings", "plasma-wallpaper"):
        return None
    if kind == "tmux":
        return None if first is None else Hook(kind, (("conf", first),))
    return Hook(kind, values)


# --- merging -------------------------------------------------------------------


def _kept(paths: Paths, target: str) -> set[str]:
    """The keys of `target` (a path under its root) listed in local.toml's `[merge.keep]`."""
    merge = read_local(paths).get("merge")
    keep = merge.get("keep") if isinstance(merge, dict) else None
    keys = keep.get(target) if isinstance(keep, dict) else None
    return (
        {k for k in keys or [] if isinstance(k, str)}
        if isinstance(keys, list)
        else set()
    )


def _merged(paths: Paths, loc: Loc, path: str, text: str) -> Write:
    """`text`'s keys set in the file at `loc`, which keeps the keys it has that `text` lacks.

    The file's mode stays, so a merge that changes nothing is already done.
    """
    shown = tilde(paths, path)
    root = _root_path(paths, loc.root)
    with files._rooted_open(root, loc.rel, os.O_PATH, "inspecting", follow=False) as fd:
        meta = None if fd is None else os.fstat(fd)
    if meta is None:
        now, mode = "", MODE
    elif stat.S_ISREG(meta.st_mode):
        now, mode = files.read(root, loc.rel) or "", stat.S_IMODE(meta.st_mode)
    elif stat.S_ISLNK(meta.st_mode):
        raise ThemeError(
            f"{shown} is a link, and the program that owns it would write through it into the checkout",
            "move the link aside (rm it, or copy its content over it) and run the command again",
        )
    else:
        raise ThemeError(f"{shown} is not a file")
    keep = _kept(paths, loc.rel)
    ours = [e for e in kconfig.parse(shown, text) if e.id not in keep]
    try:
        merged = kconfig.merge(shown, now, ours)
    except KconfigError as error:
        raise ThemeError(str(error), error.hint) from error
    return Write(loc, path, merged.encode(), mode)


# --- rendering -------------------------------------------------------------------


def _base_context(paths: Paths, emitter: Emitter, state: State) -> dict[str, Any]:
    context: dict[str, Any] = dict(state)
    context["c"] = state["colors"]
    context["alpha"] = alpha_hex(state)
    context["icon_theme"] = _icon_theme(state)
    context["gtk_prefer_dark"] = int(not is_light(state))
    context["color_scheme"] = _color_scheme(state)
    context["paths"] = _paths_value(paths)
    context["input"] = {i.name: _read_input(paths, i) for i in emitter.spec.input}
    return context


def _first_error(error: Exception) -> str:
    if isinstance(error, jinja2.TemplateSyntaxError):
        return f"syntax error: {error.message} (line {error.lineno})"
    return str(error)


def render(paths: Paths, emitter: Emitter, state: State) -> Rendered:
    """Render every output of `emitter` against `state`. Nothing is written."""
    name = emitter.name
    env = _environment(state, templates=True)
    compiled: dict[str, jinja2.Template] = {}
    for output in emitter.spec.output:
        if output.template in compiled:
            continue
        relative = _relative(emitter.directory, output.template)
        source = files.read(paths.root, relative)
        if source is None:
            raise ThemeError(
                f"{tilde(paths, files.shown(paths.root, relative))} is missing"
            )
        try:
            compiled[output.template] = env.from_string(source)
        except jinja2.TemplateSyntaxError as error:
            raise ThemeError(
                f"emitter {name}: {output.template}: {_first_error(error)}"
            ) from error
    base = _base_context(paths, emitter, state)

    written: list[Write] = []
    for output in emitter.spec.output:
        for context in _contexts(paths, base, output):
            try:
                path = env.from_string(output.path).render(context)
            except jinja2.TemplateError as error:
                raise ThemeError(
                    f"emitter {name}: output path: {_first_error(error)}"
                ) from error
            loc, path = _output_loc(paths, name, path)
            try:
                text = compiled[output.template].render(context)
            except jinja2.TemplateError as error:
                raise ThemeError(
                    f"emitter {name}: render failed for {path}: {_first_error(error)}"
                ) from error
            if output.merge is None:
                written.append(Write(loc, path, text.encode(), MODE))
            else:
                written.append(_merged(paths, loc, path, text))

    first = written[0].path if written else None
    hooks = [_hook(paths, spec, state, first) for spec in emitter.spec.reload]
    return Rendered(name, written, hooks)


def fallbacks(paths: Paths, emitter: Emitter) -> Rendered:
    """The fallback files of `emitter`'s outputs whose path does not exist, and the hooks that need no theme.

    For a machine with none applied. Nothing is written. Paths render against
    `paths`, `vars` and `profile` only: a fallback is static, so a path that
    reads the theme is an error.
    """
    name = emitter.name
    env = _environment(None, templates=False)
    base: dict[str, Any] = {"paths": _paths_value(paths)}

    written: list[Write] = []
    for output in emitter.spec.output:
        if output.fallback is None:
            continue
        relative = _relative(emitter.directory, output.fallback)
        content = _read_bytes(paths.root, relative)
        if content is None:
            raise ThemeError(
                f"{tilde(paths, files.shown(paths.root, relative))} is missing"
            )
        for context in _contexts(paths, base, output):
            try:
                path = env.from_string(output.path).render(context)
            except jinja2.TemplateError as error:
                raise ThemeError(
                    f"emitter {name}: output path: {_first_error(error)}"
                ) from error
            loc, path = _output_loc(paths, name, path)
            if not files.exists(_root_path(paths, loc.root), loc.rel):
                written.append(Write(loc, path, content, MODE))
    first = written[0].path if written else None
    hooks: list[Hook] = []
    if written:
        hooks = [
            h for spec in emitter.spec.reload if (h := _fallback_hook(spec, first))
        ]
    return Rendered(name, written, hooks)
