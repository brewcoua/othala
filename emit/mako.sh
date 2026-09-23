#!/usr/bin/env bash
#
# mako notifications. SPECS.md §3.5.
#
# mako's configuration has neither an include directive nor a comment marker
# to append past, so this emitter owns the whole file (the "generated"
# category in SPECS.md §2.2). It renders whether or not mako is installed:
# it is the notification daemon when no shell backend is, and `othala shell
# use minimal` wants it. astral names mako in its `replaces` list, and
# `othala doctor` reports it if both end up running.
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
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/mako/config"
}

emit_render() {
    local alpha gap
    alpha="$(emit_alpha)"
    gap="$(emit_shape gap)"

    # Notifications sit at the end of the bar, so they follow it across the
    # screen: a toast that covers the clock it is meant to sit beside is the
    # one placement that looks broken.
    local anchor=top-right
    [ "$(emit_layout bar)" = bottom ] && anchor=bottom-right

    emit_header '#'
    cat <<CONF

max-history=100
sort=-time
layer=overlay
anchor=$anchor
margin=$((gap * 2))
padding=$((gap + 2))
width=380
height=160
outer-margin=$((gap * 2))

font=$(emit_font ui) $(emit_font size)
background-color=$(emit_color surface)$alpha
text-color=$(emit_color on_surface)
border-color=$(emit_color border)
progress-color=over $(emit_color overlay)
border-size=$(emit_shape border)
border-radius=$(emit_shape radius)

icons=1
max-icon-size=48
icon-location=left
markup=1
actions=1
default-timeout=5000
ignore-timeout=0

[urgency=low]
text-color=$(emit_color on_surface_dim)
default-timeout=3000

[urgency=critical]
border-color=$(emit_color error)
text-color=$(emit_color on_surface)
default-timeout=0

[mode=do-not-disturb]
invisible=1
CONF
}

emit_reload() {
    ensure_cmd makoctl || return 0
    pgrep -x mako >/dev/null 2>&1 || return 0
    run makoctl reload >/dev/null 2>&1 ||
        log_warn "makoctl reload failed; the new colours apply at next start"
    return 0
}

emit_run "$@"
