"""Parse and run the source CLI."""

import argparse
import os
import sys
from collections.abc import Sequence
from functools import partial

import click
from click.core import ParameterSource

from .. import __version__, compat, repo, snapshot
from ..assets import store as assets
from ..commands import diff as cmd_diff
from ..commands import module as cmd_module
from ..commands import repo as cmd_repo
from ..commands import selfupdate as cmd_selfupdate
from ..commands import sync as cmd_sync
from ..commands import txn as cmd_txn
from ..commands import wallpaper as cmd_wallpaper
from ..context import Options, mutating
from ..doctor import report as doctor
from ..errors import UsageError
from ..kde import capture as kde
from ..kde import display
from ..link import apply as link_apply
from ..link.plan import LinkError
from ..machine import hardware, system
from ..modules import catalog as modules
from ..paths import PathError, Paths, display_path
from ..txn.engine import TxnError
from ..ui import log as ui_log
from ..ui.caps import Caps
from ..workflow import bootstrap as cmd_bootstrap
from ..workflow import setup as cmd_setup
from ..workflow import update as cmd_update
from . import app, completions, render
from .base import (
    COLORS,
    GLOBALS,
    Command,
    Group,
    HelpCommand,
    MissingCommand,
    Usage,
    invalid,
)

APP = app.build()


def _color(argv: Sequence[str]) -> str:
    """The `--color` on the command line, for help and parse errors before it is parsed."""
    color = "auto"
    for i, word in enumerate(argv):
        if word == "--":
            break
        value = word.removeprefix("--color=") if word.startswith("--color=") else None
        if word == "--color" and i + 1 < len(argv):
            value = argv[i + 1]
        if value in COLORS:
            color = value
    return color


def _parse(argv: list[str]) -> tuple[argparse.Namespace, click.Context]:
    """Each level parses its own options; the deepest one given wins."""
    # Click consumes the list it parses; dispatch still needs argv whole.
    ctx = APP.make_context("othala", list(argv), obj=_color(argv))
    contexts = [ctx]
    while isinstance(group := ctx.command, Group):
        if ctx.args:
            word, rest = ctx.args[0], ctx.args[1:]
        elif group.default:
            word, rest = group.default, []
        else:
            raise MissingCommand("", ctx)
        command = group.resolve(ctx, word)
        ctx = command.make_context(command.name, rest, parent=ctx)
        contexts.append(ctx)
    if isinstance(ctx.command, HelpCommand):
        topic = APP.make_context("othala", [], obj=ctx.obj)
        for word in [*ctx.command.prefix, *ctx.params["topic"]]:
            if not isinstance(topic.command, Group):
                assert isinstance(topic.command, Command)
                raise topic.command.unexpected(topic, word)
            command = topic.command.resolve(topic, word)
            topic = click.Context(command, topic, command.name)
        render.show_help(topic)
        raise click.exceptions.Exit(0)
    values = {
        name: list(value) if isinstance(value, tuple) else value
        for name, value in ctx.params.items()
        if name not in GLOBALS
    }
    for level in contexts:
        for name in GLOBALS:
            if level.get_parameter_source(name) is ParameterSource.COMMANDLINE:
                values[name] = level.params[name]
    assert isinstance(ctx.command, Command)
    return argparse.Namespace(**ctx.command.defaults, **values), ctx


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        args, ctx = _parse(argv)
    except click.exceptions.Exit as done:
        return done.exit_code
    except MissingCommand as error:
        assert error.ctx is not None
        render.show_help(error.ctx, sys.stderr)
        return 2
    except Usage as error:
        sys.stderr.write(render.error(error, Caps.detect(_color(argv))))
        return 2

    color = getattr(args, "color", os.environ.get("OTHALA_COLOR", "auto"))
    no_input = os.environ.get("OTHALA_NO_INPUT", "false")
    for name, value, values in (
        ("color", color, COLORS),
        (
            "no_input",
            "true" if hasattr(args, "no_input") else no_input,
            ("true", "false"),
        ),
    ):
        if value not in values:
            assert isinstance(ctx.command, Command)
            error = invalid(ctx, ctx.command.param(name), value, values=values)
            sys.stderr.write(render.error(error, Caps.detect()))
            return 2
    if not hasattr(args, "no_input"):
        args.no_input = no_input == "true"

    try:
        paths = Paths.from_env()
    except PathError as error:
        return ui_log.fail(str(error), error.hint, color)

    if args.command == "root":
        print(display_path(paths.root))
    elif args.command == "version":
        print(f"othala {__version__}")
    elif args.command == "completions":
        sys.stdout.write(completions.render(args.shell, APP))
    elif args.command == "doctor":
        if os.getuid() == 0:
            return ui_log.fail(
                "othala does not run as root; it asks for sudo when it needs it",
                "run it as your own user",
                color,
                quiet=getattr(args, "quiet", False),
            )
        return doctor.command(paths, as_json=args.json, caps=Caps.detect(color))
    elif args.command == "cd":
        return ui_log.fail(
            "othala cd changes directory through a zsh function this shell does not have",
            'use cd "$(othala root)"',
            color,
            quiet=getattr(args, "quiet", False),
        )
    elif args.command == "snapshot":
        quiet = getattr(args, "quiet", False)
        log = partial(
            ui_log.log,
            color=color,
            quiet=quiet,
            verbose=getattr(args, "verbose", 0),
            scope="snapshot",
        )
        try:
            return snapshot.run(
                args.wrapped, dry_run=getattr(args, "dry_run", False), log=log
            )
        except snapshot.SnapshotError as error:
            return ui_log.fail(str(error), error.hint, color, quiet=quiet)
        except KeyboardInterrupt:
            return 130
    elif args.command in ("txn", "heal"):
        return _transactions(args, paths, color)
    elif args.command in (
        "module",
        "link",
        "unlink",
        "sync",
        "self_update",
        "repo_pull",
        "repo_status",
        "bootstrap",
        "setup",
        "update",
        "diff",
        "assets",
        "wallpaper",
        "system",
        "hardware",
        "display_primary",
        "kde_capture",
    ):
        return _managed(args, paths, color, " ".join(["othala", *argv]))
    return 0


def _managed(args: argparse.Namespace, paths: Paths, color: str, command: str) -> int:
    quiet = getattr(args, "quiet", False)
    if os.getuid() == 0:
        return ui_log.fail(
            "othala does not run as root; it asks for sudo when it needs it",
            "run it as your own user",
            color,
            quiet=quiet,
        )
    log = partial(
        ui_log.log, color=color, quiet=quiet, verbose=getattr(args, "verbose", 0)
    )
    options = Options(
        dry_run=getattr(args, "dry_run", False),
        yes=getattr(args, "yes", False),
        no_input=args.no_input,
        caps=Caps.detect(color),
        log=log,
    )
    try:
        with ui_log.forward_logs(log):
            if args.command == "repo_status":
                return cmd_repo.status(paths, caps=options.caps.stdout())
            if args.command == "repo_pull":
                with mutating(paths, options):
                    repo.pull(paths, command, options)
                return 0
            if args.command == "bootstrap":
                cmd_bootstrap.run(
                    paths, command, options, start=args.start, only=args.only
                )
                return 0
            if args.command == "setup":
                cmd_setup.run(
                    paths,
                    command,
                    options,
                    names=[n for part in args.modules for n in part.split(",")],
                    start=args.start,
                    only=args.only,
                )
                return 0
            if args.command == "update":
                return cmd_update.run(paths, command, options)
            if args.command == "display_primary":
                return display.primary(args.output, options)
            if args.command != "self_update":
                compat.require(paths)
            if args.command == "sync":
                cmd_sync.run(paths, args.target, args.modules, command, options)
                return 0
            if args.command == "hardware":
                return hardware.run(paths, command, options)
            if args.command == "system":
                return system.run(paths, command, options)
            if args.command == "kde_capture":
                sys.stdout.buffer.write(kde.capture(paths).encode())
                return 0
            if args.command == "assets":
                match args.assets_command:
                    case "fetch":
                        return assets.fetch(paths, args.ids, command, options)
                    case "verify":
                        return assets.verify(paths, args.ids, options)
                    case _:
                        return assets.prune(paths, command, options)
            if args.command == "wallpaper":
                match args.wallpaper_command:
                    case "list":
                        return cmd_wallpaper.listing(
                            paths,
                            args.words,
                            as_json=args.json,
                            caps=options.caps.stdout(),
                        )
                    case "add":
                        return cmd_wallpaper.add(
                            paths, args.url, args.id, command, options
                        )
                    case "rm":
                        return cmd_wallpaper.rm(paths, args.ids, command, options)
                    case _:
                        return cmd_wallpaper.tag(paths, args.ids, command, options)
            if args.command in ("link", "unlink"):
                link_apply.run(
                    paths,
                    args.names,
                    command,
                    options,
                    unlink=args.command == "unlink",
                    all_enabled=args.all_enabled,
                )
                return 0
            if args.command == "diff":
                text = cmd_diff.run(
                    paths,
                    as_json=args.json,
                    color=Caps.detect(color).stdout().color,
                    log=log,
                )
            elif args.command == "self_update":
                if not args.check:
                    cmd_selfupdate.update(paths, args.to, options)
                    return 0
                text = cmd_selfupdate.check(
                    paths, args.to, as_json=args.json, caps=options.caps.stdout()
                )
            elif args.module_command == "list":
                text = cmd_module.list_modules(
                    paths, as_json=args.json, caps=options.caps.stdout()
                )
            elif args.module_command == "show":
                text = cmd_module.show_module(
                    paths, args.name, caps=options.caps.stdout()
                )
            elif args.module_command in ("add", "rm"):
                cmd_module.change(
                    paths,
                    args.names,
                    command,
                    options,
                    add=args.module_command == "add",
                )
                return 0
            else:
                return cmd_module.service(
                    paths, args.name, args.module_command, options
                )
        sys.stdout.buffer.write(text.encode())
    except (OSError, PathError, TxnError, modules.ModuleError, LinkError) as error:
        code = ui_log.fail(str(error), getattr(error, "hint", None), color, quiet=quiet)
        return 2 if isinstance(error, UsageError) else code
    except KeyboardInterrupt:
        return 130
    return 0


def _transactions(args: argparse.Namespace, paths: Paths, color: str) -> int:
    quiet = getattr(args, "quiet", False)
    if os.getuid() == 0:
        return ui_log.fail(
            "othala does not run as root; it asks for sudo when it needs it",
            "run it as your own user",
            color,
            quiet=quiet,
        )
    log = partial(
        ui_log.log, color=color, quiet=quiet, verbose=getattr(args, "verbose", 0)
    )
    options = Options(
        dry_run=getattr(args, "dry_run", False),
        yes=getattr(args, "yes", False),
        no_input=args.no_input,
        caps=Caps.detect(color),
        log=log,
    )
    try:
        with ui_log.forward_logs(log):
            if args.command == "heal":
                return cmd_txn.heal(paths, options)
            if args.txn_command == "rollback":
                return cmd_txn.undo(paths, args.id, options)
            if args.txn_command == "show":
                text = cmd_txn.show_transaction(
                    paths, args.id, as_json=args.json, color=color
                )
            else:
                text = cmd_txn.list_transactions(paths, as_json=args.json, color=color)
                if not text:
                    log("info", "no transactions yet")
        sys.stdout.buffer.write(text.encode())
    except (OSError, TxnError) as error:
        return ui_log.fail(str(error), getattr(error, "hint", None), color, quiet=quiet)
    except KeyboardInterrupt:
        return 130
    return 0
