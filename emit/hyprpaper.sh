#!/usr/bin/env bash
#
# hyprpaper: the wallpaper itself. SPECS.md §3.5.
#
# hyprpaper.conf has no include mechanism, so this emitter owns the whole
# file (the "generated" category in SPECS.md §2.2) and stow owns no hyprpaper
# package.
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
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hyprpaper.conf"
}

emit_render() {
    local wallpaper
    wallpaper="$(emit_get .wallpaper.path '')"

    emit_header '#'
    printf '\n'
    cat <<CONF
splash = false
ipc = true
CONF
    if [ -z "$wallpaper" ]; then
        printf '\n# %s\n' \
            "The active look names no wallpaper, or its file is not installed." \
            "Run othala assets fetch, then othala look reapply."
        return 0
    fi
    cat <<CONF

wallpaper {
    monitor =
    path = $wallpaper
    fit_mode = cover
}
CONF
}

emit_reload() {
    local wallpaper
    wallpaper="$(emit_get .wallpaper.path '')"
    [ -n "$wallpaper" ] || return 0
    if ! emit_have_hyprland; then
        return 0
    fi
    run hyprctl hyprpaper wallpaper ",$wallpaper,cover" >/dev/null ||
        log_warn "hyprpaper is not running; the wallpaper applies at next start"
    return 0
}

emit_run "$@"
