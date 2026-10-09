#!/usr/bin/env bash
#
# Appearance reaches the shell through theme.json, never through the source.
# A colour literal in a shell is that rule breaking: the shell stops following
# the theme, and no test catches it, because the colour is right until the
# day someone switches theme.
#
# Comment-only lines are exempt. A colour in a comment documents the contract
# rather than setting anything. To keep a colour out of this check, put it on
# a line of its own behind a comment marker.
# shellcheck source-path=SCRIPTDIR/..
set -eu

root="$(dirname "$(dirname "$(readlink -f "$0")")")"
cd "$root"
# shellcheck source=.ci/lib.sh
. "$root/.ci/lib.sh"

pattern='#[0-9a-fA-F]{3}\b|#[0-9a-fA-F]{6}\b|rgba?\([0-9a-fA-F]{3,8}\)|0x[0-9a-fA-F]{8}\b'

[ -d shells ] || exit 0

hits="$(grep -rnE "$pattern" shells lib 2>/dev/null |
    awk '{
        rest = $0
        sub(/^[^:]*:[0-9]+:/, "", rest)
        sub(/^[ \t]+/, "", rest)
        if (rest !~ /^(#|--|\/\/|;)/) print
    }' || true)"

if [ -n "$hits" ]; then
    log_error "colour literals in the shells:"
    printf '%s\n' "$hits" >&2
    printf '%s\n' \
        "" \
        "Colour comes from theme.json (the config repository's schemes/<name>.json)." >&2
    exit 1
fi
exit 0
