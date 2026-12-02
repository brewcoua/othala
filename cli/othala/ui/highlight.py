"""Highlight the parts of a message a reader looks for, as Rust's src/ui/highlight.rs did."""

import re

# In Rust's order. Without re.MULTILINE a rule anchored on `^` matches at most once.
_RULES = tuple(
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


def highlight(message: str, home: str) -> str:
    if len(home) > 1:
        message = message.replace(f"{home}/", "~/")
    for pattern, replacement in _RULES:
        message = pattern.sub(replacement, message)
    return message
