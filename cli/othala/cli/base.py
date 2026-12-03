"""Click commands with othala's global options, aliases and `help` topics, failing as clap did."""

import difflib
import sys
from collections.abc import Callable, Sequence

import click
from click.core import ParameterSource

from .. import __version__

COLORS = ("auto", "always", "never")
GLOBALS = ("dry_run", "verbose", "quiet", "color", "yes", "no_input")


class Usage(click.UsageError):
    """A parse error, worded as clap words it; `render.error` lays it out.

    `message` holds `{}` slots filled by `slots`, each a (text, style) pair with a
    style of "invalid", "valid" or "literal".
    """

    def __init__(
        self,
        ctx: click.Context,
        message: str,
        *slots: tuple[str, str],
        values: Sequence[str] = (),
        tip: tuple[str, str] | None = None,
        usage: bool = True,
        listed: Sequence[str] = (),
    ):
        super().__init__(message, ctx)
        self.slots = slots
        self.values = values
        self.tip = tip
        self.usage = usage
        self.listed = listed


class MissingCommand(click.UsageError):
    """A group that needs a subcommand was given none: clap prints its help on stderr."""


def spec(param: click.Parameter) -> str:
    """How clap names a parameter: `--color <WHEN>`, `--verbose...`, `[PACKAGES]...`."""
    if isinstance(param, click.Option):
        name = next((o for o in param.opts if o.startswith("--")), param.opts[0])
        if param.count:
            return f"{name}..."
        return name if param.is_flag else f"{name} <{param.metavar}>"
    metavar = param.metavar or (param.name or "").upper()
    if param.nargs == -1:
        return f"<{metavar}>..." if param.required else f"[{metavar}]..."
    return f"<{metavar}>" if param.required else f"[{metavar}]"


def _close(word: str, choices: Sequence[str]) -> str | None:
    # Stricter than difflib's 0.6, nearer clap: no `--version` for `--json`.
    return next(iter(difflib.get_close_matches(word, choices, n=1, cutoff=0.7)), None)


def invalid(
    ctx: click.Context | None,
    param: click.Parameter | None,
    value: str,
    *,
    values: Sequence[str] = (),
    reason: str = "",
) -> Usage:
    assert ctx is not None and param is not None
    near = _close(value, values)
    return Usage(
        ctx,
        "invalid value '{}' for '{}'" + (f": {reason}" if reason else ""),
        (value, "invalid"),
        (spec(param), "literal"),
        values=values,
        tip=("a similar value exists: '{}'", near) if near else None,
        usage=False,
    )


class Choice(click.ParamType):
    """One of `choices`; `aliases` are accepted and mapped, but never listed."""

    name = "choice"

    def __init__(self, choices: Sequence[str], aliases: dict[str, str] | None = None):
        self.choices = tuple(choices)
        self.aliases = aliases or {}

    def convert(self, value, param, ctx):  # type: ignore[no-untyped-def]
        value = self.aliases.get(value, value)
        if value not in self.choices:
            raise invalid(ctx, param, value, values=self.choices)
        return value


class Checked(click.ParamType):
    """A string `check` accepts; `check` returns why not, or None."""

    name = "text"

    def __init__(self, check: Callable[[str], str | None]):
        self.check = check

    def convert(self, value, param, ctx):  # type: ignore[no-untyped-def]
        if (reason := self.check(value)) is not None:
            raise invalid(ctx, param, value, reason=reason)
        return value


class Argument(click.Argument):
    def __init__(self, name: str, *, help: str | None = None, **kwargs):
        super().__init__([name], **kwargs)
        self.help = help


def _help(ctx: click.Context, _: click.Parameter, value: bool) -> None:
    if value:
        from . import render  # render imports base

        render.show_help(ctx)
        raise click.exceptions.Exit(0)


def _version(ctx: click.Context, _: click.Parameter, value: bool) -> None:
    if value:
        sys.stdout.write(f"{ctx.command_path.replace(' ', '-')} {__version__}\n")
        raise click.exceptions.Exit(0)


def _help_option() -> click.Option:
    return click.Option(
        ["-h", "--help"],
        is_flag=True,
        expose_value=False,
        is_eager=True,
        callback=_help,
        help="Print help",
    )


def _global_options() -> list[click.Option]:
    return [
        click.Option(
            ["-n", "--dry-run"],
            is_flag=True,
            help="Describe what would change, change nothing.",
        ),
        click.Option(
            ["-v", "--verbose"], count=True, help="Say more; twice for everything."
        ),
        click.Option(["-q", "--quiet"], is_flag=True, help="Only warnings and errors."),
        click.Option(
            ["--color"], type=Choice(COLORS), metavar="WHEN", help="When to use colour."
        ),
        click.Option(
            ["-y", "--yes"], is_flag=True, help="Answer yes to confirmations."
        ),
        click.Option(
            ["--no-input"],
            is_flag=True,
            help="Never prompt; take defaults, and refuse what needs a confirmation.",
        ),
        click.Option(
            ["-V", "--version"],
            is_flag=True,
            expose_value=False,
            is_eager=True,
            callback=_version,
            help="Print version",
        ),
    ]


class _Level(click.Command):
    """What a leaf and a group share: clap's errors and the checks after parsing."""

    exclusive: Sequence[tuple[str, str]] = (("verbose", "quiet"),)
    requires: Sequence[tuple[str, str]] = ()

    def parse_level(self, ctx: click.Context, args: list[str]) -> list[str]:
        """Parse this level, raising clap's wording for Click's own errors."""
        try:
            return click.Command.parse_args(self, ctx, args)
        except click.NoSuchOption as error:
            raise self.unexpected(ctx, error.option_name) from None
        except click.BadOptionUsage as error:
            param = next(p for p in self.params if error.option_name in p.opts)
            raise Usage(
                ctx,
                "a value is required for '{}' but none was supplied",
                (spec(param), "literal"),
                values=param.type.choices if isinstance(param.type, Choice) else (),
                usage=False,
            ) from None
        except click.MissingParameter as error:
            assert error.param is not None
            raise Usage(
                ctx,
                "the following required arguments were not provided:",
                listed=[spec(error.param)],
            ) from None

    def param(self, name: str) -> click.Parameter:
        return next(p for p in self.params if p.name == name)

    def check(self, ctx: click.Context, rest: list[str]) -> None:
        if rest:
            raise self.unexpected(ctx, rest[0])
        given = {
            name
            for name in ctx.params
            if ctx.get_parameter_source(name) is ParameterSource.COMMANDLINE
        }
        for first, second in self.exclusive:
            if first in given and second in given:
                raise Usage(
                    ctx,
                    "the argument '{}' cannot be used with '{}'",
                    (spec(self.param(first)), "literal"),
                    (spec(self.param(second)), "literal"),
                )
        for name, needed in self.requires:
            if name in given and needed not in given:
                raise Usage(
                    ctx,
                    "the following required arguments were not provided:",
                    listed=[spec(self.param(needed))],
                )

    def unexpected(self, ctx: click.Context, word: str) -> Usage:
        near = _close(word, [o for p in self.params for o in p.opts if o[:2] == "--"])
        return Usage(
            ctx,
            "unexpected argument '{}' found",
            (word, "invalid"),
            tip=("a similar argument exists: '{}'", near) if near else None,
        )


class Command(_Level):
    """A leaf command: its own parameters, then the global options.

    `defaults` are the values dispatch reads besides the parameters, as argparse's
    `set_defaults` gave them. `exclusive` pairs and `requires` pairs name
    parameters checked after parsing.
    """

    def __init__(
        self,
        name: str,
        about: str,
        params: Sequence[click.Parameter] = (),
        *,
        defaults: dict[str, object] | None = None,
        description: str | None = None,
        exclusive: Sequence[tuple[str, str]] = (),
        requires: Sequence[tuple[str, str]] = (),
        global_options: bool = True,
    ):
        super().__init__(
            name,
            params=[
                _help_option(),
                *params,
                *(_global_options() if global_options else ()),
            ],
            help=description or about,
            short_help=about,
            add_help_option=False,
            context_settings={"allow_extra_args": True},
        )
        self.defaults = defaults or {}
        self.exclusive = [
            *([("verbose", "quiet")] if global_options else []),
            *exclusive,
        ]
        self.requires = requires

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        rest = self.parse_level(ctx, args)
        self.check(ctx, rest)
        return rest


class TrailingCommand(Command):
    """`snapshot`: options until the wrapped command starts, then every word is its own."""

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        known = {o: p for p in self.params for o in p.opts}
        i = 0
        while i < len(args):
            option, equals, _ = args[i].partition("=")
            if option in known:
                param = known[option]
                flag = isinstance(param, click.Option) and (
                    param.is_flag or param.count
                )
                i += 1 if flag or equals else 2
            elif (
                args[i].startswith("-")
                and len(args[i]) > 1
                and all(f"-{c}" in known for c in args[i][1:])
            ):
                i += 1
            else:
                break
        start = i + 1 if args[i : i + 1] == ["--"] else i
        super().parse_args(ctx, args[:i])
        ctx.params["wrapped"] = args[start:]
        return []


class HelpCommand(Command):
    """`help [COMMAND]...`: the help of a command below `prefix`."""

    def __init__(self, prefix: Sequence[str] = ()):
        super().__init__(
            "help",
            "Print this message or the help of the given subcommand(s)",
            [Argument("topic", nargs=-1, metavar="COMMAND")],
            global_options=False,
        )
        self.prefix = tuple(prefix)


class Group(_Level, click.Group):
    """A command with subcommands: global options before the subcommand's name.

    With `default`, a bare group runs that subcommand; without one, a bare group
    is a usage error that prints its help.
    """

    def __init__(
        self,
        name: str,
        about: str,
        *,
        default: str | None = None,
    ):
        super().__init__(
            name,
            params=[_help_option(), *_global_options()],
            help=about,
            short_help=about,
            add_help_option=False,
            no_args_is_help=False,
            invoke_without_command=default is not None,
        )
        self.default = default
        self.aliases: set[str] = set()

    def add(self, command: click.Command, *aliases: str) -> None:
        self.add_command(command)
        for alias in aliases:
            self.add_command(command, alias)
            self.aliases.add(alias)

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        # The subcommand and its words stay in ctx.args; main resolves them.
        ctx.args = self.parse_level(ctx, args)
        self.check(ctx, [])
        return ctx.args

    def resolve(self, ctx: click.Context, word: str) -> click.Command:
        command = self.commands.get(word)
        if command is None:
            visible = [n for n in self.commands if n not in self.aliases]
            near = _close(word, visible)
            raise Usage(
                ctx,
                "unrecognized subcommand '{}'",
                (word, "invalid"),
                tip=("a similar subcommand exists: '{}'", near) if near else None,
            )
        return command
