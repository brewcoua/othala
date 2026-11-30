"""Apply a preset or render one emitter, with the reloads last."""

from . import _theme_files as files
from . import txn
from ._theme_files import ThemeError
from .cmd_txn import Options, mutating
from .paths import Paths, display_path
from .render import Hook, Rendered, Write, find, render
from .resolve import read_state
from .theme import _check_name
from .theme_apply import plan_preset_use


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


def _run(
    paths: Paths,
    scope: str,
    command: str,
    writes: list[Write],
    hooks: list[Hook],
    options: Options,
) -> None:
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


def emit(paths: Paths, app: str, command: str, options: Options) -> None:
    if not options.dry_run and not files.exists(paths.state, "theme.json"):
        raise _inactive()
    with mutating(paths, options):
        rendered = _render_active(paths, app)
        # An explicit emit asks for a reload even if the generated files match.
        _run(paths, "emit", command, rendered.files, rendered.hooks, options)
    if not options.dry_run:
        options.log("info", f"emitted {app}")


def preset_use(paths: Paths, name: str, command: str, options: Options) -> None:
    with mutating(paths, options):
        plan = plan_preset_use(paths, name, for_apply=not options.dry_run)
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
