"""Parse and run the source CLI."""

import argparse
import os
import re
import sys
from collections.abc import Sequence
from functools import partial
from typing import NoReturn

from . import (
    __version__,
    cmd_diff,
    cmd_link,
    cmd_module,
    cmd_selfupdate,
    cmd_theme,
    cmd_txn,
    compat,
    completions,
    doctor,
    modules,
    snapshot,
    theme,
)
from .link import LinkError
from .paths import PathError, Paths, display_path
from .txn import TxnError

_COLORS = ("auto", "always", "never")
_THEME_COMMANDS = {
    "theme": theme.show,
    "preset": theme.list_presets,
    "scheme": theme.list_schemes,
}


class _Parser(argparse.ArgumentParser):
    trailing_command = False
    intermixed = False

    def parse_known_args(self, args=None, namespace=None):
        if self.intermixed:
            return self.parse_known_intermixed_args(args, namespace)
        if not self.trailing_command or args is None:
            return super().parse_known_args(args, namespace)

        # Once the wrapped command starts argparse must not interpret any of it.
        i = 0
        while i < len(args):
            token = args[i]
            option, equals, _ = token.partition("=")
            action = self._option_string_actions.get(option)
            if action is not None:
                i += 2 if action.nargs is None and not equals else 1
            elif (
                token.startswith("-")
                and len(token) > 1
                and all(f"-{flag}" in self._option_string_actions for flag in token[1:])
            ):
                i += 1
            else:
                break
        parsed, extras = super().parse_known_args(args[:i], namespace)
        start = i + 1 if args[i : i + 1] == ["--"] else i
        parsed.wrapped = args[start:]
        return parsed, extras

    def format_usage(self) -> str:
        return super().format_usage().replace("usage: ", "Usage: ", 1)

    def format_help(self) -> str:
        return super().format_help().replace("usage: ", "Usage: ", 1)

    def error(self, message: str) -> NoReturn:
        self.exit(
            2,
            f"error: {message}\n\n{self.format_usage()}\n"
            "For more information, try '--help'.\n",
        )


def _global_options(parser: argparse.ArgumentParser) -> None:
    parser.allow_abbrev = False
    # Unspecified options in a subcommand must not erase earlier global flags.
    unset = argparse.SUPPRESS
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        default=unset,
        help="Describe what would change, change nothing.",
    )
    verbosity = parser.add_mutually_exclusive_group()
    verbosity.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=unset,
        help="Say more; twice for everything.",
    )
    verbosity.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        default=unset,
        help="Only warnings and errors.",
    )
    parser.add_argument(
        "--color",
        choices=_COLORS,
        default=unset,
        help="When to use colour.",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        default=unset,
        help="Answer yes to confirmations.",
    )
    parser.add_argument(
        "--no-input",
        action="store_true",
        default=unset,
        help="Never prompt; take defaults, and refuse what needs a confirmation.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"{parser.prog.replace(' ', '-')} {__version__}",
        help="Print the version.",
    )


def _module_name(value: str) -> str:
    if not modules.valid_name(value):
        raise argparse.ArgumentTypeError(cmd_module.name_error(value))
    return value


def _theme_name(value: str, *, kind: str) -> str:
    try:
        theme._check_name(value, kind)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    return value


def _module_parser(group: _Parser, help_text: str) -> None:
    group.set_defaults(command="module", module_command="list", json=False)
    children = group.add_subparsers(metavar="COMMAND")
    listing = children.add_parser("list", help="Every module by layer.")
    listing.add_argument("--json", action="store_true", help="Print JSON.")
    show = children.add_parser("show", help="What a module holds.")
    show.add_argument("name", type=_module_name, metavar="NAME")
    show.set_defaults(module_command="show")
    for verb, description in (
        ("add", "Enable modules and what they require."),
        ("rm", "Disable modules."),
    ):
        change = children.add_parser(verb, help=description)
        change.intermixed = True
        change.add_argument("names", type=_module_name, nargs="+", metavar="NAMES")
        change.set_defaults(module_command=verb)
        _global_options(change)
    for verb, description in (
        ("start", "Start a module's service."),
        ("stop", "Stop a module's service."),
        ("status", "Show a module's service status."),
        ("enable", "Start a module's service at login."),
        ("disable", "Do not start a module's service at login."),
    ):
        service = children.add_parser(verb, help=description)
        service.add_argument("name", type=_module_name, metavar="NAME")
        service.set_defaults(module_command=verb)
        _global_options(service)
    help_command = children.add_parser("help", help=help_text, allow_abbrev=False)
    help_command.add_argument("topic", nargs="*")
    help_command.set_defaults(topic_prefix=["module"])
    for command in (group, listing, show):
        _global_options(command)


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="othala",
        description="Dotfiles, configuration and themes for Arch + KDE Plasma.",
    )
    _global_options(parser)
    commands = parser.add_subparsers(required=True, metavar="COMMAND")
    root = commands.add_parser("root", help="Print the checkout's path.")
    root.set_defaults(command="root")
    cd = commands.add_parser(
        "cd",
        help='Change directory through zsh; elsewhere, use cd "$(othala root)".',
    )
    cd.set_defaults(command="cd")

    snap = commands.add_parser(
        "snapshot",
        help="Run a command between a snapper pre/post pair; exits with its status.",
        description=(
            "Run a command between a snapper pre/post pair; exits with its status. "
            "After the wrapped command starts, all arguments are passed through."
        ),
    )
    snap.trailing_command = True
    snap.add_argument("wrapped", nargs=argparse.REMAINDER, metavar="COMMAND")
    snap.set_defaults(command="snapshot")

    complete = commands.add_parser("completions", help="Print shell completions.")
    complete.add_argument("shell", choices=completions.SHELLS)
    complete.set_defaults(command="completions")

    doctor_command = commands.add_parser(
        "doctor",
        help="Check the machine against the checkout; change nothing.",
        description=(
            "Check the machine against the checkout; change nothing. Fails on a "
            "problem; warnings do not count."
        ),
    )
    doctor_command.add_argument("--json", action="store_true", help="Print JSON.")
    doctor_command.set_defaults(command="doctor")
    _global_options(doctor_command)

    emit = commands.add_parser(
        "emit", help="Render one emitter against the current look."
    )
    emit.add_argument("app", type=partial(_theme_name, kind="emitter"), metavar="APP")
    emit.add_argument(
        "--stdout",
        action="store_true",
        help="Print what it would write, and write nothing.",
    )
    emit.set_defaults(command="emit")
    _global_options(emit)

    diff = commands.add_parser(
        "diff", help="What othala would change: links and the theme's generated files."
    )
    diff.add_argument("--json", action="store_true", help="Print JSON.")
    diff.set_defaults(command="diff")
    _global_options(diff)

    for name, description in (
        ("link", "Link modules' home/ into $HOME. Default: every enabled module."),
        ("unlink", "Remove modules' links."),
    ):
        linking = commands.add_parser(name, help=description)
        linking.intermixed = True
        linking.add_argument("names", type=_module_name, nargs="*", metavar="PACKAGES")
        linking.set_defaults(command=name, all_enabled=False)
        if name == "unlink":
            linking.add_argument(
                "--all",
                action="store_true",
                dest="all_enabled",
                help="Every enabled module.",
            )
        _global_options(linking)

    own = commands.add_parser("self", help="The othala binary itself.")
    own_commands = own.add_subparsers(required=True, metavar="COMMAND")
    version = own_commands.add_parser("version", help="Print the version.")
    version.set_defaults(command="version")
    update = own_commands.add_parser("update", help="Update the managed checkout.")
    update.add_argument(
        "--check", action="store_true", help="Only check for a newer release."
    )
    update.add_argument(
        "--to", metavar="X.Y.Z", help="Update to this version, even an older one."
    )
    update.add_argument("--json", action="store_true", help="With --check: print JSON.")
    update.set_defaults(command="self_update")

    help_text = "Print help for the given command."
    _module_parser(
        commands.add_parser(
            "module",
            aliases=["mod"],
            help="Modules: what this machine uses (default: list).",
        ),
        help_text,
    )
    help_command = commands.add_parser("help", help=help_text, allow_abbrev=False)
    help_command.add_argument("topic", nargs="*")
    own_help = own_commands.add_parser("help", help=help_text, allow_abbrev=False)
    own_help.add_argument("topic", nargs="*")
    own_help.set_defaults(topic_prefix=["self"])

    transactions = commands.add_parser(
        "txn", help="Transactions: what othala changed, and undoing it."
    )
    txn_commands = transactions.add_subparsers(required=True, metavar="COMMAND")
    txn_list = txn_commands.add_parser(
        "list", help="The latest transactions, newest last."
    )
    txn_list.add_argument("--json", action="store_true", help="Print JSON.")
    txn_show = txn_commands.add_parser("show", help="Every change a transaction made.")
    txn_show.add_argument("id", metavar="ID")
    txn_show.add_argument("--json", action="store_true", help="Print JSON.")
    txn_rollback = txn_commands.add_parser(
        "rollback", help="Undo a transaction: an unfinished one, or the latest."
    )
    txn_rollback.add_argument("id", metavar="ID")
    txn_help = txn_commands.add_parser("help", help=help_text, allow_abbrev=False)
    txn_help.add_argument("topic", nargs="*")
    txn_help.set_defaults(topic_prefix=["txn"])
    for name, command in (
        ("list", txn_list),
        ("show", txn_show),
        ("rollback", txn_rollback),
    ):
        command.set_defaults(command="txn", txn_command=name)
        _global_options(command)
    _global_options(transactions)
    heal = commands.add_parser(
        "heal", help="Roll back every unfinished transaction, without asking."
    )
    heal.set_defaults(command="heal")
    _global_options(heal)
    history = commands.add_parser("history", help="The latest transactions (txn list).")
    history.add_argument("--json", action="store_true", help="Print JSON.")
    history.set_defaults(command="txn", txn_command="list")
    _global_options(history)

    for name, description, default, read_help in (
        (
            "theme",
            "The current look (default: show).",
            "show",
            "The current look, resolved.",
        ),
        (
            "preset",
            "Presets: the looks that ship, and yours saved under a name (default: list).",
            "list",
            "Every preset, shipped and yours; the active one is starred.",
        ),
        (
            "scheme",
            "Colour schemes: the ones that ship, and your copies of them (default: list).",
            "list",
            "Every scheme, shipped and yours; the one in use is starred.",
        ),
    ):
        group = commands.add_parser(name, help=description)
        group.set_defaults(command=name, json=False)
        children = group.add_subparsers(metavar="COMMAND")
        read = children.add_parser(default, help=read_help, description=read_help)
        read.add_argument("--json", action="store_true", help="Print JSON.")
        if name == "preset":
            use = children.add_parser(
                "use",
                help="Apply a preset: a shipped one clears the overrides, one of yours brings back its own.",
            )
            use.add_argument(
                "name", type=partial(_theme_name, kind="preset"), metavar="NAME"
            )
            use.set_defaults(command="preset_use")
            _global_options(use)
        child_help = children.add_parser("help", help=help_text, allow_abbrev=False)
        child_help.add_argument("topic", nargs="*")
        child_help.set_defaults(topic_prefix=[name])
        for command in (group, read):
            _global_options(command)
    for command in (root, cd, snap, complete, own, version, update):
        _global_options(command)
    return parser


def _log(
    mark: str,
    message: str,
    *,
    color: str,
    quiet: bool = False,
    verbose: int = 0,
    scope: str = "",
) -> None:
    env = os.environ
    levels = {"off": 0, "error": 1, "warn": 2, "info": 3, "debug": 4, "trace": 5}
    # Marks that are more than a level: a hint and a plan are info, a revert warns.
    mark_levels = {"hint": "info", "plan": "info", "reverted": "warn", "skip": "debug"}
    default_level = 2 if quiet else 3 + min(verbose, 2)
    if levels[mark_levels.get(mark, mark)] > levels.get(
        env.get("OTHALA_LOG", "").lower(), default_level
    ):
        return

    env_color = env.get("OTHALA_COLOR")
    if color == "auto" and env_color in ("always", "never"):
        color = env_color
    forced = (env.get("CLICOLOR_FORCE") or env.get("FORCE_COLOR") or "0") != "0"
    terminal = env.get("TERM") not in (None, "", "dumb") and sys.stderr.isatty()
    use_color = not env.get("NO_COLOR") and (
        color == "always" or (color == "auto" and (forced or terminal))
    )
    if not use_color:
        print(f"{'info' if mark == 'reverted' else mark}: {message}", file=sys.stderr)
        return

    locale = env.get("LC_ALL") or env.get("LC_CTYPE") or env.get("LANG") or ""
    utf8 = "utf8" in locale.lower().replace("-", "")
    glyph, style = {
        "error": (("✗" if utf8 else "x"), "\x1b[1m\x1b[31m"),
        "warn": ("!", "\x1b[1m\x1b[33m"),
        "info": (("•" if utf8 else "*"), "\x1b[34m"),
        "debug": (("·" if utf8 else "."), "\x1b[2m"),
        "skip": (("·" if utf8 else "."), "\x1b[2m"),
        "hint": (("→" if utf8 else ">"), "\x1b[2m"),
        "plan": (("◌" if utf8 else "o"), "\x1b[2m"),
        "reverted": (("↺" if utf8 else "<"), "\x1b[33m"),
    }[mark]
    if mark == "hint":
        message = re.sub(r"(\()(othala [^ ;,()]+)", "\\1\x1b[36m\\2\x1b[39m", message)
    else:
        message = re.sub(
            r"(^|[ (=])((?:~|/)[^ ;,)]*)", "\\1\x1b[4m\\2\x1b[24m", message
        )
    scope_label = f"\x1b[2m{scope:<10}\x1b[0m" if scope else ""
    print(f"{style}{glyph}\x1b[0m {scope_label}{message}", file=sys.stderr)


def _fail(message: str, hint: str | None, color: str, *, quiet: bool = False) -> int:
    _log("error", message, color=color, quiet=quiet)
    if hint:
        _log("hint", hint, color=color, quiet=quiet)
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _parser()
    args, extras = parser.parse_known_args(argv)
    if extras and not (extras == ["--"] and hasattr(args, "command")):
        parser.error(f"unrecognized arguments: {' '.join(extras)}")
    if hasattr(args, "topic"):
        parser.parse_args([*getattr(args, "topic_prefix", []), *args.topic, "--help"])
    if args.command == "unlink" and args.all_enabled and args.names:
        parser.error("--all cannot be used with module names")
    if args.command == "self_update" and args.json and not args.check:
        parser.error("--json requires --check")

    color = getattr(args, "color", os.environ.get("OTHALA_COLOR", "auto"))
    if color not in _COLORS:
        parser.error(
            f"invalid value {color!r} for --color (choose from auto, always, never)"
        )
    if not hasattr(args, "no_input"):
        no_input = os.environ.get("OTHALA_NO_INPUT", "false")
        if no_input not in ("true", "false"):
            parser.error(
                f"invalid value {no_input!r} for --no-input (choose from true, false)"
            )
        args.no_input = no_input == "true"

    try:
        paths = Paths.from_env()
    except PathError as error:
        return _fail(str(error), error.hint, color)

    if args.command == "root":
        print(display_path(paths.root))
    elif args.command == "version":
        print(f"othala {__version__}")
    elif args.command == "completions":
        sys.stdout.write(completions.render(args.shell, parser))
    elif args.command == "doctor":
        if os.getuid() == 0:
            return _fail(
                "othala does not run as root; it asks for sudo when it needs it",
                "run it as your own user",
                color,
                quiet=getattr(args, "quiet", False),
            )
        return doctor.command(paths, as_json=args.json, color=color)
    elif args.command in _THEME_COMMANDS:
        quiet = getattr(args, "quiet", False)
        if os.getuid() == 0:
            return _fail(
                "othala does not run as root; it asks for sudo when it needs it",
                "run it as your own user",
                color,
                quiet=quiet,
            )
        try:
            compat.require(paths)
            text = _THEME_COMMANDS[args.command](paths, as_json=args.json)
        except PathError as error:
            return _fail(str(error), error.hint, color, quiet=quiet)
        sys.stdout.buffer.write(text.encode())
    elif args.command == "cd":
        return _fail(
            "othala cd changes directory through a zsh function this shell does not have",
            'use cd "$(othala root)"',
            color,
            quiet=getattr(args, "quiet", False),
        )
    elif args.command == "snapshot":
        quiet = getattr(args, "quiet", False)
        log = partial(
            _log,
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
            return _fail(str(error), error.hint, color, quiet=quiet)
        except KeyboardInterrupt:
            return 130
    elif args.command in ("txn", "heal"):
        return _transactions(args, paths, color)
    elif args.command in (
        "module",
        "link",
        "unlink",
        "self_update",
        "emit",
        "preset_use",
        "diff",
    ):
        return _managed(args, paths, color, " ".join(["othala", *argv]))
    return 0


def _managed(args: argparse.Namespace, paths: Paths, color: str, command: str) -> int:
    quiet = getattr(args, "quiet", False)
    if os.getuid() == 0:
        return _fail(
            "othala does not run as root; it asks for sudo when it needs it",
            "run it as your own user",
            color,
            quiet=quiet,
        )
    log = partial(_log, color=color, quiet=quiet, verbose=getattr(args, "verbose", 0))
    options = cmd_txn.Options(
        dry_run=getattr(args, "dry_run", False),
        yes=getattr(args, "yes", False),
        no_input=args.no_input,
        color=color,
        log=log,
    )
    try:
        if args.command != "self_update":
            compat.require(paths)
        with cmd_txn.forward_logs(log):
            if args.command == "emit":
                if args.stdout:
                    sys.stdout.buffer.write(cmd_theme.emit_stdout(paths, args.app))
                else:
                    cmd_theme.emit(paths, args.app, command, options)
                return 0
            if args.command == "preset_use":
                cmd_theme.preset_use(paths, args.name, command, options)
                return 0
            if args.command in ("link", "unlink"):
                cmd_link.run(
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
                    paths, as_json=args.json, color=cmd_txn._colors(color)[0], log=log
                )
            elif args.command == "self_update":
                if not args.check:
                    cmd_selfupdate.update(paths, args.to, options)
                    return 0
                text = cmd_selfupdate.check(paths, args.to, as_json=args.json)
            elif args.module_command == "list":
                text = cmd_module.list_modules(paths, as_json=args.json)
            elif args.module_command == "show":
                text = cmd_module.show_module(paths, args.name)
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
        return _fail(str(error), getattr(error, "hint", None), color, quiet=quiet)
    except KeyboardInterrupt:
        return 130
    return 0


def _transactions(args: argparse.Namespace, paths: Paths, color: str) -> int:
    quiet = getattr(args, "quiet", False)
    if os.getuid() == 0:
        return _fail(
            "othala does not run as root; it asks for sudo when it needs it",
            "run it as your own user",
            color,
            quiet=quiet,
        )
    log = partial(_log, color=color, quiet=quiet, verbose=getattr(args, "verbose", 0))
    options = cmd_txn.Options(
        dry_run=getattr(args, "dry_run", False),
        yes=getattr(args, "yes", False),
        no_input=args.no_input,
        color=color,
        log=log,
    )
    try:
        with cmd_txn.forward_logs(log):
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
        return _fail(str(error), getattr(error, "hint", None), color, quiet=quiet)
    except KeyboardInterrupt:
        return 130
    return 0
