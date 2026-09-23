# shellcheck shell=bash
#
# Shared by emit/gtk3.sh and emit/gtk4.sh. The two toolkits disagree about
# every colour name and agree about everything else, so the parts that would
# otherwise be copied twice live here.

# Papirus follows the look's variant. Anything else would leave a light look
# with dark icons on the first switch and no way to tell why.
gtk_icon_theme() {
    case "$(emit_get .variant dark)" in
    light) printf 'Papirus-Light' ;;
    *) printf 'Papirus-Dark' ;;
    esac
}

gtk_prefer_dark() {
    case "$(emit_get .variant dark)" in
    light) printf '0' ;;
    *) printf '1' ;;
    esac
}

gtk_color_scheme() {
    case "$(emit_get .variant dark)" in
    light) printf 'prefer-light' ;;
    *) printf 'prefer-dark' ;;
    esac
}

# A CSS comment banner, since emit_header takes a line prefix and CSS has no
# line comment.
gtk_css_header() {
    printf '/*\n'
    emit_header ' *'
    printf ' */\n'
}

# settings.ini is read once, at startup. The dconf keys are not: the portal
# broadcasts a change and every running GTK application repaints, which is the
# only live half of a GTK look switch. Writing both covers what is open now
# and what opens next.
gtk_gsettings_poke() {
    ensure_cmd gsettings || return 0
    local iface=org.gnome.desktop.interface
    run gsettings set "$iface" color-scheme "$(gtk_color_scheme)" 2>/dev/null || true
    run gsettings set "$iface" gtk-theme Adwaita 2>/dev/null || true
    run gsettings set "$iface" icon-theme "$(gtk_icon_theme)" 2>/dev/null || true
    run gsettings set "$iface" font-name "$(emit_font ui) $(emit_font size)" 2>/dev/null || true
    return 0
}
