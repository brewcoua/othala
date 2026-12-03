"""Print the state of the config checkout: head, upstream, local changes and compat."""

from .. import repo
from ..paths import Paths
from ..ui.caps import Caps
from ..ui.style import BOLD, GREEN, RED, YELLOW, paint

_TONES = {"good": GREEN, "warn": YELLOW, "bad": RED}


def status(paths: Paths, *, caps: Caps) -> int:
    code = 0
    for label, text, tone in repo.status(paths):
        key = (
            f"{paint(caps, BOLD, label)}{' ' * (10 - len(label))}"
            if label
            else " " * 10
        )
        print(key + (paint(caps, _TONES[tone], text) if tone else text))
        code = 1 if tone == "bad" else code
    return code
