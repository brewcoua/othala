"""The transaction ops that give modules their emitter outputs."""

from collections.abc import Collection, Iterable

from . import render
from .paths import Paths
from .resolve import State


def write_op(write: render.Write) -> dict[str, object]:
    return {
        "op": "write_file",
        "loc": write.loc.wire(),
        "content": write.content,
        "mode": write.mode,
    }


def _ops(rendered: Iterable[render.Rendered]) -> list[dict[str, object]]:
    ops: list[dict[str, object]] = []
    hooks: list[render.Hook] = []
    for item in rendered:
        ops.extend(write_op(write) for write in item.files)
        hooks.extend(hook for hook in item.hooks if hook not in hooks)
    ops.extend({"op": "reload", "hook": hook.kind, **dict(hook.args)} for hook in hooks)
    return ops


def fallback_ops(paths: Paths, modules: Collection[str]) -> list[dict[str, object]]:
    """The fallback files of `modules` where an output is missing, then the reload hooks."""
    return _ops(
        render.fallbacks(paths, emitter) for emitter in render.emitters(paths, modules)
    )


def render_ops(
    paths: Paths, state: State, emitters: Iterable[render.Emitter]
) -> list[dict[str, object]]:
    """The files `emitters` render against `state`, then the reload hooks."""
    return _ops(render.render(paths, emitter, state) for emitter in emitters)
