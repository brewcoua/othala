"""Help and parse errors laid out and styled as clap 4 prints them."""

import os
import sys
import textwrap
from typing import TextIO

import click

from ..ui.caps import Caps
from ..ui.style import BOLD, GREEN, YELLOW, paint
from .base import Argument, Choice, Group, Usage, spec

HEADER = "\x1b[1m\x1b[4m"
STYLES = {"invalid": YELLOW, "valid": GREEN, "literal": BOLD}
ERROR = "\x1b[1m\x1b[31m"


def _width(stream: TextIO) -> int:
    try:
        columns = os.get_terminal_size(stream.fileno()).columns
    except (OSError, ValueError):
        return 100
    # A pseudo-terminal nobody sized reports 0 columns.
    return min(columns, 100) if columns > 0 else 100


def usage(ctx: click.Context, caps: Caps) -> str:
    command = ctx.command
    words = [paint(caps, BOLD, ctx.command_path)]
    if any(isinstance(p, click.Option) and p.name != "help" for p in command.params):
        words.append("[OPTIONS]")
    if isinstance(command, Group):
        words.append("[COMMAND]" if command.default else "<COMMAND>")
    words += [spec(p) for p in command.params if isinstance(p, Argument)]
    return " ".join(words)


def _rows(rows: list[tuple[str, str, str]], width: int) -> list[str]:
    """`(plain, styled, help)` rows aligned on one column, the help wrapped beside it."""
    column = max(len(plain) for plain, _, _ in rows) + 4
    lines = []
    for plain, styled, text in rows:
        wrapped = textwrap.wrap(text, max(width - column, 20)) or [""]
        lines.append(
            f"  {styled}{' ' * (column - 2 - len(plain))}{wrapped[0]}".rstrip()
        )
        lines += [f"{' ' * column}{line}" for line in wrapped[1:]]
    return lines


def _option(param: click.Parameter, caps: Caps) -> tuple[str, str]:
    assert isinstance(param, click.Option)
    short = next((o for o in param.opts if not o.startswith("--")), None)
    name = spec(param)
    long, _, value = name.partition(" ")
    lead = f"{short}, " if short else "    "
    styled = f"{paint(caps, BOLD, short)}, " if short else lead
    styled += paint(caps, BOLD, long) + (f" {value}" if value else "")
    return lead + name, styled


def _help(param: click.Parameter) -> str:
    text = getattr(param, "help", None) or ""
    default = param.default if isinstance(param, Argument) else None
    if isinstance(default, str):
        text += f" [default: {default}]"
    if isinstance(param.type, Choice):
        text += f" [possible values: {', '.join(param.type.choices)}]"
    return text.strip()


def help_text(ctx: click.Context, caps: Caps, width: int) -> str:
    command = ctx.command
    sections = [
        "\n".join(textwrap.wrap(command.help or "", width)),
        f"{paint(caps, HEADER, 'Usage:')} {usage(ctx, caps)}",
    ]
    if isinstance(command, Group):
        names = [n for n in command.commands if n not in command.aliases]
        names.sort(key=lambda n: n == "help")
        rows = [
            (n, paint(caps, BOLD, n), command.commands[n].short_help or "")
            for n in names
        ]
        sections.append(
            "\n".join([paint(caps, HEADER, "Commands:"), *_rows(rows, width)])
        )
    arguments = [p for p in command.params if isinstance(p, Argument)]
    if arguments:
        rows = [(spec(p), paint(caps, BOLD, spec(p)), _help(p)) for p in arguments]
        sections.append(
            "\n".join([paint(caps, HEADER, "Arguments:"), *_rows(rows, width)])
        )
    options = [p for p in command.params if isinstance(p, click.Option)]
    options.sort(key=lambda p: p.name in ("help", "version"))
    rows = [(*_option(p, caps), _help(p)) for p in options]
    sections.append("\n".join([paint(caps, HEADER, "Options:"), *_rows(rows, width)]))
    return "\n\n".join(s for s in sections if s) + "\n"


def show_help(ctx: click.Context, stream: TextIO | None = None) -> None:
    """Help on stdout, or on `stream`; written as is, styles and all."""
    stream = stream or sys.stdout
    caps = Caps.detect(ctx.find_root().obj or "auto")
    if stream is sys.stdout:
        caps = caps.stdout()
    stream.write(help_text(ctx, caps, _width(stream)))
    stream.flush()


def error(exc: Usage, caps: Caps) -> str:
    def styled(text: str, style: str) -> str:
        return paint(caps, STYLES[style], text)

    lines = [
        f"{paint(caps, ERROR, 'error:')} "
        + exc.message.format(*(styled(t, s) for t, s in exc.slots))
    ]
    lines += [f"  {styled(item, 'valid')}" for item in exc.listed]
    if exc.values:
        values = ", ".join(styled(v, "valid") for v in exc.values)
        lines.append(f"  [possible values: {values}]")
    if exc.tip:
        template, value = exc.tip
        lines += [
            "",
            f"  {styled('tip:', 'valid')} {template.format(styled(value, 'valid'))}",
        ]
    if exc.usage and exc.ctx is not None:
        lines += ["", f"{paint(caps, HEADER, 'Usage:')} {usage(exc.ctx, caps)}"]
    lines += ["", f"For more information, try '{styled('--help', 'literal')}'."]
    return "\n".join(lines) + "\n"
