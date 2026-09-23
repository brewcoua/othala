#!/usr/bin/env bash
#
# fuzzel launcher. SPECS.md §3.5.
#
# fuzzel.ini has no include directive, so this emitter owns the whole file
# (SPECS.md §2.2). Like mako it renders unconditionally: fuzzel is what
# `othala.menu` runs when no shell backend is installed, which is the state a
# machine is in between bootstrap and `othala shell use`.
set -eu

# shellcheck source-path=SCRIPTDIR/..
emit_self="$(readlink -f "$0")"
OTHALA_ROOT="${OTHALA_ROOT:-$(dirname "$(dirname "$emit_self")")}"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"
# shellcheck source=lib/emit.sh
. "$OTHALA_ROOT/lib/emit.sh"

emit_output() {
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/fuzzel/fuzzel.ini"
}

emit_render() {
    local alpha gap lines
    alpha="$(emit_alpha)"
    gap="$(emit_shape gap)"

    # A compact look shows a shorter list, for the same reason its bar is
    # shorter: the density is the look's opinion about how much screen a
    # transient surface may take.
    lines=14
    [ "$(emit_layout density)" = compact ] && lines=10

    # The prompt carries no trailing space: fuzzel trims the value, and a
    # trailing space would not survive this repository's whitespace hook
    # either. The gap between prompt and input comes from inner-pad.

    emit_header '#'
    cat <<INI

[main]
font=$(emit_font ui):size=$(emit_font size)
dpi-aware=no
prompt=❯
icon-theme=$(emit_icon_theme)
terminal=foot -e
layer=overlay
width=42
lines=$lines
tabs=4
horizontal-pad=$((gap * 3))
vertical-pad=$((gap * 2))
inner-pad=$gap
line-height=22

[colors]
background=$(emit_hex surface)$alpha
text=$(emit_hex on_surface)ff
prompt=$(emit_hex on_surface_dim)ff
placeholder=$(emit_hex on_surface_dim)ff
input=$(emit_hex on_surface)ff
match=$(emit_hex primary)ff
selection=$(emit_hex overlay)ff
selection-text=$(emit_hex on_surface)ff
selection-match=$(emit_hex primary)ff
counter=$(emit_hex on_surface_dim)ff
border=$(emit_hex border_active)ff

[border]
width=$(emit_shape border)
radius=$(emit_shape radius)

[dmenu]
exit-immediately-if-empty=yes
INI
}

# fuzzel reads its configuration when it launches, and it launches per
# invocation, so the next SUPER+Return already has the new colours.
emit_reload() {
    :
}

emit_run "$@"
