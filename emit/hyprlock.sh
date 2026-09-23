#!/usr/bin/env bash
#
# hyprlock. SPECS.md §3.5.
#
# hyprlang has no include directive, so this emitter owns the whole file
# (SPECS.md §2.2). It is the lock screen when no shell backend provides one,
# which is what `othala.lock` runs by default, and it renders unconditionally
# for the same reason mako and fuzzel do.
#
# The lock screen is the one surface that must work when everything else is
# broken, so it stays deliberately plain: a background, a clock, a date and a
# password field. Nothing here runs a command that could hang the greeter.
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
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hyprlock.conf"
}

lock_rgba() {
    printf 'rgba(%s%s)' "$(emit_hex "$1")" "${2:-ff}"
}

emit_render() {
    local wallpaper blur radius gap
    wallpaper="$(emit_get .wallpaper.path '')"
    blur="$(emit_get .shape.blur false)"
    radius="$(emit_shape radius)"
    gap="$(emit_shape gap)"

    emit_header '#'
    cat <<CONF

general {
    hide_cursor = true
    ignore_empty_input = true
    immediate_render = true
}

auth {
    fingerprint:enabled = true
}

animations {
    enabled = true
    bezier = lockOut, 0.23, 1, 0.32, 1
    animation = fadeIn, 1, 3, lockOut
    animation = fadeOut, 1, 3, lockOut
}
CONF

    # The look's own wallpaper, dimmed so the clock stays readable over a
    # bright one. Without a wallpaper the background is the look's base
    # colour, which is always legible and never absent.
    if [ -n "$wallpaper" ]; then
        cat <<CONF

background {
    monitor =
    path = $wallpaper
    brightness = 0.55
    contrast = 0.95
    blur_passes = $([ "$blur" = true ] && printf 3 || printf 0)
    blur_size = 6
    vibrancy = 0.17
}
CONF
    else
        cat <<CONF

background {
    monitor =
    color = $(lock_rgba base)
}
CONF
    fi

    cat <<CONF

label {
    monitor =
    text = cmd[update:1000] date +"%H:%M"
    color = $(lock_rgba on_surface)
    font_size = 110
    font_family = $(emit_font ui)
    position = 0, 180
    halign = center
    valign = center
}

label {
    monitor =
    text = cmd[update:60000] date +"%A %-d %B"
    color = $(lock_rgba on_surface_dim)
    font_size = 20
    font_family = $(emit_font ui)
    position = 0, 100
    halign = center
    valign = center
}

input-field {
    monitor =
    size = 320, 56
    outline_thickness = $(emit_shape border)
    rounding = $radius
    dots_size = 0.25
    dots_spacing = 0.3
    dots_center = true
    outer_color = $(lock_rgba border)
    inner_color = $(lock_rgba surface)
    font_color = $(lock_rgba on_surface)
    font_family = $(emit_font ui)
    check_color = $(lock_rgba primary)
    fail_color = $(lock_rgba error)
    capslock_color = $(lock_rgba warning)
    placeholder_text = <span foreground="##$(emit_hex on_surface_dim)">Unlock</span>
    fail_text = <span foreground="##$(emit_hex error)">\$FAIL (\$ATTEMPTS)</span>
    fade_on_empty = false
    position = 0, -$((gap * 10))
    halign = center
    valign = center
}
CONF
}

# hyprlock reads its configuration when it starts, and it starts once per
# lock. Nothing to reload; the next lock is already the new look.
emit_reload() {
    :
}

emit_run "$@"
