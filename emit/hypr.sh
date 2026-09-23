#!/usr/bin/env bash
#
# Hyprland: colours, geometry and fonts. SPECS.md §3.5.
#
# Hyprland 0.56 configures in Lua, so the fragment is a Lua chunk that calls
# hl.config. stow/hypr/.config/hypr/hyprland.lua pulls it in with
# pcall(require, ...), which tolerates its absence before a look is applied.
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
    printf '%s' "$OTHALA_GENERATED_DIR/hypr-look.lua"
}

# Hyprland takes colours as rgba(rrggbbaa).
hypr_rgba() {
    printf 'rgba(%s%s)' "$(emit_hex "$1")" "${2:-ff}"
}

emit_render() {
    local gap
    gap="$(emit_shape gap)"

    emit_header '--'
    cat <<LUA

hl.config({
    general = {
        gaps_in     = $gap,
        gaps_out    = $((gap * 2)),
        border_size = $(emit_shape border),

        col = {
            active_border   = "$(hypr_rgba border_active)",
            inactive_border = "$(hypr_rgba border)",
        },
    },

    decoration = {
        rounding         = $(emit_shape radius),
        active_opacity   = $(emit_shape opacity),
        inactive_opacity = $(emit_shape opacity),

        blur = {
            enabled = $(emit_shape blur),
            size    = 6,
            passes  = 2,
        },

        shadow = {
            enabled = true,
            color   = "$(hypr_rgba base cc)",
        },
    },

    group = {
        col = {
            border_active   = "$(hypr_rgba border_active)",
            border_inactive = "$(hypr_rgba border)",
        },

        groupbar = {
            font_family = "$(emit_font ui)",
            font_size   = $(emit_font size),
            text_color  = "$(hypr_rgba on_surface)",
        },
    },

    misc = {
        font_family = "$(emit_font ui)",

        -- background_color is only honoured with the logo disabled.
        disable_hyprland_logo = true,
        background_color      = "$(hypr_rgba base)",
    },
})
LUA
}

emit_reload() {
    if ! emit_have_hyprland; then
        return 0
    fi
    run hyprctl reload >/dev/null || log_warn "hyprctl reload failed"
    return 0
}

emit_run "$@"
