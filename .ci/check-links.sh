#!/usr/bin/env bash
#
# Every relative link in the documentation points at a file that exists
# (SPECS.md §12). The documentation set is cross-referenced enough that a
# renamed file breaks links in several others, and nothing else notices: a
# dead link in a repository whose whole purpose is rebuilding a machine from
# its own instructions is worse than no link at all.
#
# Only relative targets are checked. External links are not fetched — a check
# that needs the network is a check that fails on a train — and #anchors are
# ignored, because this repository cites sections as "§2.2" rather than
# linking to them.
set -eu

# shellcheck source-path=SCRIPTDIR/..
OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"

cd "$OTHALA_ROOT"

failures=0
checked=0

# Inline [text](target) and reference-style [id]: target, with any link title
# and any surrounding angle brackets removed.
targets() {
    {
        grep -o '](<\?[^)<>]*>\?)' "$1" | sed 's/^](<\?//; s/>\?)$//'
        grep -o '^\[[^]]*\]: *<\?[^ <>]*' "$1" | sed 's/^\[[^]]*\]: *<\?//'
    } 2>/dev/null || true
}

while IFS= read -r file; do
    dir="$(dirname "$file")"
    while IFS= read -r target; do
        [ -n "$target" ] || continue
        case "$target" in
        http://* | https://* | mailto:* | '#'*) continue ;;
        esac
        # A trailing "Title" is part of the link, not of the path.
        target="${target%% \"*}"
        # Strip the anchor; a link to a heading is still a link to a file.
        target="${target%%#*}"
        [ -n "$target" ] || continue
        checked=$((checked + 1))
        if [ ! -e "$dir/$target" ]; then
            log_error "$file links to $target, which does not exist"
            failures=$((failures + 1))
        fi
    done < <(targets "$file")
done < <(find . -name '*.md' -not -path './.git/*' -type f | sort)

if [ "$failures" -gt 0 ]; then
    log_error "$failures dead link(s)"
    exit 1
fi
log_info "$checked relative link(s), all of them pointing at something"
