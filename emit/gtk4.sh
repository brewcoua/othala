#!/usr/bin/env bash
#
# GTK 4 and libadwaita: colours and fonts. SPECS.md §3.5.
#
# Same shape as emit/gtk3.sh, different vocabulary: libadwaita names its
# colours after the widget that wears them rather than after a palette slot,
# and overriding those names is the supported way to recolour an application
# that has not opted into a theme.
#
# Corner radius is deliberately absent. libadwaita hard-codes its radii in the
# stylesheet and exposes no colour-like override for them, so there is nothing
# to write here that would not be a guess at a selector.
set -eu

# shellcheck source-path=SCRIPTDIR/..
emit_self="$(readlink -f "$0")"
OTHALA_ROOT="${OTHALA_ROOT:-$(dirname "$(dirname "$emit_self")")}"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"
# shellcheck source=lib/emit.sh
. "$OTHALA_ROOT/lib/emit.sh"
# shellcheck source=lib/gtk.sh
. "$OTHALA_ROOT/lib/gtk.sh"

gtk4_dir() {
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/gtk-4.0"
}

emit_output() {
    printf '%s\n' "$(gtk4_dir)/settings.ini" "$(gtk4_dir)/gtk.css"
}

emit_render() {
    case "$(basename "$1")" in
    settings.ini) gtk4_settings ;;
    gtk.css) gtk4_css ;;
    *) die "gtk4: nothing to render for $1" ;;
    esac
}

gtk4_settings() {
    emit_header '#'
    cat <<INI

[Settings]
gtk-theme-name=Adwaita
gtk-icon-theme-name=$(emit_icon_theme)
gtk-font-name=$(emit_font ui) $(emit_font size)
gtk-application-prefer-dark-theme=$(gtk_prefer_dark)
gtk-enable-animations=true
gtk-xft-antialias=1
gtk-xft-hinting=1
gtk-xft-hintstyle=hintslight
gtk-xft-rgba=rgb
INI
}

gtk4_css() {
    gtk_css_header
    cat <<CSS

@define-color window_bg_color $(emit_color surface);
@define-color window_fg_color $(emit_color on_surface);
@define-color view_bg_color $(emit_color base);
@define-color view_fg_color $(emit_color on_surface);

@define-color headerbar_bg_color $(emit_color surface_alt);
@define-color headerbar_fg_color $(emit_color on_surface);
@define-color headerbar_border_color $(emit_color border);
@define-color headerbar_backdrop_color $(emit_color surface);
@define-color headerbar_shade_color $(emit_color border);

@define-color sidebar_bg_color $(emit_color surface_alt);
@define-color sidebar_fg_color $(emit_color on_surface);
@define-color sidebar_backdrop_color $(emit_color surface);
@define-color sidebar_shade_color $(emit_color border);
@define-color secondary_sidebar_bg_color $(emit_color surface);
@define-color secondary_sidebar_fg_color $(emit_color on_surface);
@define-color secondary_sidebar_backdrop_color $(emit_color surface);
@define-color secondary_sidebar_shade_color $(emit_color border);

@define-color card_bg_color $(emit_color surface_alt);
@define-color card_fg_color $(emit_color on_surface);
@define-color card_shade_color $(emit_color border);
@define-color dialog_bg_color $(emit_color surface);
@define-color dialog_fg_color $(emit_color on_surface);
@define-color popover_bg_color $(emit_color overlay);
@define-color popover_fg_color $(emit_color on_surface);
@define-color popover_shade_color $(emit_color border);
@define-color thumbnail_bg_color $(emit_color surface_alt);
@define-color thumbnail_fg_color $(emit_color on_surface);

@define-color shade_color $(emit_color border);
@define-color scrollbar_outline_color $(emit_color border);

@define-color accent_bg_color $(emit_color primary);
@define-color accent_fg_color $(emit_color on_primary);
@define-color accent_color $(emit_color primary);

@define-color destructive_bg_color $(emit_color error);
@define-color destructive_fg_color $(emit_color on_error);
@define-color destructive_color $(emit_color error);
@define-color error_bg_color $(emit_color error);
@define-color error_fg_color $(emit_color on_error);
@define-color error_color $(emit_color error);
@define-color warning_bg_color $(emit_color warning);
@define-color warning_fg_color $(emit_color on_primary);
@define-color warning_color $(emit_color warning);
@define-color success_bg_color $(emit_color success);
@define-color success_fg_color $(emit_color on_primary);
@define-color success_color $(emit_color success);
CSS
}

emit_reload() {
    gtk_gsettings_poke
}

emit_run "$@"
