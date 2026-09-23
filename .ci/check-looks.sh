#!/usr/bin/env bash
#
# Validate the data the look engine reads: every scheme resolves, every look
# names a scheme, a wallpaper and fonts that exist, and the wallpaper manifest
# and the looks agree about each other.
#
# The scheme check calls the engine's own resolver rather than a copy of it,
# so this cannot drift from what `othala look use` will accept.
set -eu

# shellcheck source-path=SCRIPTDIR/..
OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"
# shellcheck source=lib/look.sh
. "$OTHALA_ROOT/lib/look.sh"
# shellcheck source=lib/assets.sh
. "$OTHALA_ROOT/lib/assets.sh"

require_cmd jq

failures=0
fail() {
    log_error "$*"
    failures=$((failures + 1))
}

manifest="$(wallpaper_manifest)"

check_schemes() {
    local file name
    for file in "$OTHALA_ROOT"/schemes/*.json; do
        [ -e "$file" ] || continue
        name="$(basename "$file" .json)"
        if ! jq -e '.variant == "dark" or .variant == "light"' "$file" >/dev/null 2>&1; then
            fail "scheme $name: variant must be \"dark\" or \"light\""
        fi
        # die() inside the subshell stops there, not here, so every scheme is
        # reported rather than only the first broken one.
        if ! (scheme_colors "$file" >/dev/null); then
            fail "scheme $name: does not resolve"
        fi
    done
}

check_looks() {
    local file name scheme wallpaper
    for file in "$OTHALA_ROOT"/looks/*/look.json; do
        [ -e "$file" ] || continue
        name="$(basename "$(dirname "$file")")"

        if ! jq -e '
            (.name | type == "string")
            and (.scheme | type == "string")
            and ((.match_wallpaper | type) as $t | $t == "boolean" or $t == "null")
            and (.shape | has("radius") and has("gap") and has("border") and has("blur") and has("opacity"))
            and (.fonts | has("ui") and has("mono") and has("size"))
            and (.layout | has("bar"))' "$file" >/dev/null 2>&1; then
            fail "look $name: missing or malformed name, scheme, shape, fonts or layout (SPECS.md §3.1)"
            continue
        fi

        scheme="$(jq -r '.scheme' "$file")"
        [ -r "$OTHALA_ROOT/schemes/$scheme.json" ] ||
            fail "look $name: no scheme named $scheme"

        wallpaper="$(jq -r '.wallpaper // empty' "$file")"
        if [ -n "$wallpaper" ]; then
            if ! jq -e --arg id "$wallpaper" 'has($id)' "$manifest" >/dev/null 2>&1; then
                fail "look $name: wallpaper $wallpaper is not in assets/wallpapers.json"
            elif ! jq -e --arg id "$wallpaper" --arg look "$name" \
                '.[$id].looks | index($look) != null' "$manifest" >/dev/null 2>&1; then
                fail "wallpaper $wallpaper: does not list $name in its looks[]"
            fi
        fi

        if [ "$(jq -r '.match_wallpaper // false' "$file")" = true ] && [ -z "$wallpaper" ]; then
            fail "look $name: match_wallpaper is set but the look names no wallpaper"
        fi
    done
}

check_manifest() {
    local bad
    bad="$(jq -r '
        to_entries[]
        | select(
            (.value.source_url | type != "string")
            or (.value.sha256 | type != "string" or test("^[0-9a-f]{64}$") | not)
            or (.value.bytes | type != "number")
            or (.value.looks | type != "array")
            or (.value.attribution | type != "string"))
        | .key' "$manifest" 2>/dev/null || true)"
    [ -z "$bad" ] || fail "assets/wallpapers.json: malformed entries: $(printf '%s' "$bad" | tr '\n' ' ')"

    local id look
    while IFS=$'\t' read -r id look; do
        [ -n "$look" ] || continue
        [ -d "$OTHALA_ROOT/looks/$look" ] ||
            fail "wallpaper $id: lists look $look, which does not exist"
    done < <(jq -r 'to_entries[] | .key as $id | (.value.looks // [])[] | "\($id)\t\(.)"' "$manifest")
}

# A font a look names but assets/fonts.json does not list is a look that
# renders in a fallback face on a fresh machine, with nothing to say why.
check_fonts() {
    local problem
    while IFS= read -r problem; do
        [ -n "$problem" ] || continue
        fail "font $problem"
    done < <(assets_fonts_declared)
}

check_schemes
check_looks
check_manifest
check_fonts

if [ "$failures" -gt 0 ]; then
    log_error "$failures problem(s) in looks, schemes or the wallpaper manifest"
    exit 1
fi
log_info "schemes, looks and the wallpaper manifest are consistent"
