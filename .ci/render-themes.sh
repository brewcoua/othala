#!/usr/bin/env bash
#
# Render every emitter against every shipped preset (SPECS.md §12), into a throwaway
# HOME so nothing on this machine changes. This is the check that catches an
# emitter which only works for the preset its author had applied.
#
# Every program a reload would reach (gsettings, hyprctl, makoctl, pkill, qdbus6,
# plasma-apply-*, pgrep, bat) is a stub earlier on PATH, so a running session, its dconf
# database and its tmux or Neovim are never touched.
set -eu

# shellcheck source-path=SCRIPTDIR/..
OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT
# shellcheck source=.ci/lib.sh
. "$OTHALA_ROOT/.ci/lib.sh"

require_cmd jq

othala="$(find_othala)"

# KDE wallpaper packages, <id>/contents/images/<file>, where othala assets puts them.
real_wallpapers="${XDG_DATA_HOME:-$HOME/.local/share}/wallpapers"
sandbox="$(mktemp -d "${TMPDIR:-/tmp}/othala-render.XXXXXX")"
trap 'rm -rf "$sandbox"' EXIT

mkdir -p "$sandbox/.local/share/othala" "$sandbox/.local/state/othala" "$sandbox/run" \
    "$sandbox/tmux" "$sandbox/stubs"
for cmd in gsettings hyprctl makoctl pkill bat qdbus6 plasma-apply-colorscheme plasma-apply-wallpaperimage; do
    printf '#!/bin/sh\nexit 0\n' >"$sandbox/stubs/$cmd"
done
printf '#!/bin/sh\nexit 1\n' >"$sandbox/stubs/pgrep"
chmod +x "$sandbox/stubs"/*

# The librewolf emitter writes into every profile profiles.ini names, and does
# nothing at all when there is none. A sandbox profile is what makes the
# emitter run here rather than quietly render zero files.
mkdir -p "$sandbox/.librewolf/othala.default"
cat >"$sandbox/.librewolf/profiles.ini" <<'INI'
[Profile0]
Name=default
IsRelative=1
Path=othala.default
Default=1
INI
# Copies, not a link: othala refuses a path that leads out of the sandbox's
# home, and the presets need a handful of images at most.
mkdir -p "$sandbox/.local/share/wallpapers"
if [ -d "$real_wallpapers" ]; then
    for id in $(jq -r '.wallpaper // empty' "$OTHALA_ROOT"/presets/*/preset.json | sort -u); do
        [ -d "$real_wallpapers/$id/contents/images" ] && cp -r "$real_wallpapers/$id" "$sandbox/.local/share/wallpapers/"
    done
fi

# bat compiles its theme into a cache rather than reading it, so a malformed
# one surfaces far from the change that caused it. xmllint is the cheapest way
# to catch it here; without it the theme is still checked structurally.
have_xmllint=0
if ensure_cmd xmllint; then
    have_xmllint=1
else
    log_warn "xmllint is absent: the bat theme is checked structurally only"
fi

failures=0
skipped=0
fail() {
    log_error "$*"
    failures=$((failures + 1))
}

# Everything that touches the sandbox goes through here, so no run can reach
# the real HOME by forgetting one variable.
sandboxed() {
    env -i \
        HOME="$sandbox" \
        USER="${USER:-othala}" \
        LANG=C.UTF-8 \
        XDG_RUNTIME_DIR="$sandbox/run" \
        TMUX_TMPDIR="$sandbox/tmux" \
        PATH="$sandbox/stubs:$PATH" \
        OTHALA_ROOT="$OTHALA_ROOT" \
        OTHALA_COLOR=never \
        "$@"
}

render() {
    sandboxed "$othala" preset use "$1" >/dev/null 2>"$sandbox/err"
}

check_output() {
    local theme="$1" file="$2" description="$3"
    if [ ! -s "$file" ]; then
        fail "$theme: $description is missing or empty ($file)"
        return 1
    fi
    return 0
}

for theme_file in "$OTHALA_ROOT"/presets/*/preset.json; do
    [ -e "$theme_file" ] || continue
    theme="$(basename "$(dirname "$theme_file")")"

    if [ "$(jq -r '.match_wallpaper // false' "$theme_file")" = true ]; then
        wallpaper="$(jq -r '.wallpaper // empty' "$theme_file")"
        if ! ensure_cmd matugen || [ ! -d "$real_wallpapers" ] ||
            ! compgen -G "$sandbox/.local/share/wallpapers/$wallpaper/contents/images/*" >/dev/null; then
            log_warn "$theme: skipped, matching colours to a wallpaper needs matugen and $wallpaper installed"
            skipped=$((skipped + 1))
            continue
        fi
    fi

    if ! render "$theme"; then
        fail "$theme: othala preset use failed"
        sed 's/^/    /' "$sandbox/err" >&2
        continue
    fi

    generated="$sandbox/.local/state/othala/generated"
    check_output "$theme" "$generated/foot.ini" "foot fragment" &&
        for prefix in regular bright; do
            count="$(grep -cE "^${prefix}[0-7]=" "$generated/foot.ini" || true)"
            [ "$count" = 8 ] || fail "$theme: foot fragment has $count $prefix colours, expected 8"
        done

    check_output "$theme" "$generated/theme.lua" "Neovim fragment" && {
        roles="$(grep -cE '^ +[a-z0-9_]+ = "#' "$generated/theme.lua" || true)"
        [ "$roles" = 34 ] || fail "$theme: Neovim fragment has $roles roles, expected 34"
    }

    check_output "$theme" "$generated/tmux.conf" "tmux fragment"
    check_output "$theme" "$generated/hypr-theme.lua" "Hyprland fragment"
    check_output "$theme" "$generated/starship.toml" "starship configuration"
    check_output "$theme" "$sandbox/.config/hypr/hyprpaper.conf" "hyprpaper configuration"

    # Plasma reads r,g,b in decimal, so a hex digit that slipped through
    # shows up as a line that is not three numbers. Both names carry the same
    # colours, or the alternating apply would repaint with a different scheme.
    for name in Othala OthalaAlt; do
        scheme="$sandbox/.local/share/color-schemes/$name.colors"
        check_output "$theme" "$scheme" "Plasma colour scheme $name" && {
            groups="$(grep -c '^\[' "$scheme" || true)"
            [ "$groups" = 13 ] || fail "$theme: $name has $groups groups, expected 13"
            bad="$(grep -E '^(Background|Foreground|Decoration)[A-Za-z]+=' "$scheme" | grep -cvE '=[0-9]{1,3},[0-9]{1,3},[0-9]{1,3}$' || true)"
            [ "$bad" = 0 ] || fail "$theme: $name has $bad colours that are not r,g,b"
            grep -qx "Name=$name" "$scheme" || fail "$theme: $name.colors is not named $name"
        }
    done
    cmp -s <(sed -n '/^\[Colors:Button\]/,/^\[General\]/p' "$sandbox/.local/share/color-schemes/Othala.colors") \
        <(sed -n '/^\[Colors:Button\]/,/^\[General\]/p' "$sandbox/.local/share/color-schemes/OthalaAlt.colors") ||
        fail "$theme: Othala and OthalaAlt differ in their colours"
    check_output "$theme" "$sandbox/.config/kdeglobals" "kdeglobals"
    check_output "$theme" "$sandbox/.config/kcminputrc" "kcminputrc"

    for version in 3 4; do
        check_output "$theme" "$sandbox/.config/gtk-$version.0/settings.ini" "GTK $version settings"
        check_output "$theme" "$sandbox/.config/gtk-$version.0/gtk.css" "GTK $version stylesheet"
    done

    # The Qt palette is positional: twenty colours in QPalette::ColorRole
    # order, with nothing in the file to say which is which. A line of the
    # wrong length recolours widgets at random rather than failing.
    for version in 5 6; do
        check_output "$theme" "$sandbox/.config/qt${version}ct/qt${version}ct.conf" "qt${version}ct configuration"
        palette="$sandbox/.config/qt${version}ct/colors/othala.conf"
        check_output "$theme" "$palette" "qt${version}ct palette" && {
            while IFS= read -r line; do
                count="$(printf '%s' "${line#*=}" | tr ',' '\n' | grep -c '^#[0-9a-f]\{8\}$' || true)"
                [ "$count" = 20 ] || fail "$theme: qt${version}ct ${line%%=*} has $count colours, expected 20"
            done < <(grep -E '^(active|inactive|disabled)_colors=' "$palette")
        }
    done

    # btop and bat both find their theme by name in a directory they own, so
    # what matters is that the file is there, complete, and called othala.
    btop_theme="$sandbox/.config/btop/themes/othala.theme"
    check_output "$theme" "$btop_theme" "btop theme" && {
        keys="$(grep -cE '^theme\[[a-z_]+\]="#[0-9a-f]{6}"$' "$btop_theme" || true)"
        [ "$keys" = 42 ] || fail "$theme: btop theme has $keys keys, expected 42"
    }

    tmtheme="$sandbox/.config/bat/themes/othala.tmTheme"
    check_output "$theme" "$tmtheme" "bat theme" && {
        grep -q '<key>name</key><string>othala</string>' "$tmtheme" ||
            fail "$theme: bat theme is not named othala, so --theme=othala finds nothing"
        [ "$(tail -n 1 "$tmtheme")" = "</plist>" ] ||
            fail "$theme: bat theme is truncated"
        if [ "$have_xmllint" = 1 ]; then
            xmllint --noout "$tmtheme" 2>"$sandbox/err" ||
                fail "$theme: bat theme is not well-formed XML"
        fi
    }

    chrome="$sandbox/.librewolf/othala.default/chrome/userChrome.css"
    check_output "$theme" "$chrome" "LibreWolf stylesheet" && {
        roles="$(grep -cE '^  --othala-[a-z0-9-]+: #' "$chrome" || true)"
        [ "$roles" = 34 ] || fail "$theme: LibreWolf stylesheet has $roles colours, expected 34"
        grep -q "^@import url(\"file://$sandbox/.librewolf/chrome.css\");$" "$chrome" ||
            fail "$theme: LibreWolf stylesheet does not import the hand-written chrome.css"
    }

    # jsoncpp reads // comments and jq does not, so drop the banner before
    # asking whether the rest is well-formed JSON.
    while IFS= read -r -d '' output; do
        grep -v '^//' "$output" | jq -e . >/dev/null 2>&1 ||
            fail "$theme: ${output#"$sandbox/"} is not valid JSON"
    done < <(find "$sandbox/.config" -name '*.jsonc' -print0)

    "$OTHALA_ROOT/.ci/check-lua.sh" "$generated/theme.lua" "$generated/hypr-theme.lua" ||
        fail "$theme: a generated Lua fragment does not parse"

    if ensure_cmd starship; then
        STARSHIP_CONFIG="$generated/starship.toml" starship print-config >/dev/null 2>&1 ||
            fail "$theme: starship rejects the generated configuration"
    fi

    [ "$failures" -eq 0 ] && log_info "$theme: rendered"
done

if [ "$failures" -gt 0 ]; then
    log_error "$failures problem(s) rendering themes"
    exit 1
fi
if [ "$skipped" -gt 0 ]; then
    log_info "every theme renders through every emitter ($skipped skipped)"
else
    log_info "every theme renders through every emitter"
fi
