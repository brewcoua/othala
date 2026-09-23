#!/usr/bin/env bash
#
# starship: the whole configuration. SPECS.md §2.2, §3.5.
#
# starship has no include mechanism, so the stowed config carries the shape
# and ends at an `# othala:palette` marker. This emitter copies everything
# above that marker and writes the active look's palette underneath;
# STARSHIP_CONFIG (set in conf.d/50-prompt.zsh) points at the result. No
# reload hook: the next prompt reads it.
set -eu

# shellcheck source-path=SCRIPTDIR/..
emit_self="$(readlink -f "$0")"
OTHALA_ROOT="${OTHALA_ROOT:-$(dirname "$(dirname "$emit_self")")}"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"
# shellcheck source=lib/emit.sh
. "$OTHALA_ROOT/lib/emit.sh"

othala_starship_source="$OTHALA_ROOT/stow/starship/.config/starship.toml"

emit_output() {
    printf '%s' "$OTHALA_GENERATED_DIR/starship.toml"
}

emit_render() {
    [ -r "$othala_starship_source" ] ||
        die "no starship config at $othala_starship_source"
    grep -q '^# othala:palette$' "$othala_starship_source" ||
        die "$othala_starship_source has no '# othala:palette' marker"

    emit_header '#'
    printf '\n'
    # Everything above the marker is the hand-written shape.
    sed -n '/^# othala:palette$/q;p' "$othala_starship_source"
    printf '[palettes.othala]\n'
    emit_query '.colors | to_entries[] | select(.key | startswith("ansi") | not) | "\(.key) = \"\(.value)\""'
}

emit_reload() {
    :
}

emit_run "$@"
