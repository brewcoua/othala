"""The command tree: every path, option and argument, in the order help and completions list them."""

import click

from ..modules import catalog as modules
from ..modules import selection
from ..sysio import jsondoc as theme
from ..workflow import bootstrap, setup
from . import completions
from .base import (
    Argument,
    Checked,
    Choice,
    Command,
    Group,
    HelpCommand,
    TrailingCommand,
)


def _module_name(value: str) -> str | None:
    return None if modules.valid_name(value) else selection.name_error(value)


def _wallpaper_id(value: str) -> str | None:
    try:
        theme._check_name(value, "wallpaper")
    except ValueError as error:
        return str(error)
    return None


def _module_names(value: str) -> str | None:
    return next(filter(None, map(_module_name, value.split(","))), None)


MODULE = Checked(_module_name)
MODULES = Checked(_module_names)
WALLPAPER = Checked(_wallpaper_id)


def _json(help_text: str = "Print JSON.") -> click.Option:
    return click.Option(["--json"], is_flag=True, help=help_text)


def _assets() -> Group:
    group = Group("assets", "Wallpapers and fonts (default: verify).", default="verify")
    for verb, about in (
        ("fetch", "Download the wallpapers that are missing (default: every one)."),
        ("verify", "Check the wallpapers against their checksums, and the fonts."),
    ):
        group.add(
            Command(
                verb,
                about,
                [Argument("ids", nargs=-1, type=WALLPAPER, metavar="IDS")],
                defaults={"command": "assets", "assets_command": verb},
            )
        )
    group.add(
        Command(
            "prune",
            "Delete old wallpaper files the manifest no longer lists.",
            defaults={"command": "assets", "assets_command": "prune", "ids": []},
        )
    )
    group.add(HelpCommand(["assets"]))
    return group


def _wallpaper() -> Group:
    group = Group(
        "wallpaper",
        "Wallpapers: add one from a URL, remove one, search them (default: list).",
        default="list",
    )
    defaults = {"command": "wallpaper"}
    group.add(
        Command(
            "list",
            "Every wallpaper on this machine, with its tags.",
            [Argument("words", nargs=-1, metavar="WORDS"), _json()],
            defaults={**defaults, "wallpaper_command": "list"},
        )
    )
    group.add(
        Command(
            "add",
            "Download an image, record it in assets/wallpapers.json and install it.",
            [
                Argument("url", metavar="URL"),
                click.Option(
                    ["--id"],
                    type=WALLPAPER,
                    metavar="ID",
                    help="The id to record it under.",
                ),
            ],
            defaults={**defaults, "wallpaper_command": "add"},
        )
    )
    group.add(
        Command(
            "rm",
            "Remove wallpapers from assets/wallpapers.json and from this machine.",
            [Argument("ids", nargs=-1, required=True, type=WALLPAPER, metavar="IDS")],
            defaults={**defaults, "wallpaper_command": "rm"},
        ),
        "remove",
    )
    group.add(
        Command(
            "tag",
            "Fetch wallhaven's tags for wallpapers (default: every wallhaven one).",
            [Argument("ids", nargs=-1, type=WALLPAPER, metavar="IDS")],
            defaults={**defaults, "wallpaper_command": "tag"},
        )
    )
    group.add(HelpCommand(["wallpaper"]))
    return group


def _module() -> Group:
    group = Group(
        "module", "Modules: what this machine uses (default: list).", default="list"
    )
    defaults = {"command": "module"}
    group.add(
        Command(
            "list",
            "Show modules as a dependency tree.",
            [_json()],
            defaults={**defaults, "module_command": "list"},
        )
    )
    name = Argument("name", type=MODULE, metavar="NAME")
    group.add(
        Command(
            "show",
            "What a module holds.",
            [name],
            defaults={**defaults, "module_command": "show"},
        )
    )
    for verb, about in (
        ("add", "Enable modules and what they require."),
        ("rm", "Disable modules and the modules that require them."),
    ):
        group.add(
            Command(
                verb,
                about,
                [Argument("names", nargs=-1, type=MODULE, metavar="NAMES")],
                defaults={**defaults, "module_command": verb},
            )
        )
    for verb, about in (
        ("start", "Start a module's service."),
        ("stop", "Stop a module's service."),
        ("status", "Show a module's service status."),
        ("enable", "Start a module's service at login."),
        ("disable", "Do not start a module's service at login."),
    ):
        group.add(
            Command(
                verb,
                about,
                [Argument("name", type=MODULE, metavar="NAME")],
                defaults={**defaults, "module_command": verb},
            )
        )
    group.add(HelpCommand(["module"]))
    return group


def _workflow(name: str, about: str, order: tuple[str, ...]) -> Command:
    params: list[click.Parameter] = [
        click.Option(
            ["--from", "start"],
            type=Choice(order),
            metavar="FROM",
            help="Run from this step on.",
        ),
        click.Option(
            ["--only"], type=Choice(order), metavar="ONLY", help="Run only this step."
        ),
    ]
    if name == "setup":
        params.append(
            click.Option(["--modules"], type=MODULES, metavar="NAME,…", multiple=True)
        )
    return Command(
        name, about, params, defaults={"command": name}, exclusive=[("start", "only")]
    )


def build() -> Group:
    app = Group(
        "othala",
        "Dotfiles and configuration for Arch + KDE Plasma.",
    )
    app.add(Command("root", "Print the checkout's path.", defaults={"command": "root"}))
    app.add(
        Command(
            "cd",
            'Change directory through zsh; elsewhere, use cd "$(othala root)".',
            defaults={"command": "cd"},
        )
    )
    app.add(
        TrailingCommand(
            "snapshot",
            "Run a command between a snapper pre/post pair; exits with its status.",
            [Argument("wrapped", nargs=-1, metavar="COMMAND")],
            description=(
                "Run a command between a snapper pre/post pair; exits with its status. "
                "After the wrapped command starts, all arguments are passed through."
            ),
            defaults={"command": "snapshot"},
        )
    )
    app.add(
        Command(
            "completions",
            "Print shell completions.",
            [Argument("shell", type=Choice(completions.SHELLS), metavar="SHELL")],
            defaults={"command": "completions"},
        )
    )
    app.add(
        Command(
            "doctor",
            "Check the machine against the checkout; change nothing.",
            [_json()],
            description=(
                "Check the machine against the checkout; change nothing. Fails on a "
                "problem; warnings do not count."
            ),
            defaults={"command": "doctor"},
        )
    )
    app.add(
        Command(
            "diff",
            "What othala would change: links and merged keys.",
            [_json()],
            defaults={"command": "diff"},
        )
    )
    packages = Argument("names", nargs=-1, type=MODULE, metavar="PACKAGES")
    app.add(
        Command(
            "link",
            "Link modules' home/ into $HOME. Default: every enabled module.",
            [packages],
            defaults={"command": "link", "all_enabled": False},
        )
    )
    app.add(
        Command(
            "unlink",
            "Remove modules' links.",
            [
                Argument("names", nargs=-1, type=MODULE, metavar="PACKAGES"),
                click.Option(
                    ["--all", "all_enabled"],
                    is_flag=True,
                    help="Every enabled module.",
                ),
            ],
            defaults={"command": "unlink"},
            exclusive=[("all_enabled", "names")],
        )
    )
    app.add(
        Command(
            "sync",
            "Install what the modules declare, and the editor and tmux plugins.",
            [
                Argument(
                    "target",
                    required=False,
                    default="all",
                    type=Choice(
                        ("pkg", "plugins", "all"), {"pkgs": "pkg", "packages": "pkg"}
                    ),
                    metavar="TARGET",
                    help="Packages, plugins or both.",
                ),
                Argument(
                    "modules",
                    nargs=-1,
                    type=MODULE,
                    metavar="MODULES",
                    help="With pkg: only these modules and what they require. "
                    "Default: every enabled module.",
                ),
            ],
            defaults={"command": "sync"},
        )
    )
    own = Group("self", "The othala CLI and managed checkout.")
    own.add(Command("version", "Print the version.", defaults={"command": "version"}))
    own.add(
        Command(
            "update",
            "Update the managed checkout.",
            [
                click.Option(
                    ["--check"], is_flag=True, help="Only check for a newer release."
                ),
                click.Option(
                    ["--to"],
                    metavar="X.Y.Z",
                    help="Update to this version, even an older one.",
                ),
                _json("With --check: print JSON."),
            ],
            defaults={"command": "self_update"},
            requires=[("json", "check")],
        )
    )
    app.add(own)
    app.add(_workflow("bootstrap", "Provision Arch before setup.", bootstrap.ORDER))
    app.add(_workflow("setup", "Choose modules and set up the desktop.", setup.ORDER))
    app.add(
        Command("update", "Run the maintenance loop.", defaults={"command": "update"})
    )
    repo = Group("repo", "Inspect or update the checkout.")
    for name, about in (
        ("pull", "Fetch and fast-forward the managed checkout."),
        ("status", "HEAD, its upstream, uncommitted changes and compatibility."),
    ):
        repo.add(Command(name, about, defaults={"command": f"repo_{name}"}))
    repo.add(HelpCommand(["repo"]))
    app.add(repo)
    app.add(_assets())
    app.add(_wallpaper())
    for name, about in (
        (
            "system",
            "Copy the root-owned files under system/ into /etc and enable the system units.",
        ),
        ("hardware", "Detect this machine's CPU and GPU, and install what they need."),
    ):
        app.add(Command(name, about, defaults={"command": name}))
    display = Group("display", "Monitors: choose the primary output.")
    display.add(
        Command(
            "primary",
            "Make one output the primary.",
            [Argument("output", metavar="OUTPUT")],
            defaults={"command": "display_primary"},
        )
    )
    display.add(HelpCommand(["display"]))
    app.add(display)
    kde = Group(
        "kde",
        "Plasma settings: what System Settings changed in the files othala merges.",
    )
    kde.add(
        Command(
            "capture",
            "Print, as a fragment to paste, the keys of the merged rc files that differ.",
            defaults={"command": "kde_capture"},
        )
    )
    kde.add(HelpCommand(["kde"]))
    app.add(kde)
    app.add(_module(), "mod")
    app.add(HelpCommand())
    # `self help` sat after the root's `help`; completions keep that order.
    own.add(HelpCommand(["self"]))
    txn = Group("txn", "Transactions: what othala changed, and undoing it.")
    defaults = {"command": "txn"}
    txn.add(
        Command(
            "list",
            "The latest transactions, newest last.",
            [_json()],
            defaults={**defaults, "txn_command": "list"},
        )
    )
    txn.add(
        Command(
            "show",
            "Every change a transaction made.",
            [Argument("id", metavar="ID"), _json()],
            defaults={**defaults, "txn_command": "show"},
        )
    )
    txn.add(
        Command(
            "rollback",
            "Undo a transaction: an unfinished one, or the latest.",
            [Argument("id", metavar="ID")],
            defaults={**defaults, "txn_command": "rollback"},
        )
    )
    txn.add(HelpCommand(["txn"]))
    app.add(txn)
    app.add(
        Command(
            "heal",
            "Roll back every unfinished transaction, without asking.",
            defaults={"command": "heal"},
        )
    )
    app.add(
        Command(
            "history",
            "The latest transactions (txn list).",
            [_json()],
            defaults={"command": "txn", "txn_command": "list"},
        )
    )
    return app
