"""Parse and run the source CLI."""

import argparse
import os
import re
import sys
from collections.abc import Sequence
from typing import NoReturn

from . import __version__
from .paths import PathError, Paths, display_path

_COLORS = ("auto", "always", "never")


class _Parser(argparse.ArgumentParser):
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

    own = commands.add_parser("self", help="The othala binary itself.")
    own_commands = own.add_subparsers(required=True, metavar="COMMAND")
    version = own_commands.add_parser("version", help="Print the version.")
    version.set_defaults(command="version")

    help_text = "Print help for the given command."
    help_command = commands.add_parser("help", help=help_text, allow_abbrev=False)
    help_command.add_argument("topic", nargs="*")
    own_help = own_commands.add_parser("help", help=help_text, allow_abbrev=False)
    own_help.add_argument("topic", nargs="*")
    own_help.set_defaults(topic_prefix=["self"])
    for command in (root, cd, own, version):
        _global_options(command)
    return parser


def _fail(message: str, hint: str | None, color: str, *, quiet: bool = False) -> int:
    env = os.environ
    level = env.get("OTHALA_LOG", "").lower()
    if level == "off":
        return 1
    if level in ("warn", "error") or (
        quiet and level not in ("info", "debug", "trace")
    ):
        hint = None

    env_color = env.get("OTHALA_COLOR")
    if color == "auto" and env_color in ("always", "never"):
        color = env_color
    forced = (env.get("CLICOLOR_FORCE") or env.get("FORCE_COLOR") or "0") != "0"
    terminal = env.get("TERM") not in (None, "", "dumb") and sys.stderr.isatty()
    use_color = not env.get("NO_COLOR") and (
        color == "always" or (color == "auto" and (forced or terminal))
    )
    if not use_color:
        print(f"error: {message}", file=sys.stderr)
        if hint:
            print(f"hint: {hint}", file=sys.stderr)
        return 1

    locale = env.get("LC_ALL") or env.get("LC_CTYPE") or env.get("LANG") or ""
    utf8 = "utf8" in locale.lower().replace("-", "")
    mark, arrow = ("✗", "→") if utf8 else ("x", ">")
    message = re.sub(r"(^|[ (=])((?:~|/)[^ ;,)]*)", "\\1\x1b[4m\\2\x1b[24m", message)
    print(f"\x1b[1m\x1b[31m{mark}\x1b[0m {message}", file=sys.stderr)
    if hint:
        hint = re.sub(r"(\()(othala [^ ;,()]+)", "\\1\x1b[36m\\2\x1b[39m", hint)
        print(f"\x1b[2m{arrow}\x1b[0m {hint}", file=sys.stderr)
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args, extras = parser.parse_known_args(argv)
    if extras and not (extras == ["--"] and hasattr(args, "command")):
        parser.error(f"unrecognized arguments: {' '.join(extras)}")
    if hasattr(args, "topic"):
        parser.parse_args([*getattr(args, "topic_prefix", []), *args.topic, "--help"])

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
    elif args.command == "cd":
        return _fail(
            "othala cd changes directory through a zsh function this shell does not have",
            'use cd "$(othala root)"',
            color,
            quiet=getattr(args, "quiet", False),
        )
    return 0
