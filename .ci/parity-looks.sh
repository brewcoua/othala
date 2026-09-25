#!/usr/bin/env bash
#
# Parity between the bash CLI and the Rust one for the look engine, while
# both exist (deleted at the cutover). Each scenario runs once with each CLI
# in the same throwaway HOME, and the two resulting trees must be identical
# apart from timestamps and what only one of them keeps (thumbnails, the
# Rust transaction journals and lock).
#
# Nothing here reaches the real HOME or the running session: HOME and every
# XDG directory point into the sandbox, and gsettings, hyprctl, makoctl,
# pgrep, pkill, bat and matugen are stubs. matugen answers with a fixed
# palette, so a look matched to its wallpaper is compared too, and the
# wallpapers are small generated images named after the manifest's ids.
set -eu

OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT

rust="${OTHALA_RUST_BIN:-$OTHALA_ROOT/cli/target/debug/othala}"
if [ -z "${OTHALA_RUST_BIN:-}" ]; then
    cargo build --quiet --locked --manifest-path "$OTHALA_ROOT/cli/Cargo.toml"
fi
bash_cli="$OTHALA_ROOT/bin/othala"

work="$(mktemp -d "${TMPDIR:-/tmp}/othala-parity.XXXXXX")"
trap 'rm -rf "$work"' EXIT
home="$work/home"
stubs="$work/stubs"
mkdir -p "$stubs"

for cmd in gsettings hyprctl makoctl pkill bat; do
    printf '#!/bin/sh\nexit 0\n' >"$stubs/$cmd"
done
printf '#!/bin/sh\nexit 1\n' >"$stubs/pgrep"
cat >"$stubs/matugen" <<'SH'
#!/bin/sh
# A fixed Material 3 palette, whatever the image.
c() { printf '"%s":{"dark":{"color":"%s"},"light":{"color":"%s"}}' "$1" "$2" "$3"; }
printf '{"colors":{'
c background '#101418' '#F7F9FF'; printf ,
c surface_container_low '#181C20' '#F1F4FA'; printf ,
c surface_container_high '#262A2F' '#E5E8EE'; printf ,
c surface_container_highest '#31353A' '#DFE3E8'; printf ,
c on_surface '#E0E2E8' '#181C20'; printf ,
c on_surface_variant '#C2C7CF' '#41474D'; printf ,
c primary '#9CCBFB' '#32628D'; printf ,
c on_primary '#003355' '#FFFFFF'; printf ,
c secondary '#B9C8DA' '#526070'; printf ,
c on_secondary '#243240' '#FFFFFF'; printf ,
c tertiary '#D4BEE6' '#6A5779'; printf ,
c tertiary_fixed_dim '#D4BEE6' '#D4BEE6'; printf ,
c error '#FFB4AB' '#BA1A1A'; printf ,
c on_error '#690005' '#FFFFFF'; printf ,
c outline_variant '#42474E' '#C2C7CF'
printf '}}\n'
SH
chmod +x "$stubs"/*

# A 1×1 PNG: enough for a thumbnail, and the same bytes every time.
png() {
    printf '\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82' >"$1"
    touch -d @1700000000 "$1"
}

fresh_home() {
    rm -rf "$home"
    mkdir -p "$home/.local/share/othala/wallpapers" "$home/.local/state/othala" \
        "$home/run" "$home/tmux" "$home/tmp" "$home/.librewolf/othala.default"
    local id
    for id in $(jq -r 'keys[]' "$OTHALA_ROOT/assets/wallpapers.json"); do
        png "$home/.local/share/othala/wallpapers/$id.png"
    done
    png "$home/elsewhere.png"
    printf 'minimal\n' >"$home/.local/state/othala/shell"
    cat >"$home/.librewolf/profiles.ini" <<'INI'
[Profile0]
Name=default
IsRelative=1
Path=othala.default
Default=1
INI
}

sandboxed() {
    env -i \
        HOME="$home" \
        USER="${USER:-othala}" \
        LANG=C.UTF-8 \
        PATH="$stubs:$PATH" \
        XDG_RUNTIME_DIR="$home/run" \
        TMUX_TMPDIR="$home/tmux" \
        TMPDIR="$home/tmp" \
        OTHALA_ROOT="$OTHALA_ROOT" \
        OTHALA_COLOR=never \
        "$@"
}

# The tree, with what legitimately differs taken out.
snapshot() {
    local dest="$1"
    rm -rf "$dest"
    cp -a "$home" "$dest"
    rm -rf "$dest/.local/state/othala/txn" "$dest/.local/state/othala/othala.lock" \
        "$dest/.cache/othala/thumbs" "$dest/tmp" "$dest/run" "$dest/tmux"
    find "$dest" -type f -exec sed -i -E \
        -e 's/(written: ).*/\1T/' \
        -e 's/("(applied|generated)_at": )"[^"]*"/\1"T"/' \
        -e 's/("thumb": )("[^"]*"|null)/\1"X"/' {} +
}

failures=0
scenario() {
    local label="$1"
    shift
    local impl cli
    for impl in bash rust; do
        cli="$bash_cli"
        [ "$impl" = rust ] && cli="$rust"
        fresh_home
        local step
        for step in "$@"; do
            # shellcheck disable=SC2086 # a step is a word list
            if ! sandboxed "$cli" look $step >"$work/$impl.out" 2>"$work/$impl.err"; then
                printf '%s (%s): look %s failed\n' "$label" "$impl" "$step" >&2
                sed 's/^/    /' "$work/$impl.err" >&2
                failures=$((failures + 1))
                return 0
            fi
        done
        snapshot "$work/$impl"
    done
    if diff -r "$work/bash" "$work/rust" >"$work/diff"; then
        printf 'ok: %s\n' "$label"
    else
        printf 'DIFF: %s\n' "$label" >&2
        sed 's/^/    /' "$work/diff" >&2
        failures=$((failures + 1))
    fi
}

looks=()
for dir in "$OTHALA_ROOT"/looks/*/; do
    looks+=("$(basename "$dir")")
done
for look in "${looks[@]}"; do
    scenario "use $look" "use $look"
done
first="${looks[0]}"
scenario "overrides" "use $first" "set shape.radius 4 colors.primary #ff0066" "set match_wallpaper false"
scenario "unset" "use $first" "set shape.radius 4 shape.gap 3" "unset shape.radius"
scenario "unset all" "use $first" "set shape.radius 4" "unset --all"
scenario "wallpaper" "use $first" "wallpaper $home/elsewhere.png" "reapply"
scenario "index" "use $first" "index"

if [ "$failures" -gt 0 ]; then
    printf 'error: %s scenario(s) differ\n' "$failures" >&2
    exit 1
fi
printf 'info: the bash and Rust look engines agree\n'
