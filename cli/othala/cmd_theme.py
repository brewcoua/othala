"""The theme commands: apply a look, edit it, save it, and render one emitter, with the reloads last."""

import os
from pathlib import PurePath
from typing import Any

from . import _theme_files as files
from . import catalogue, theme_check, theme_edit, txn
from ._theme_files import ThemeError
from ._txn_fs import Loc, TxnFs
from .cmd_txn import Options, mutating
from .paths import Paths, display_path
from .render import MODE, Hook, Rendered, Write, find, render
from .resolve import (
    local_overrides,
    read_local,
    read_state,
    scheme_colors,
    scheme_location,
)
from .theme import _check_name, _named_files, _read_preset, _scheme
from .theme_apply import (
    CARRY,
    OWN,
    PresetPlan,
    Request,
    Wallpaper,
    default_preset,
    plan_apply,
    plan_preset_use,
    wallpaper_override,
)


def _inactive() -> ThemeError:
    return ThemeError(
        "no preset is active, so there is nothing to render",
        "run othala preset use <name>",
    )


def _render_active(paths: Paths, app: str) -> Rendered:
    try:
        _check_name(app, "emitter")
    except ValueError as error:
        raise ThemeError(str(error)) from error

    state = read_state(paths, strict=True)
    if state is None:
        raise _inactive()
    return render(paths, find(paths, app), state)


def emit_stdout(paths: Paths, app: str) -> bytes:
    """Return the active theme's output for one emitter without writing it."""
    rendered = _render_active(paths, app)
    if len(rendered.files) < 2:
        return b"".join(written.content for written in rendered.files)
    return b"\n".join(
        f"==> {display_path(written.path)} <==\n".encode() + written.content
        for written in rendered.files
    )


def _ops(writes: list[Write], hooks: list[Hook]) -> list[dict[str, object]]:
    ops: list[dict[str, object]] = [
        {
            "op": "write_file",
            "loc": write.loc.wire(),
            "content": write.content,
            "mode": write.mode,
        }
        for write in writes
    ]
    ops.extend({"op": "reload", "hook": hook.kind, **dict(hook.args)} for hook in hooks)
    return ops


def _run_ops(
    paths: Paths,
    scope: str,
    command: str,
    ops: list[dict[str, object]],
    options: Options,
) -> None:
    summary = txn.run(
        paths, scope, command, ops, dry_run=options.dry_run, locked=not options.dry_run
    )
    for what in summary.skips:
        options.log("skip", what)
    for what in summary.plan:
        options.log("plan", what)
    if summary.plan:
        options.log(
            "info",
            f"{scope}: {len(summary.plan)} to change, {summary.skipped} already done (dry run)",
        )
    elif summary.id is not None:
        options.log(
            "info",
            f"{scope}: {summary.ok} ok, {summary.skipped} skipped, 0 failed (txn {summary.id})",
        )
    else:
        options.log("debug", f"{scope}: nothing to do")


def _run(
    paths: Paths,
    scope: str,
    command: str,
    writes: list[Write],
    hooks: list[Hook],
    options: Options,
) -> None:
    _run_ops(paths, scope, command, _ops(writes, hooks), options)


def emit(paths: Paths, app: str, command: str, options: Options) -> None:
    if not options.dry_run and not files.exists(paths.state, "theme.json"):
        raise _inactive()
    with mutating(paths, options):
        rendered = _render_active(paths, app)
        # An explicit emit asks for a reload even if the generated files match.
        _run(paths, "emit", command, rendered.files, rendered.hooks, options)
    if not options.dry_run:
        options.log("info", f"emitted {app}")


def _apply_locked(
    paths: Paths, plan: PresetPlan, command: str, options: Options
) -> None:
    for warning in plan.warnings:
        options.log("warn", warning)
    _run(
        paths,
        "theme",
        command,
        [write for write, _ in plan.writes],
        plan.hooks,
        options,
    )
    preset = plan.state["preset"]
    message = (
        f"would apply preset {preset}"
        if options.dry_run
        else f"preset {preset} applied"
    )
    options.log("info", message)


def _apply(paths: Paths, request: Request, command: str, options: Options) -> None:
    with mutating(paths, options):
        _apply_locked(paths, plan_apply(paths, request), command, options)


def preset_use(paths: Paths, name: str, command: str, options: Options) -> None:
    with mutating(paths, options):
        _apply_locked(paths, plan_preset_use(paths, name), command, options)


def reapply(paths: Paths, command: str, options: Options) -> None:
    _apply(paths, Request(default_preset(paths), CARRY), command, options)


def wallpaper(
    paths: Paths,
    path: str | None,
    screen: str | None,
    own: bool,
    command: str,
    options: Options,
) -> None:
    if own:
        _apply(paths, Request(default_preset(paths), OWN), command, options)
        return
    if path is None:
        raise ThemeError("a wallpaper path, or --own")
    # Relative to where the command was run, as the bash took it.
    absolute = str(PurePath(os.getcwd(), path))
    request = Request(default_preset(paths), Wallpaper("force", absolute, screen))
    _apply(paths, request, command, options)


def _current_overrides(paths: Paths) -> dict[str, Any]:
    return local_overrides(read_local(paths))


def set_overrides(
    paths: Paths, pairs: list[str], command: str, options: Options
) -> None:
    overrides = _current_overrides(paths)
    theme_edit.set_overrides(overrides, pairs)
    request = Request(default_preset(paths), CARRY, overrides)
    _apply(paths, request, command, options)


def unset_overrides(
    paths: Paths, keys: list[str], everything: bool, command: str, options: Options
) -> None:
    overrides: dict[str, Any] = {}
    if not everything:
        overrides = _current_overrides(paths)
        theme_edit.unset_overrides(overrides, keys)
    request = Request(default_preset(paths), CARRY, overrides)
    _apply(paths, request, command, options)


def _write_index(paths: Paths, command: str, options: Options) -> None:
    """The catalogue; the caller holds the lock."""
    loc = Loc("state", "themes.json")
    shown = TxnFs(paths).show(loc)
    try:
        index = catalogue.build(paths, _current_overrides(paths))
    except ThemeError as error:
        raise ThemeError(f"could not build {shown}: {error}", error.hint) from error
    _run(paths, "theme", command, [*index.cache, index.file], [], options)
    if not options.dry_run:
        options.log("info", f"wrote {shown}")


def write_index(paths: Paths, command: str, options: Options) -> None:
    with mutating(paths, options):
        _write_index(paths, command, options)


def check(paths: Paths, options: Options) -> None:
    problems = theme_check.check(paths)
    for problem in problems:
        options.log("error", problem)
    if problems:
        raise ThemeError(
            f"{len(problems)} problem(s) in presets, schemes or the wallpaper manifest"
        )
    options.log("info", "schemes, presets and the wallpaper manifest are consistent")


def _is_shipped(paths: Paths, name: str) -> bool:
    return files.exists(paths.root, f"presets/{name}/preset.json", required=True)


def preset_save(paths: Paths, name: str, command: str, options: Options) -> None:
    if _is_shipped(paths, name):
        raise ThemeError(f"{name} is a shipped preset; save under another name")
    relative = f"presets/{name}.toml"
    with mutating(paths, options):
        replaced = files.exists(paths.config, relative)
        text = theme_edit.render_preset(
            default_preset(paths),
            wallpaper_override(paths),
            _split_screens(paths),
            _current_overrides(paths),
        )
        write = Write(
            Loc("config", relative),
            os.path.join(paths.config, relative),
            text.encode(),
            MODE,
        )
        _run(paths, "preset", command, [write], [], options)
        if not options.dry_run:
            options.log("info", f"{'replaced' if replaced else 'saved'} preset {name}")
        _write_index(paths, command, options)


def _split_screens(paths: Paths) -> dict[str, str]:
    """Each monitor's pick under split, from the state as it is now."""
    state = read_state(paths)
    if state is None or state["wallpaper"]["mode"] != "split":
        return {}
    return dict(state["wallpaper"]["screens"])


def _remove(loc: Loc) -> dict[str, object]:
    return {"op": "remove", "loc": loc.wire(), "prune_up_to": None}


def preset_rm(paths: Paths, name: str, command: str, options: Options) -> None:
    if _is_shipped(paths, name):
        raise ThemeError(f"{name} is a shipped preset; it cannot be removed")
    with mutating(paths, options):
        # Read first, so a name that is not a preset fails here.
        _read_preset(paths, name)
        _run_ops(
            paths,
            "preset",
            command,
            [_remove(Loc("config", f"presets/{name}.toml"))],
            options,
        )
        if not options.dry_run:
            options.log("info", f"removed preset {name}")
        _write_index(paths, command, options)


def _scheme_exists(paths: Paths, name: str) -> bool:
    relative = f"schemes/{name}.json"
    return files.exists(paths.root, relative) or files.exists(paths.config, relative)


def _active_scheme(paths: Paths) -> str | None:
    state = read_state(paths)
    return None if state is None else state["scheme"]


def _user_scheme(paths: Paths, name: str) -> dict[str, Any]:
    """One of the user's schemes. A shipped one is read-only, and says so."""
    relative = f"schemes/{name}.json"
    if not files.exists(paths.config, relative):
        if files.exists(paths.root, relative):
            raise ThemeError(
                f"{name} is a shipped scheme; it cannot be changed",
                f"copy it first: othala scheme copy {name} <new>",
            )
        raise ThemeError(f"no scheme named {name}", "try: othala scheme list")
    return _scheme(paths.config, relative, required=False)


def scheme_copy(
    paths: Paths, source: str, new: str, command: str, options: Options
) -> None:
    if _scheme_exists(paths, new):
        raise ThemeError(f"a scheme named {new} exists; copy to another name")
    root, relative = scheme_location(paths, source)
    if not files.exists(root, relative):
        raise ThemeError(f"no scheme named {source}", "try: othala scheme list")
    scheme = dict(_scheme(root, relative, required=root == paths.root))
    scheme["name"] = new
    relative = f"schemes/{new}.json"
    with mutating(paths, options):
        write = Write(
            Loc("config", relative),
            os.path.join(paths.config, relative),
            theme_edit.render_scheme(scheme).encode(),
            MODE,
        )
        _run(paths, "scheme", command, [write], [], options)
        if not options.dry_run:
            options.log("info", f"copied scheme {source} to {new}")
        _write_index(paths, command, options)


def scheme_set(
    paths: Paths, name: str, pairs: list[str], command: str, options: Options
) -> None:
    scheme = _user_scheme(paths, name)
    theme_edit.set_roles(scheme, pairs)
    # The result has to resolve: a role pointing at a key since removed is caught here.
    try:
        scheme_colors(scheme)
    except ThemeError as error:
        raise ThemeError(
            f"scheme {name} would not resolve: {error}", error.hint
        ) from error
    relative = f"schemes/{name}.json"
    with mutating(paths, options):
        write = Write(
            Loc("config", relative),
            os.path.join(paths.config, relative),
            theme_edit.render_scheme(scheme).encode(),
            MODE,
        )
        _run(paths, "scheme", command, [write], [], options)
        if _active_scheme(paths) == name:
            # Applying rebuilds the catalogue, the scheme being newer than it.
            request = Request(default_preset(paths), CARRY)
            _apply_locked(paths, plan_apply(paths, request), command, options)
            return
        _write_index(paths, command, options)


def scheme_rm(paths: Paths, name: str, command: str, options: Options) -> None:
    _user_scheme(paths, name)
    if _active_scheme(paths) == name:
        raise ThemeError(
            f"{name} is the scheme in use",
            "switch first: othala theme set scheme <other>",
        )
    # Shipped presets name shipped schemes only, so the user's are the ones to check.
    users = [
        preset
        for preset in _named_files(paths.config, "presets", ".toml")
        if _read_preset(paths, preset).overrides.get("scheme") == name
    ]
    if users:
        raise ThemeError(
            f"{name} is used by preset {', '.join(users)}",
            "remove those first: othala preset rm <name>",
        )
    with mutating(paths, options):
        _run_ops(
            paths,
            "scheme",
            command,
            [_remove(Loc("config", f"schemes/{name}.json"))],
            options,
        )
        if not options.dry_run:
            options.log("info", f"removed scheme {name}")
        _write_index(paths, command, options)
