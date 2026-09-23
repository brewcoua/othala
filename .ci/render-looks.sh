#!/usr/bin/env bash
#
# Render every emitter against every look (SPECS.md §12), into a throwaway
# HOME so nothing on this machine changes. This is the check that catches an
# emitter which only works for the look its author had applied.
#
# Reload hooks are pointed at the same throwaway directories, so a running
# tmux, Neovim or Hyprland is never touched.
set -eu

# shellcheck source-path=SCRIPTDIR/..
OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"
# shellcheck source=lib/look.sh
. "$OTHALA_ROOT/lib/look.sh"

require_cmd jq

real_wallpapers="$OTHALA_DATA_DIR/wallpapers"
sandbox="$(mktemp -d "${TMPDIR:-/tmp}/othala-render.XXXXXX")"
trap 'rm -rf "$sandbox"' EXIT

mkdir -p "$sandbox/.local/share/othala" "$sandbox/run" "$sandbox/tmux"

# emit/librewolf.sh writes into every profile profiles.ini names, and does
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
if [ -d "$real_wallpapers" ]; then
    ln -s "$real_wallpapers" "$sandbox/.local/share/othala/wallpapers"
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
    env -u HYPRLAND_INSTANCE_SIGNATURE \
        HOME="$sandbox" \
        XDG_RUNTIME_DIR="$sandbox/run" \
        TMUX_TMPDIR="$sandbox/tmux" \
        PATH="$PATH" \
        "$@"
}

render() {
    sandboxed "$OTHALA_ROOT/bin/othala" look use "$1" >/dev/null 2>"$sandbox/err"
}

check_output() {
    local look="$1" file="$2" description="$3"
    if [ ! -s "$file" ]; then
        fail "$look: $description is missing or empty ($file)"
        return 1
    fi
    return 0
}

for look_file in "$OTHALA_ROOT"/looks/*/look.json; do
    [ -e "$look_file" ] || continue
    look="$(basename "$(dirname "$look_file")")"

    if [ "$(jq -r '.match_wallpaper // false' "$look_file")" = true ]; then
        wallpaper="$(jq -r '.wallpaper // empty' "$look_file")"
        if ! ensure_cmd matugen || [ ! -d "$real_wallpapers" ] ||
            ! compgen -G "$real_wallpapers/$wallpaper.*" >/dev/null; then
            log_warn "$look: skipped, matching colours to a wallpaper needs matugen and $wallpaper installed"
            skipped=$((skipped + 1))
            continue
        fi
    fi

    if ! render "$look"; then
        fail "$look: othala look use failed"
        sed 's/^/    /' "$sandbox/err" >&2
        continue
    fi

    generated="$sandbox/.local/state/othala/generated"
    check_output "$look" "$generated/foot.ini" "foot fragment" &&
        for prefix in regular bright; do
            count="$(grep -cE "^${prefix}[0-7]=" "$generated/foot.ini" || true)"
            [ "$count" = 8 ] || fail "$look: foot fragment has $count $prefix colours, expected 8"
        done

    check_output "$look" "$generated/look.lua" "Neovim fragment" && {
        roles="$(grep -cE '^ +[a-z0-9_]+ = "#' "$generated/look.lua" || true)"
        [ "$roles" = 34 ] || fail "$look: Neovim fragment has $roles roles, expected 34"
    }

    check_output "$look" "$generated/tmux.conf" "tmux fragment"
    check_output "$look" "$generated/hypr-look.lua" "Hyprland fragment"
    check_output "$look" "$generated/starship.toml" "starship configuration"
    check_output "$look" "$sandbox/.config/hypr/hyprpaper.conf" "hyprpaper configuration"

    for version in 3 4; do
        check_output "$look" "$sandbox/.config/gtk-$version.0/settings.ini" "GTK $version settings"
        check_output "$look" "$sandbox/.config/gtk-$version.0/gtk.css" "GTK $version stylesheet"
    done

    # The Qt palette is positional: twenty colours in QPalette::ColorRole
    # order, with nothing in the file to say which is which. A line of the
    # wrong length recolours widgets at random rather than failing.
    for version in 5 6; do
        check_output "$look" "$sandbox/.config/qt${version}ct/qt${version}ct.conf" "qt${version}ct configuration"
        palette="$sandbox/.config/qt${version}ct/colors/othala.conf"
        check_output "$look" "$palette" "qt${version}ct palette" && {
            while IFS= read -r line; do
                count="$(printf '%s' "${line#*=}" | tr ',' '\n' | grep -c '^#[0-9a-f]\{8\}$' || true)"
                [ "$count" = 20 ] || fail "$look: qt${version}ct ${line%%=*} has $count colours, expected 20"
            done < <(grep -E '^(active|inactive|disabled)_colors=' "$palette")
        }
    done

    # btop and bat both find their theme by name in a directory they own, so
    # what matters is that the file is there, complete, and called othala.
    theme="$sandbox/.config/btop/themes/othala.theme"
    check_output "$look" "$theme" "btop theme" && {
        keys="$(grep -cE '^theme\[[a-z_]+\]="#[0-9a-f]{6}"$' "$theme" || true)"
        [ "$keys" = 42 ] || fail "$look: btop theme has $keys keys, expected 42"
    }

    tmtheme="$sandbox/.config/bat/themes/othala.tmTheme"
    check_output "$look" "$tmtheme" "bat theme" && {
        grep -q '<key>name</key><string>othala</string>' "$tmtheme" ||
            fail "$look: bat theme is not named othala, so --theme=othala finds nothing"
        [ "$(tail -n 1 "$tmtheme")" = "</plist>" ] ||
            fail "$look: bat theme is truncated"
        if [ "$have_xmllint" = 1 ]; then
            xmllint --noout "$tmtheme" 2>"$sandbox/err" ||
                fail "$look: bat theme is not well-formed XML"
        fi
    }

    chrome="$sandbox/.librewolf/othala.default/chrome/userChrome.css"
    check_output "$look" "$chrome" "LibreWolf stylesheet" && {
        roles="$(grep -cE '^  --othala-[a-z0-9-]+: #' "$chrome" || true)"
        [ "$roles" = 34 ] || fail "$look: LibreWolf stylesheet has $roles colours, expected 34"
        grep -q "^@import url(\"file://$sandbox/.librewolf/chrome.css\");$" "$chrome" ||
            fail "$look: LibreWolf stylesheet does not import the hand-written chrome.css"
    }

    # A shell backend may ship emitters of its own, and othala runs those only
    # while that backend is installed (SPECS.md §6.2). Run them directly here:
    # a look is not allowed to be unrenderable under a backend nobody happens
    # to have installed on the machine running the check.
    for emitter in "$OTHALA_ROOT"/shells/*/emit/*.sh; do
        [ -e "$emitter" ] || continue
        backend="$(basename "$(dirname "$(dirname "$emitter")")")"
        if ! sandboxed "$emitter" emit "$generated/../look.json" >/dev/null 2>"$sandbox/err"; then
            fail "$look: the $backend emitter $(basename "$emitter") failed"
            sed 's/^/    /' "$sandbox/err" >&2
            continue
        fi
        while IFS= read -r output || [ -n "$output" ]; do
            [ -n "$output" ] || continue
            check_output "$look" "$output" "$backend $(basename "$output")" || continue
            # jsoncpp reads // comments and jq does not, so drop the banner
            # before asking whether the rest is well-formed JSON.
            case "$output" in
            *.jsonc)
                grep -v '^//' "$output" | jq -e . >/dev/null 2>&1 ||
                    fail "$look: $backend $(basename "$output") is not valid JSON"
                ;;
            esac
        done < <(sandboxed "$emitter" output)
    done

    "$OTHALA_ROOT/.ci/check-lua.sh" "$generated/look.lua" "$generated/hypr-look.lua" ||
        fail "$look: a generated Lua fragment does not parse"

    if ensure_cmd starship; then
        STARSHIP_CONFIG="$generated/starship.toml" starship print-config >/dev/null 2>&1 ||
            fail "$look: starship rejects the generated configuration"
    fi

    [ "$failures" -eq 0 ] && log_info "$look: rendered"
done

if [ "$failures" -gt 0 ]; then
    log_error "$failures problem(s) rendering looks"
    exit 1
fi
if [ "$skipped" -gt 0 ]; then
    log_info "every look renders through every emitter ($skipped skipped)"
else
    log_info "every look renders through every emitter"
fi
