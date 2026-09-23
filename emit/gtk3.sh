#!/usr/bin/env bash
#
# GTK 3: colours, fonts and window corners. SPECS.md §3.5.
#
# settings.ini has no include mechanism, so this emitter owns both files GTK 3
# reads out of ~/.config/gtk-3.0 (the "generated" category in SPECS.md §2.2).
# Colours reach GTK as @define-color overrides of Adwaita's own names rather
# than as a vendored theme: no asset to carry, and every GTK 3 application
# that respects the theme picks them up.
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

gtk3_dir() {
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/gtk-3.0"
}

emit_output() {
    printf '%s\n' "$(gtk3_dir)/settings.ini" "$(gtk3_dir)/gtk.css"
}

emit_render() {
    case "$(basename "$1")" in
    settings.ini) gtk3_settings ;;
    gtk.css) gtk3_css ;;
    *) die "gtk3: nothing to render for $1" ;;
    esac
}

gtk3_settings() {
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

gtk3_css() {
    local radius
    radius="$(emit_shape radius)"

    gtk_css_header
    cat <<CSS

@define-color theme_bg_color $(emit_color surface);
@define-color theme_fg_color $(emit_color on_surface);
@define-color theme_base_color $(emit_color base);
@define-color theme_text_color $(emit_color on_surface);
@define-color theme_selected_bg_color $(emit_color primary);
@define-color theme_selected_fg_color $(emit_color on_primary);

@define-color insensitive_bg_color $(emit_color surface_alt);
@define-color insensitive_fg_color $(emit_color on_surface_dim);
@define-color insensitive_base_color $(emit_color surface);

@define-color theme_unfocused_bg_color $(emit_color surface);
@define-color theme_unfocused_fg_color $(emit_color on_surface_dim);
@define-color theme_unfocused_base_color $(emit_color base);
@define-color theme_unfocused_text_color $(emit_color on_surface);
@define-color theme_unfocused_selected_bg_color $(emit_color overlay);
@define-color theme_unfocused_selected_fg_color $(emit_color on_surface);

@define-color borders $(emit_color border);
@define-color unfocused_borders $(emit_color border);
@define-color wm_bg $(emit_color surface);
@define-color wm_border $(emit_color border);
@define-color wm_border_unfocused $(emit_color border);

@define-color warning_color $(emit_color warning);
@define-color error_color $(emit_color error);
@define-color success_color $(emit_color success);

@define-color link_color $(emit_color primary);
@define-color link_visited_color $(emit_color accent);

/* Client-side decorations, so a GTK window rounds like every other one. */
decoration {
    border-radius: ${radius}px ${radius}px 0 0;
}
CSS
}

emit_reload() {
    gtk_gsettings_poke
}

emit_run "$@"
