#!/usr/bin/env bash
#
# waybar, for the minimal backend. SPECS.md §3.5 and §6.2.
#
# This emitter lives inside the backend rather than in emit/, because nothing
# else here uses waybar: othala only runs it while minimal is the installed
# backend (lib/look.sh, look_emitters). Adding it needed no edit to emit/,
# which is the whole point of the backend abstraction.
#
# It owns two files. The stylesheet is GTK 3 CSS, which has @define-color but
# no var(), so a corner radius cannot be reached through a variable the way
# librewolf's can: the sheet is generated whole. config.jsonc carries only
# what the look decides — edge, height, spacing, margins — and includes the
# hand-written modules.jsonc that says what the bar shows.
set -eu

# shellcheck source-path=SCRIPTDIR/../../..
emit_self="$(readlink -f "$0")"
OTHALA_ROOT="${OTHALA_ROOT:-$(dirname "$(dirname "$(dirname "$(dirname "$emit_self")")")")}"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"
# shellcheck source=lib/emit.sh
. "$OTHALA_ROOT/lib/emit.sh"
# shellcheck source=lib/gtk.sh
. "$OTHALA_ROOT/lib/gtk.sh"

waybar_dir() {
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/waybar"
}

emit_output() {
    printf '%s\n' "$(waybar_dir)/config.jsonc" "$(waybar_dir)/style.css"
}

waybar_config() {
    local gap edge height top=0 bottom=0
    gap="$(emit_shape gap)"
    edge="$(emit_layout bar)"
    [ "$edge" = bottom ] || edge=top

    # The bar is as tall as the look is dense, and the gap it floats in is the
    # same one Hyprland puts between windows, so the bar and the tiling below
    # it share an edge rather than nearly sharing one.
    height=36
    [ "$(emit_layout density)" = compact ] && height=30
    if [ "$edge" = bottom ]; then
        bottom="$gap"
    else
        top="$gap"
    fi

    emit_header '//'
    cat <<JSON

{
  "include": ["$(waybar_dir)/modules.jsonc"],
  "layer": "top",
  "position": "$edge",
  "height": $height,
  "spacing": $gap,
  "margin-top": $top,
  "margin-bottom": $bottom,
  "margin-left": $((gap * 2)),
  "margin-right": $((gap * 2))
}
JSON
}

waybar_style() {
    local gap radius inner
    gap="$(emit_shape gap)"
    radius="$(emit_shape radius)"

    # A pill inside a rounded group looks wrong at the same radius as the
    # group: it has to curve less than the edge it sits against.
    inner=$((radius - 4))
    [ "$inner" -ge 2 ] || inner="$radius"

    gtk_css_header
    cat <<CSS

@define-color base $(emit_color base);
@define-color surface $(emit_color surface);
@define-color surface_alt $(emit_color surface_alt);
@define-color overlay $(emit_color overlay);
@define-color on_surface $(emit_color on_surface);
@define-color on_surface_dim $(emit_color on_surface_dim);
@define-color primary $(emit_color primary);
@define-color on_primary $(emit_color on_primary);
@define-color accent $(emit_color accent);
@define-color success $(emit_color success);
@define-color warning $(emit_color warning);
@define-color error $(emit_color error);
@define-color on_error $(emit_color on_error);
@define-color border $(emit_color border);
@define-color border_active $(emit_color border_active);

* {
    border: none;
    border-radius: 0;
    font-family: "$(emit_font ui)";
    font-size: $(emit_font size)px;
    min-height: 0;
}

/* The window itself stays transparent: each group draws its own surface, so
   the bar reads as a row of floating pills rather than one bar. */
window#waybar {
    background: transparent;
    color: @on_surface;
}

window#waybar.hidden {
    opacity: 0.2;
}

.modules-left,
.modules-center,
.modules-right {
    background: alpha(@surface, $(emit_shape opacity));
    border: $(emit_shape border)px solid @border;
    border-radius: ${radius}px;
    padding: 0 $((gap / 2 + 2))px;
}

#workspaces button,
#submap,
#window,
#tray,
#pulseaudio,
#backlight,
#network,
#battery,
#clock {
    padding: 0 ${gap}px;
    color: @on_surface;
    background: transparent;
}

#workspaces button {
    padding: 0 $((gap + 2))px;
    color: @on_surface_dim;
}

#workspaces button:hover {
    color: @on_surface;
    box-shadow: inset 0 -2px @border_active;
}

#workspaces button.active {
    color: @on_primary;
    background: @primary;
    border-radius: ${inner}px;
}

#workspaces button.urgent {
    color: @on_error;
    background: @error;
}

#submap {
    color: @accent;
}

#window {
    color: @on_surface_dim;
}

#clock {
    color: @on_surface;
}

#battery.warning {
    color: @warning;
}

#battery.critical {
    color: @error;
}

#battery.charging {
    color: @success;
}

#pulseaudio.muted,
#network.disconnected {
    color: @on_surface_dim;
}

tooltip {
    background: @surface_alt;
    border: $(emit_shape border)px solid @border;
    border-radius: ${radius}px;
}

tooltip label {
    color: @on_surface;
    padding: ${gap}px;
}
CSS
}

emit_render() {
    case "$(basename "$1")" in
    config.jsonc) waybar_config ;;
    style.css) waybar_style ;;
    *) die "waybar: nothing to render for $1" ;;
    esac
}

# waybar rereads both files on SIGUSR2, which is why the bar does not blink
# when a look changes under it.
emit_reload() {
    pgrep -x waybar >/dev/null 2>&1 || return 0
    pkill -x -USR2 waybar || true
}

emit_run "$@"
