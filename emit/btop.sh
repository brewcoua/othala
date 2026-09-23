#!/usr/bin/env bash
#
# btop system monitor. SPECS.md §3.5.
#
# btop looks a theme up by name in ~/.config/btop/themes, and takes no path,
# so this emitter writes into that directory rather than into the state
# directory: `color_theme = "othala"` in btop.conf is what points at it.
#
# btop.conf itself is not tracked and not stowed. btop rewrites its whole
# configuration when it exits, so a symlinked btop.conf would mean every
# settings change made in its menu landing in this repository (SPECS.md §2.2).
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
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/btop/themes/othala.theme"
}

# theme[x]="#rrggbb", which is the bashtop format btop still reads.
btop_set() {
    printf 'theme[%s]="%s"\n' "$1" "$(emit_color "$2")"
}

# A gradient is btop saying "more of this": three stops, low to high. Every
# ramp therefore ends on the role the look uses for trouble, so a full disk or
# a hot CPU reads as wrong in whatever palette is active.
btop_gradient() {
    btop_set "${1}_start" "$2"
    btop_set "${1}_mid" "$3"
    btop_set "${1}_end" "$4"
}

emit_render() {
    emit_header '#'
    printf '\n'

    btop_set main_bg base
    btop_set main_fg on_surface
    btop_set title primary
    btop_set hi_fg accent
    btop_set selected_bg overlay
    btop_set selected_fg on_surface
    btop_set inactive_fg on_surface_dim
    btop_set graph_text on_surface_dim
    btop_set meter_bg surface_alt
    btop_set proc_misc tertiary
    printf '\n'

    # The four boxes and the dividers inside them are chrome, not data.
    btop_set cpu_box border
    btop_set mem_box border
    btop_set net_box border
    btop_set proc_box border
    btop_set div_line border
    printf '\n'

    btop_gradient cpu primary accent error
    btop_gradient temp success warning error
    btop_gradient process primary accent error
    printf '\n'

    # Memory: used climbs towards error, the three kinds of not-used do not.
    btop_gradient used secondary warning error
    btop_gradient free success success secondary
    btop_gradient cached tertiary tertiary secondary
    btop_gradient available secondary secondary primary
    printf '\n'

    btop_gradient download secondary primary primary
    btop_gradient upload tertiary accent accent
}

# btop reads the theme once, at startup, and offers no way to be told
# otherwise: a running instance keeps the colours it started with.
emit_reload() {
    :
}

emit_run "$@"
