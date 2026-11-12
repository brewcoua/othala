#!/usr/bin/env bash
#
# "Shape is hand-written and stowed; appearance is generated and included"
# (SPECS.md §1). A colour literal in a stowed config is that rule breaking:
# the file stops following the theme, and no test catches it, because the
# colour is right until the day someone switches theme.
#
# Comment-only lines are exempt. A colour in a comment documents the contract
# rather than setting anything, which is how lua/theme.lua describes the table
# the emitter writes. To keep a colour out of this check, put it on a line of
# its own behind a comment marker.
set -eu

root="$(dirname "$(dirname "$(readlink -f "$0")")")"
cd "$root"

pattern='#[0-9a-fA-F]{3}\b|#[0-9a-fA-F]{6}\b|rgba?\([0-9a-fA-F]{3,8}\)|0x[0-9a-fA-F]{8}\b'

targets=()
for dir in modules/*/*/home system; do
    [ -d "$dir" ] && targets+=("$dir")
done
[ "${#targets[@]}" -gt 0 ] || exit 0

hits="$(grep -rnE "$pattern" "${targets[@]}" 2>/dev/null |
    awk '{
        rest = $0
        sub(/^[^:]*:[0-9]+:/, "", rest)
        sub(/^[ \t]+/, "", rest)
        if (rest !~ /^(#|--|\/\/|;)/) print
    }' || true)"

if [ -n "$hits" ]; then
    printf '%s\n' "error: colour literals in tracked configuration:" >&2
    printf '%s\n' "$hits" >&2
    printf '%s\n' \
        "" \
        "Colour belongs in schemes/<name>.json and reaches the application" \
        "through its generated fragment. See SPECS.md §2.2." >&2
    exit 1
fi
exit 0
