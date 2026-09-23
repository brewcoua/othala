#!/usr/bin/env bash
#
# Syntax-check zsh. shellcheck has no zsh mode and shfmt would reformat zsh
# as if it were bash, mangling constructs like (( $+commands[x] )), so both
# skip these files and this stands in for them.
#
# Takes files as arguments (pre-commit passes them) or checks every tracked
# zsh file.
set -eu

root="$(dirname "$(dirname "$(readlink -f "$0")")")"

command -v zsh >/dev/null 2>&1 || {
    printf '%s\n' "error: zsh is not installed, so its configuration cannot be checked" >&2
    exit 1
}

files=("$@")
if [ "${#files[@]}" -eq 0 ]; then
    mapfile -t files < <(git -C "$root" ls-files '*.zsh' '*/.zshenv' '*/.zshrc')
fi

status=0
for file in "${files[@]}"; do
    [ -f "$file" ] || continue
    if ! zsh -n "$file"; then
        printf '%s\n' "error: $file does not parse as zsh" >&2
        status=1
    fi
done

exit "$status"
