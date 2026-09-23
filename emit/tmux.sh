#!/usr/bin/env bash
#
# tmux: status line, borders and copy mode. SPECS.md §3.5.
#
# Sourced by the last two lines of stow/tmux/.config/tmux/tmux.conf. Reloaded
# into every running server, since a tmux session outlives a look switch and
# would otherwise keep the old palette until it is restarted.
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
    printf '%s' "$OTHALA_GENERATED_DIR/tmux.conf"
}

emit_render() {
    emit_header '#'
    cat <<CONF

set -g status-style "fg=$(emit_color on_surface_dim),bg=$(emit_color surface)"
set -g status-left-style "fg=$(emit_color on_primary),bg=$(emit_color primary),bold"
set -g status-right-style "fg=$(emit_color on_surface_dim),bg=$(emit_color surface)"

set -g window-status-style "fg=$(emit_color on_surface_dim),bg=$(emit_color surface)"
set -g window-status-current-style "fg=$(emit_color primary),bg=$(emit_color surface_alt),bold"
set -g window-status-activity-style "fg=$(emit_color accent),bg=$(emit_color surface)"
set -g window-status-bell-style "fg=$(emit_color error),bg=$(emit_color surface),bold"

set -g pane-border-style "fg=$(emit_color border)"
set -g pane-active-border-style "fg=$(emit_color border_active)"
set -g pane-border-indicators colour

set -g message-style "fg=$(emit_color on_surface),bg=$(emit_color overlay)"
set -g message-command-style "fg=$(emit_color on_surface),bg=$(emit_color overlay)"
set -g mode-style "fg=$(emit_color on_primary),bg=$(emit_color primary)"

set -g display-panes-colour "$(emit_color on_surface_dim)"
set -g display-panes-active-colour "$(emit_color primary)"
set -g clock-mode-colour "$(emit_color primary)"
CONF
}

# Every server, not just this one: the look belongs to the machine.
emit_reload() {
    local socket output
    ensure_cmd tmux || return 0
    output="$(emit_output)"
    [ -r "$output" ] || return 0

    for socket in "${TMUX_TMPDIR:-/tmp}/tmux-$(id -u)"/*; do
        [ -S "$socket" ] || continue
        if [ "$DRY_RUN" = 1 ]; then
            log_info "would run: tmux -S $socket source-file $output"
            continue
        fi
        tmux -S "$socket" source-file "$output" 2>/dev/null &&
            log_info "reloaded tmux server on $socket"
    done
    return 0
}

emit_run "$@"
