#!/usr/bin/env bash
#
# Render every emitter against every shipped preset (SPECS.md §12), into a throwaway
# HOME so nothing on this machine changes. This is the check that catches an
# emitter which only works for the preset its author had applied.
#
# Every program a reload would reach (gsettings, pkill, qdbus6,
# plasma-apply-*, pgrep) is a stub earlier on PATH, so a running session and its dconf
# database are never touched.
set -eu

# shellcheck source-path=SCRIPTDIR/..
OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT
# shellcheck source=.ci/lib.sh
. "$OTHALA_ROOT/.ci/lib.sh"

require_cmd jq

othala="$(find_othala)"

# KDE wallpaper packages, <id>/contents/images/<file>, where othala assets puts them.
real_wallpapers="${XDG_DATA_HOME:-$HOME/.local/share}/wallpapers"
sandbox="$(mktemp -d "${TMPDIR:-/tmp}/othala-render.XXXXXX")"
trap 'rm -rf "$sandbox"' EXIT

mkdir -p "$sandbox/.local/share/othala" "$sandbox/.local/state/othala" "$sandbox/run" \
    "$sandbox/stubs"
for cmd in gsettings pkill qdbus6 plasma-apply-colorscheme plasma-apply-wallpaperimage; do
    printf '#!/bin/sh\nexit 0\n' >"$sandbox/stubs/$cmd"
done
printf '#!/bin/sh\nexit 1\n' >"$sandbox/stubs/pgrep"
chmod +x "$sandbox/stubs"/*

# Copies, not a link: othala refuses a path that leads out of the sandbox's
# home, and the presets need a handful of images at most.
mkdir -p "$sandbox/.local/share/wallpapers"
if [ -d "$real_wallpapers" ]; then
    for id in $(jq -r '.wallpaper // empty' "$OTHALA_ROOT"/presets/*/preset.json | sort -u); do
        [ -d "$real_wallpapers/$id/contents/images" ] && cp -r "$real_wallpapers/$id" "$sandbox/.local/share/wallpapers/"
    done
fi

failures=0
fail() {
    log_error "$*"
    failures=$((failures + 1))
}

# Everything that touches the sandbox goes through here, so no run can reach
# the real HOME by forgetting one variable.
sandboxed() {
    env -i \
        HOME="$sandbox" \
        USER="${USER:-othala}" \
        LANG=C.UTF-8 \
        XDG_RUNTIME_DIR="$sandbox/run" \
        PATH="$sandbox/stubs:$PATH" \
        OTHALA_ROOT="$OTHALA_ROOT" \
        OTHALA_COLOR=never \
        "$@"
}

render() {
    sandboxed "$othala" preset use "$1" >/dev/null 2>"$sandbox/err"
}

check_output() {
    local theme="$1" file="$2" description="$3"
    if [ ! -s "$file" ]; then
        fail "$theme: $description is missing or empty ($file)"
        return 1
    fi
    return 0
}

for theme_file in "$OTHALA_ROOT"/presets/*/preset.json; do
    [ -e "$theme_file" ] || continue
    theme="$(basename "$(dirname "$theme_file")")"

    if ! render "$theme"; then
        fail "$theme: othala preset use failed"
        sed 's/^/    /' "$sandbox/err" >&2
        continue
    fi

    # Plasma reads r,g,b in decimal, so a hex digit that slipped through
    # shows up as a line that is not three numbers. Both names carry the same
    # colours, or the alternating apply would repaint with a different scheme.
    for name in Othala OthalaAlt; do
        scheme="$sandbox/.local/share/color-schemes/$name.colors"
        check_output "$theme" "$scheme" "Plasma colour scheme $name" && {
            groups="$(grep -c '^\[' "$scheme" || true)"
            [ "$groups" = 13 ] || fail "$theme: $name has $groups groups, expected 13"
            bad="$(grep -E '^(Background|Foreground|Decoration)[A-Za-z]+=' "$scheme" | grep -cvE '=[0-9]{1,3},[0-9]{1,3},[0-9]{1,3}$' || true)"
            [ "$bad" = 0 ] || fail "$theme: $name has $bad colours that are not r,g,b"
            grep -qx "Name=$name" "$scheme" || fail "$theme: $name.colors is not named $name"
        }
    done
    cmp -s <(sed -n '/^\[Colors:Button\]/,/^\[General\]/p' "$sandbox/.local/share/color-schemes/Othala.colors") \
        <(sed -n '/^\[Colors:Button\]/,/^\[General\]/p' "$sandbox/.local/share/color-schemes/OthalaAlt.colors") ||
        fail "$theme: Othala and OthalaAlt differ in their colours"
    check_output "$theme" "$sandbox/.config/kdeglobals" "kdeglobals"
    check_output "$theme" "$sandbox/.config/kcminputrc" "kcminputrc"

    [ "$failures" -eq 0 ] && log_info "$theme: rendered"
done

if [ "$failures" -gt 0 ]; then
    log_error "$failures problem(s) rendering themes"
    exit 1
fi
log_info "every theme renders through every emitter"
