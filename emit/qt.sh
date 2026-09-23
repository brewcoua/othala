#!/usr/bin/env bash
#
# Qt 5 and Qt 6, through qt5ct/qt6ct. SPECS.md §3.5.
#
# Qt has no theme file format that a palette can be poured into, so the route
# is the platform theme plugin: style Fusion, which draws every widget from
# the palette, plus a custom palette written as a qt5ct colour scheme. That
# keeps the promise in SPECS.md §1 — a Kvantum theme would mean vendoring SVGs
# to recolour, which is the kind of dependency this repository exists without.
#
# Both toolkits are written even though the desktop is Qt 6. The file is small,
# and QT_QPA_PLATFORMTHEME names exactly one plugin: a Qt 5 application only
# picks its palette up when that variable is set to qt5ct for it, and it should
# find a palette waiting when it is.
#
# Fonts are deliberately absent. qt5ct and qt6ct serialise them as
# @Variant(...) QDataStream blobs, which cannot be written by hand in any way
# that survives a Qt version bump; Qt applications therefore use the fontconfig
# default rather than the look's UI font.
set -eu

# shellcheck source-path=SCRIPTDIR/..
emit_self="$(readlink -f "$0")"
OTHALA_ROOT="${OTHALA_ROOT:-$(dirname "$(dirname "$emit_self")")}"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"
# shellcheck source=lib/emit.sh
. "$OTHALA_ROOT/lib/emit.sh"

qt_config_dir() {
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/$1"
}

emit_output() {
    local tool
    for tool in qt5ct qt6ct; do
        printf '%s\n' \
            "$(qt_config_dir "$tool")/$tool.conf" \
            "$(qt_config_dir "$tool")/colors/othala.conf"
    done
}

emit_render() {
    case "$1" in
    */qt5ct/qt5ct.conf) qt_settings qt5ct ;;
    */qt6ct/qt6ct.conf) qt_settings qt6ct ;;
    */colors/othala.conf) qt_scheme ;;
    *) die "qt: nothing to render for $1" ;;
    esac
}

qt_icon_theme() {
    case "$(emit_get .variant dark)" in
    light) printf 'Papirus-Light' ;;
    *) printf 'Papirus-Dark' ;;
    esac
}

qt_settings() {
    local tool="$1"
    emit_header '#'
    cat <<INI

[Appearance]
style=Fusion
icon_theme=$(qt_icon_theme)
standard_dialogs=default
custom_palette=true
color_scheme_path=$(qt_config_dir "$tool")/colors/othala.conf

[Interface]
dialog_buttons_have_icons=1
menus_have_icons=true
toolbutton_style=4
underline_shortcut=1
INI
}

# Qt wants #aarrggbb, and the palette is positional: twenty roles in
# QPalette::ColorRole order, and the reader trusts the order rather than any
# name. Adding or reordering an entry here silently recolours something else.
# Written without spaces after the commas, the way qt5ct writes it itself:
# QSettings splits the list on commas and keeps whatever surrounds them.
qt_argb() {
    printf '#ff%s' "$(emit_hex "$1")"
}

qt_palette() {
    local role out=""
    for role in "$@"; do
        out="$out,$(qt_argb "$role")"
    done
    printf '%s' "${out#,}"
}

qt_scheme() {
    emit_header '#'
    printf '\n[ColorScheme]\n'

    # WindowText, Button, Light, Midlight, Dark, Mid, Text, BrightText,
    # ButtonText, Base, Window, Shadow, Highlight, HighlightedText, Link,
    # LinkVisited, AlternateBase, NoRole, ToolTipBase, ToolTipText.
    printf 'active_colors=%s\n' "$(qt_palette \
        on_surface surface_alt overlay surface_alt base border \
        on_surface ansi15 on_surface base surface base \
        primary on_primary primary accent surface_alt base \
        overlay on_surface)"

    printf 'inactive_colors=%s\n' "$(qt_palette \
        on_surface surface_alt overlay surface_alt base border \
        on_surface ansi15 on_surface base surface base \
        overlay on_surface primary accent surface_alt base \
        overlay on_surface)"

    printf 'disabled_colors=%s\n' "$(qt_palette \
        on_surface_dim surface_alt overlay surface_alt base border \
        on_surface_dim ansi15 on_surface_dim surface surface base \
        surface_alt on_surface_dim on_surface_dim on_surface_dim surface_alt base \
        overlay on_surface_dim)"
}

# Nothing to fire. Qt offers no way to push a palette into a running process,
# and qt5ct's own Apply button only rewrites these files. An application picks
# the new look up when it next starts.
emit_reload() {
    :
}

emit_run "$@"
