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
if [ -d "$real_wallpapers" ]; then
    ln -s "$real_wallpapers" "$sandbox/.local/share/othala/wallpapers"
fi

failures=0
skipped=0
fail() {
    log_error "$*"
    failures=$((failures + 1))
}

render() {
    local look="$1"
    env -u HYPRLAND_INSTANCE_SIGNATURE \
        HOME="$sandbox" \
        XDG_RUNTIME_DIR="$sandbox/run" \
        TMUX_TMPDIR="$sandbox/tmux" \
        PATH="$PATH" \
        "$OTHALA_ROOT/bin/othala" look use "$look" >/dev/null 2>"$sandbox/err"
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
