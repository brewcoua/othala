"""Parse and run the source CLI."""

import argparse
import os
import re
import sys
from collections.abc import Sequence
from functools import partial
from typing import Any, NoReturn

from . import (
    __version__,
    assets,
    cmd_bootstrap,
    cmd_diff,
    cmd_link,
    cmd_module,
    cmd_repo,
    cmd_selfupdate,
    cmd_setup,
    cmd_steps,
    cmd_sync,
    cmd_theme,
    cmd_txn,
    cmd_update,
    cmd_wallpaper,
    compat,
    completions,
    display,
    doctor,
    hardware,
    kde,
    modules,
    snapshot,
    system,
    theme,
)
from ._theme_files import UsageError
from .link import LinkError
from .paths import PathError, Paths, display_path
from .txn import TxnError

_COLORS = ("auto", "always", "never")
_THEME_CHANGES = (
    "theme_reapply",
    "theme_wallpaper",
    "theme_set",
    "theme_unset",
    "theme_index",
    "theme_check",
    "preset_save",
    "preset_use",
    "preset_rm",
    "scheme_copy",
    "scheme_set",
    "scheme_rm",
)
_SYNC_ALIASES = {"pkgs": "pkg", "packages": "pkg"}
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


def _wallpaper_id(value: str) -> str:
    return _theme_name(value, kind="wallpaper")


def _assets_parser(group: _Parser, help_text: str) -> None:
    group.set_defaults(command="assets", assets_command="verify", ids=[])
    children = group.add_subparsers(metavar="COMMAND")
    for verb, description in (
        ("fetch", "Download the wallpapers that are missing (default: every one)."),
        ("verify", "Check the wallpapers against their checksums, and the fonts."),
    ):
        child = children.add_parser(verb, help=description)
        child.intermixed = True
        child.add_argument("ids", type=_wallpaper_id, nargs="*", metavar="IDS")
        child.set_defaults(assets_command=verb)
        _global_options(child)
    prune = children.add_parser(
        "prune", help="Delete wallpapers and thumbnails the manifest no longer lists."
    )
    prune.set_defaults(assets_command="prune")
    _global_options(prune)
    topics = children.add_parser("help", help=help_text, allow_abbrev=False)
    topics.add_argument("topic", nargs="*")
    topics.set_defaults(topic_prefix=["assets"])
    _global_options(group)


def _wallpaper_parser(group: _Parser, help_text: str) -> None:
    group.set_defaults(
        command="wallpaper", wallpaper_command="list", words=[], json=False
    )
    children = group.add_subparsers(metavar="COMMAND")
    listing = children.add_parser(
        "list", help="Every wallpaper on this machine, with its tags."
    )
    listing.intermixed = True
    listing.add_argument("words", nargs="*")
    listing.add_argument("--json", action="store_true", help="Print JSON.")
    add = children.add_parser(
        "add",
        help="Download an image, record it in assets/wallpapers.json and install it.",
    )
    add.add_argument("url")
    add.add_argument("--id", type=_wallpaper_id, help="The id to record it under.")
    remove = children.add_parser(
        "rm",
        aliases=["remove"],
        help="Remove wallpapers from assets/wallpapers.json and from this machine.",
    )
    remove.add_argument("ids", type=_wallpaper_id, nargs="+", metavar="IDS")
    tag = children.add_parser(
        "tag",
        help="Fetch wallhaven's tags for wallpapers (default: every wallhaven one).",
    )
    tag.add_argument("ids", type=_wallpaper_id, nargs="*", metavar="IDS")
    for verb, child in (("list", listing), ("add", add), ("rm", remove), ("tag", tag)):
        child.set_defaults(wallpaper_command=verb)
        child.intermixed = True
        _global_options(child)
    topics = children.add_parser("help", help=help_text, allow_abbrev=False)
    topics.add_argument("topic", nargs="*")
    topics.set_defaults(topic_prefix=["wallpaper"])
    _global_options(group)


def _module_parser(group: _Parser, help_text: str) -> None:
    group.set_defaults(command="module", module_command="list", json=False)
    children = group.add_subparsers(metavar="COMMAND")
    listing = children.add_parser("list", help="Show modules as a dependency tree.")
    listing.add_argument("--json", action="store_true", help="Print JSON.")
    show = children.add_parser("show", help="What a module holds.")
    show.add_argument("name", type=_module_name, metavar="NAME")
    show.set_defaults(module_command="show")
    for verb, description in (
        ("add", "Enable modules and what they require."),
        ("rm", "Disable modules and the modules that require them."),
    ):
        change = children.add_parser(verb, help=description)
        change.intermixed = True
        change.add_argument("names", type=_module_name, nargs="*", metavar="NAMES")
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


def _theme_children(group: str, children: Any) -> None:
    """The commands that change the look, after the read one, in the order `--help` lists them."""

    def add(command: str, name: str, help_text: str) -> argparse.ArgumentParser:
        child = children.add_parser(name, help=help_text)
        child.set_defaults(command=f"{group}_{command}")
        _global_options(child)
        return child

    def named(kind: str, **options: Any) -> dict[str, Any]:
        return {"type": partial(_theme_name, kind=kind), **options}

    if group == "theme":
        add(
            "reapply",
            "reapply",
            "Apply the current look again, keeping a wallpaper set with `theme wallpaper`.",
        )
        wallpaper = add(
            "wallpaper",
            "wallpaper",
            "Apply the current look with another wallpaper, or with `--own` the preset's own again.",
        )
        wallpaper.add_argument("path", nargs="?")
        wallpaper.add_argument(
            "--screen",
            metavar="MONITOR",
            help="Only on this monitor, when the wallpaper mode is split.",
        )
        wallpaper.add_argument(
            "--own",
            action="store_true",
            help="Drop the wallpaper set by hand for the base preset's own; the overrides stay.",
        )
        override = add(
            "set",
            "set",
            "Set overrides in local.toml, then reapply: `theme set shape.radius 4`.",
        )
        override.add_argument("pairs", nargs="+", metavar="KEY VALUE")
        unset = add("unset", "unset", "Remove overrides from local.toml, then reapply.")
        unset.add_argument("keys", nargs="*")
        unset.add_argument("--all", action="store_true", help="Every override.")
        add("index", "index", "Rebuild the catalogue, themes.json.")
        add(
            "check",
            "check",
            "Check that presets, schemes and the wallpaper manifest agree.",
        )
    elif group == "preset":
        add(
            "save",
            "save",
            "Save the base preset, the overrides and the wallpapers as they are now.",
        ).add_argument("name", **named("preset", metavar="NAME"))
        add(
            "use",
            "use",
            "Apply a preset: a shipped one clears the overrides, one of yours brings back its own.",
        ).add_argument("name", **named("preset", metavar="NAME"))
        add("rm", "rm", "Delete one of your presets.").add_argument(
            "name", **named("preset", metavar="NAME")
        )
    else:
        copy = add(
            "copy",
            "copy",
            "Copy a scheme, shipped or yours, to a new name of yours.",
        )
        copy.add_argument("source", **named("scheme", metavar="SRC"))
        copy.add_argument("new", **named("scheme", metavar="NEW"))
        role = add(
            "set",
            "set",
            "Point roles of one of your schemes at a palette key or a #rrggbb, and apply it if it is the one in use: `scheme set mine primary '#ff0066'`.",
        )
        role.add_argument("name", **named("scheme", metavar="NAME"))
        role.add_argument("pairs", nargs="+", metavar="ROLE VALUE")
        add(
            "rm", "rm", "Delete one of your schemes. Refuses the one in use."
        ).add_argument("name", **named("scheme", metavar="NAME"))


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

    sync = commands.add_parser(
        "sync",
        help="Install what the modules declare, and the editor and tmux plugins.",
    )
    sync.intermixed = True
    sync.add_argument(
        "target",
        metavar="TARGET",
        nargs="?",
        type=lambda v: _SYNC_ALIASES.get(v, v),
        choices=("pkg", "plugins", "all"),
        default="all",
        help="Packages, plugins or both.",
    )
    sync.add_argument(
        "modules",
        metavar="MODULES",
        type=_module_name,
        nargs="*",
        help="With pkg: only these modules and what they require. Default: every enabled module.",
    )
    sync.set_defaults(command="sync")
    _global_options(sync)

    own = commands.add_parser("self", help="The othala CLI and managed checkout.")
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
    for name, order, description in (
        ("bootstrap", cmd_bootstrap.ORDER, "Provision Arch before setup."),
        ("setup", cmd_setup.ORDER, "Choose modules and set up the desktop."),
    ):
        workflow = commands.add_parser(name, help=description)
        selection = workflow.add_mutually_exclusive_group()
        selection.add_argument(
            "--from", dest="start", choices=order, help="Run from this step on."
        )
        selection.add_argument("--only", choices=order, help="Run only this step.")
        if name == "setup":
            workflow.add_argument(
                "--modules",
                metavar="NAME,…",
                type=lambda v: [_module_name(n) for n in v.split(",")],
                action="extend",
                default=[],
            )
            workflow.add_argument(
                "--preset",
                type=partial(_theme_name, kind="preset"),
                default=os.environ.get("OTHALA_PRESET"),
            )
        workflow.set_defaults(command=name)
        _global_options(workflow)
    maintenance = commands.add_parser("update", help="Run the maintenance loop.")
    maintenance.set_defaults(command="update")
    _global_options(maintenance)

    repo = commands.add_parser("repo", help="Inspect or update the checkout.")
    repo_commands = repo.add_subparsers(required=True, metavar="COMMAND")
    for name, description in (
        ("pull", "Fetch and fast-forward the managed checkout."),
        ("status", "HEAD, its upstream, uncommitted changes and compatibility."),
    ):
        child = repo_commands.add_parser(name, help=description)
        child.set_defaults(command=f"repo_{name}")
        _global_options(child)
    repo_help = repo_commands.add_parser("help", help=help_text, allow_abbrev=False)
    repo_help.add_argument("topic", nargs="*")
    repo_help.set_defaults(topic_prefix=["repo"])
    _global_options(repo)

    _assets_parser(
        commands.add_parser("assets", help="Wallpapers and fonts (default: verify)."),
        help_text,
    )
    _wallpaper_parser(
        commands.add_parser(
            "wallpaper",
            help="Wallpapers: add one from a URL, remove one, search them (default: list).",
        ),
        help_text,
    )
    for name, description in (
        (
            "system",
            "Copy the root-owned files under system/ into /etc and enable the system units.",
        ),
        ("hardware", "Detect this machine's CPU and GPU, and install what they need."),
    ):
        platform = commands.add_parser(name, help=description)
        platform.set_defaults(command=name)
        _global_options(platform)
    for name, description, verb, verb_help, argument in (
        (
            "display",
            "Monitors: keep the layout Plasma is running now.",
            "primary",
            "Make one output the primary: under `split`, the wallpaper colours come from it.",
            "output",
        ),
        (
            "kde",
            "Plasma settings: what System Settings changed in the files othala merges.",
            "capture",
            "Print, as a fragment to paste, the keys of the merged rc files that differ.",
            None,
        ),
    ):
        group = commands.add_parser(name, help=description)
        children = group.add_subparsers(required=True, metavar="COMMAND")
        child = children.add_parser(verb, help=verb_help)
        if argument:
            child.add_argument(argument)
        child.set_defaults(command=f"{name}_{verb}")
        topics = children.add_parser("help", help=help_text, allow_abbrev=False)
        topics.add_argument("topic", nargs="*")
        topics.set_defaults(topic_prefix=[name])
        _global_options(child)
        _global_options(group)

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
        _theme_children(name, children)
        child_help = children.add_parser("help", help=help_text, allow_abbrev=False)
        child_help.add_argument("topic", nargs="*")
        child_help.set_defaults(topic_prefix=[name])
        for command in (group, read):
            _global_options(command)
    for command in (root, cd, snap, complete, own, version, update):
        _global_options(command)
    return parser


# Rust's src/ui/highlight.rs, in the same order; a rule that starts with `^` applies once.
_HIGHLIGHTS = tuple(
    (re.compile(pattern), replacement)
    for pattern, replacement in (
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
)


def _highlight(message: str) -> str:
    home = os.environ.get("HOME", "")
    if len(home) > 1:
        message = message.replace(f"{home}/", "~/")
    for pattern, replacement in _HIGHLIGHTS:
        message = pattern.sub(
            replacement, message, count=int(pattern.pattern[0] == "^")
        )
    return message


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
    mark_levels = {
        "hint": "info",
        "plan": "info",
        "reverted": "warn",
        "skip": "debug",
        "ok": "info",
        "irreversible": "info",
        "unverified": "warn",
        "failed": "error",
        "blocked": "error",
        "revert-failed": "error",
    }
    plain_marks = {
        "reverted": "info",
        "irreversible": "ok",
        "unverified": "warn",
        "failed": "error",
        "blocked": "error",
        "revert-failed": "error",
    }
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
    plain = f"{plain_marks.get(mark, mark)}: {message}"
    cmd_steps.tee(scope, plain)
    if not use_color:
        print(plain, file=sys.stderr)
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
        "ok": (("✓" if utf8 else "+"), "\x1b[32m"),
        "irreversible": (("⊘" if utf8 else "#"), "\x1b[35m"),
        "unverified": ("~", "\x1b[1m\x1b[33m"),
        "failed": (("✗" if utf8 else "x"), "\x1b[1m\x1b[31m"),
        "blocked": (("✗" if utf8 else "x"), "\x1b[1m\x1b[31m"),
        "revert-failed": (("‼" if utf8 else "!!"), "\x1b[1m\x1b[5m\x1b[31m"),
    }[mark]
    message = _highlight(message)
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
    if args.command == "theme_wallpaper":
        if args.own and (args.path is not None or args.screen is not None):
            parser.error(
                "the argument '--own' cannot be used with a path or '--screen'"
            )
        if not args.own and args.path is None:
            parser.error("the following required arguments were not provided: <PATH>")
    if args.command == "scheme_set" and len(args.pairs) < 2:
        parser.error(
            f"2 values required by '<ROLE VALUE> <ROLE VALUE>...'; only {len(args.pairs)} was provided"
        )
    if args.command == "theme_unset":
        if args.all and args.keys:
            parser.error("the argument '--all' cannot be used with keys")
        if not args.all and not args.keys:
            parser.error(
                "the following required arguments were not provided: <KEYS>..."
            )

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
        "sync",
        "self_update",
        "repo_pull",
        "repo_status",
        "bootstrap",
        "setup",
        "update",
        "emit",
        "diff",
        "assets",
        "wallpaper",
        "system",
        "hardware",
        "display_primary",
        "kde_capture",
        *_THEME_CHANGES,
    ):
        return _managed(args, paths, color, " ".join(["othala", *argv]))
    return 0


def _theme_change(
    args: argparse.Namespace, paths: Paths, command: str, options: cmd_txn.Options
) -> None:
    match args.command:
        case "theme_reapply":
            cmd_theme.reapply(paths, command, options)
        case "theme_wallpaper":
            cmd_theme.wallpaper(
                paths, args.path, args.screen, args.own, command, options
            )
        case "theme_set":
            cmd_theme.set_overrides(paths, args.pairs, command, options)
        case "theme_unset":
            cmd_theme.unset_overrides(paths, args.keys, args.all, command, options)
        case "theme_index":
            cmd_theme.write_index(paths, command, options)
        case "theme_check":
            cmd_theme.check(paths, options)
        case "preset_save":
            cmd_theme.preset_save(paths, args.name, command, options)
        case "preset_use":
            cmd_theme.preset_use(paths, args.name, command, options)
        case "preset_rm":
            cmd_theme.preset_rm(paths, args.name, command, options)
        case "scheme_copy":
            cmd_theme.scheme_copy(paths, args.source, args.new, command, options)
        case "scheme_set":
            cmd_theme.scheme_set(paths, args.name, args.pairs, command, options)
        case "scheme_rm":
            cmd_theme.scheme_rm(paths, args.name, command, options)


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
        with cmd_txn.forward_logs(log):
            if args.command == "repo_status":
                return cmd_repo.status(paths)
            if args.command == "repo_pull":
                with cmd_txn.mutating(paths, options):
                    cmd_repo.pull(paths, command, options)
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
                    names=args.modules,
                    preset=args.preset,
                    start=args.start,
                    only=args.only,
                )
                return 0
            if args.command == "update":
                return cmd_update.run(paths, command, options)
            if args.command == "display_primary":
                return display.primary(paths, args.output, command, options)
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
                            paths, args.words, command, options, as_json=args.json
                        )
                    case "add":
                        return cmd_wallpaper.add(
                            paths, args.url, args.id, command, options
                        )
                    case "rm":
                        return cmd_wallpaper.rm(paths, args.ids, command, options)
                    case _:
                        return cmd_wallpaper.tag(paths, args.ids, command, options)
            if args.command == "emit":
                if args.stdout:
                    sys.stdout.buffer.write(cmd_theme.emit_stdout(paths, args.app))
                else:
                    cmd_theme.emit(paths, args.app, command, options)
                return 0
            if args.command in _THEME_CHANGES:
                _theme_change(args, paths, command, options)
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
        code = _fail(str(error), getattr(error, "hint", None), color, quiet=quiet)
        return 2 if isinstance(error, UsageError) else code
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
