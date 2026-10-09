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
#
# The exception is the documentation of the sibling repositories, which the
# docs link to as gitlab.com/futharkd/othala/{cli,shell}/-/blob/master/<path>.
# Those are checked against a checkout next to this one (../cli, ../shell),
# anchors included, and skipped with an info line when there is none, as in CI.
set -eu

# shellcheck source-path=SCRIPTDIR/..
OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT
# shellcheck source=.ci/lib.sh
. "$OTHALA_ROOT/.ci/lib.sh"

cd "$OTHALA_ROOT"

failures=0
checked=0
sibling_links=0
skipped_repos=
sibling_url='https://gitlab.com/futharkd/othala/(cli|shell)/-/blob/master/'

# Inline [text](target) and reference-style [id]: target, with any link title
# and any surrounding angle brackets removed.
targets() {
    {
        grep -o '](<\?[^)<>]*>\?)' "$1" | sed 's/^](<\?//; s/>\?)$//'
        grep -o '^\[[^]]*\]: *<\?[^ <>]*' "$1" | sed 's/^\[[^]]*\]: *<\?//'
    } 2>/dev/null || true
}

# The anchors a markdown file's headings give, one per line: lower case,
# punctuation dropped, spaces as hyphens.
heading_slugs() {
    grep '^#\+ ' "$1" | sed 's/^#\+ *//; s/`//g' | tr '[:upper:]' '[:lower:]' |
        sed 's/[^a-z0-9 _-]//g; s/ /-/g'
}

# The repository's own markdown, new files included: not whatever lies in
# ignored directories, such as the toolchain docs in CI's .cache/.
while IFS= read -r file; do
    # Listed by the index but deleted in the tree.
    [ -f "$file" ] || continue
    dir="$(dirname "$file")"
    while IFS= read -r target; do
        [ -n "$target" ] || continue
        if [[ "$target" =~ ^${sibling_url}([^#]+)(#(.*))?$ ]]; then
            repo="${BASH_REMATCH[1]}" path="${BASH_REMATCH[2]}" anchor="${BASH_REMATCH[4]}"
            if [ ! -d "$OTHALA_ROOT/../$repo" ]; then
                case " $skipped_repos " in *" $repo "*) ;; *) skipped_repos="$skipped_repos $repo" ;; esac
                continue
            fi
            sibling_links=$((sibling_links + 1))
            if [ ! -f "$OTHALA_ROOT/../$repo/$path" ]; then
                log_error "$file links to $repo/$path, which does not exist"
                failures=$((failures + 1))
            elif [ -n "$anchor" ] && ! heading_slugs "$OTHALA_ROOT/../$repo/$path" | grep -qxF -- "$anchor"; then
                log_error "$file links to $repo/$path#$anchor, which has no such heading"
                failures=$((failures + 1))
            fi
            continue
        fi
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
done < <(git ls-files --cached --others --exclude-standard -- '*.md' | sort -u)

if [ "$failures" -gt 0 ]; then
    log_error "$failures dead link(s)"
    exit 1
fi
for repo in $skipped_repos; do
    log_info "no ../$repo checkout, so links to its documentation are not checked"
done
log_info "$checked relative and $sibling_links sibling-repository link(s), all of them pointing at something"
