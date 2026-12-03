"""Render standalone shell completions from the Click command tree."""

import shlex
from dataclasses import dataclass, field

import click

from .base import Choice, TrailingCommand

SHELLS = ("bash", "elvish", "fish", "powershell", "zsh")


@dataclass
class _State:
    candidates: list[str] = field(default_factory=list)
    next_word: dict[str, str] = field(default_factory=dict)
    otherwise: str = ""


def render(shell: str, app: click.Group) -> str:
    states = {"": _State()}

    def visit(name: str, command: click.Command) -> None:
        state = states[name] = _State()
        if isinstance(command, click.Group):
            # Aliases are words of their own, each with the whole subtree.
            for word, subcommand in command.commands.items():
                child = f"{name}/{word}"
                state.candidates.append(word)
                state.next_word[word] = child
                visit(child, subcommand)
        options = [p for p in command.params if isinstance(p, click.Option)]
        positional_choices = [
            choice
            for p in command.params
            if isinstance(p, click.Argument) and isinstance(p.type, Choice)
            for choice in p.type.choices
        ]

        # After an enumerated positional, only options remain. After a wrapped
        # command starts, none of Othala's options apply to its arguments.
        phases = [name]
        if positional_choices:
            after = f"{name}/@"
            state.candidates.extend(positional_choices)
            state.otherwise = after
            states[after] = _State(otherwise=after)
            phases.append(after)
        elif not state.next_word and not isinstance(command, TrailingCommand):
            state.otherwise = name

        for phase in phases:
            current = states[phase]
            current.next_word["--"] = ""
            for option in options:
                current.candidates.extend(option.opts)
                for flag in option.opts:
                    if option.is_flag or option.count:
                        current.next_word[flag] = phase
                    else:
                        value = f"{phase}/{flag}"
                        choices = (
                            list(option.type.choices)
                            if isinstance(option.type, Choice)
                            else []
                        )
                        states[value] = _State(choices, otherwise=phase)
                        current.next_word[flag] = value
                        for choice in choices:
                            current.next_word[f"{flag}={choice}"] = phase

    visit("othala", app)
    transitions = {
        f"{name}:{word}": target
        for name, state in states.items()
        for word, target in state.next_word.items()
    }
    defaults = {name: state.otherwise for name, state in states.items()}
    candidates = {name: state.candidates for name, state in states.items()}

    if shell in ("bash", "zsh"):
        lines = ["#compdef othala", ""] if shell == "zsh" else []
        lines += [
            "_othala_candidates() {",
            "    local state=othala word",
            '    for word in "$@"; do',
            '        case "$state:$word" in',
        ]
        for key, target in transitions.items():
            lines.append(
                f"            {shlex.quote(key)}) state={shlex.quote(target)} ;;"
            )
        lines += ['            *) case "$state" in']
        for name, target in defaults.items():
            if name:
                lines.append(
                    f"                {shlex.quote(name)}) state={shlex.quote(target)} ;;"
                )
        lines += [
            "            esac ;;",
            "        esac",
            "    done",
            '    case "$state" in',
        ]
        for name, words in candidates.items():
            if words:
                lines.append(
                    f"        {shlex.quote(name)}) printf '%s\\n' {shlex.join(words)} ;;"
                )
        lines += ["    esac", "}", _BASH if shell == "bash" else _ZSH]
        return "\n".join(lines)
    if shell == "fish":
        lines = [
            "function __fish_othala_candidates",
            "    set -l words (commandline -opc)",
            "    set -l state othala",
            "    for word in $words[2..-1]",
            '        switch "$state:$word"',
        ]
        for key, target in transitions.items():
            lines += [
                f"            case {_fish_quote(key)}",
                f"                set state {_fish_quote(target)}",
            ]
        lines += ["            case '*'", '                switch "$state"']
        for name, target in defaults.items():
            if name:
                lines += [
                    f"                    case {_fish_quote(name)}",
                    f"                        set state {_fish_quote(target)}",
                ]
        lines += [
            "                end",
            "        end",
            "    end",
            '    switch "$state"',
        ]
        for name, words in candidates.items():
            if words:
                lines += [
                    f"        case {_fish_quote(name)}",
                    "            string join \\n -- "
                    + " ".join(map(_fish_quote, words)),
                ]
        lines += [
            "    end",
            "end",
            "complete -c othala -f -a '(__fish_othala_candidates)'",
            "",
        ]
        return "\n".join(lines)
    if shell == "elvish":
        lines = ["set edit:completion:arg-completer[othala] = {|@words|"]
        for variable, table in (("transitions", transitions), ("defaults", defaults)):
            lines.append(f"    var {variable} = [")
            lines.extend(
                f"        &{_quote(key)}={_quote(value)}"
                for key, value in table.items()
            )
            lines.append("    ]")
        lines.append("    var candidates = [")
        for key, words in candidates.items():
            lines.append(f"        &{_quote(key)}=[{' '.join(map(_quote, words))}]")
        lines += ["    ]", _ELVISH]
        return "\n".join(lines)

    lines = [
        "using namespace System.Management.Automation",
        "using namespace System.Management.Automation.Language",
        "Register-ArgumentCompleter -Native -CommandName 'othala' -ScriptBlock {",
        "    param($wordToComplete, $commandAst, $cursorPosition)",
    ]
    # PowerShell literals use case-insensitive keys, which would merge -v and -V.
    lines.append("    $transitions = [hashtable]::new([StringComparer]::Ordinal)")
    lines.extend(
        f"    $transitions[{_quote(key)}] = {_quote(value)}"
        for key, value in transitions.items()
    )
    lines.append("    $defaults = @{")
    lines.extend(
        f"        {_quote(key)} = {_quote(value)}" for key, value in defaults.items()
    )
    lines.append("    }")
    lines.append("    $candidates = @{")
    for key, words in candidates.items():
        lines.append(f"        {_quote(key)} = @({', '.join(map(_quote, words))})")
    lines += ["    }", _POWERSHELL]
    return "\n".join(lines)


def _quote(text: str) -> str:
    # PowerShell and Elvish escape an apostrophe by doubling it.
    return "'" + text.replace("'", "''") + "'"


def _fish_quote(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


_BASH = """
_othala() {
    local candidate
    COMPREPLY=()
    while IFS= read -r candidate; do
        [[ $candidate == "$2"* ]] && COMPREPLY+=("$candidate")
    done < <(_othala_candidates "${COMP_WORDS[@]:1:COMP_CWORD-1}")
}
complete -o default -F _othala othala
"""

_ZSH = """
_othala() {
    local -a candidates
    candidates=("${(@f)$(_othala_candidates "${words[@]:1:$((CURRENT - 2))}")}")
    compadd -a candidates || _files
}
if [[ $funcstack[1] == _othala ]]; then
    _othala "$@"
else
    compdef _othala othala
fi
"""

_ELVISH = """    var state = othala
    for word $words[1..-1] {
        var key = $state':'$word
        if (has-key $transitions $key) {
            set state = $transitions[$key]
        } else {
            set state = $defaults[$state]
        }
    }
    for candidate $candidates[$state] {
        put $candidate
    }
}
"""

_POWERSHELL = """    $state = 'othala'
    $start = $cursorPosition - $wordToComplete.Length
    foreach ($element in $commandAst.CommandElements | Select-Object -Skip 1) {
        if ($element.Extent.EndOffset -gt $start) { break }
        $word = $element.Extent.Text
        if ($element -is [StringConstantExpressionAst]) {
            $word = $element.Value
        }
        $key = "${state}:${word}"
        if ($transitions.ContainsKey($key)) {
            $state = $transitions[$key]
        } else {
            $state = $defaults[$state]
        }
    }
    foreach ($candidate in $candidates[$state]) {
        if ($candidate.StartsWith($wordToComplete, [StringComparison]::Ordinal)) {
            [CompletionResult]::new($candidate)
        }
    }
}
"""
