#!/usr/bin/env bash
#
# Neovim: the colour table read by stow/nvim/.config/nvim/lua/look.lua.
# SPECS.md §3.5.
#
# Reloaded into every listening instance, because an editor open across a
# look switch is the most visible place for a stale palette.
set -eu

# shellcheck source-path=SCRIPTDIR/..
emit_self="$(readlink -f "$0")"
OTHALA_ROOT="${OTHALA_ROOT:-$(dirname "$(dirname "$emit_self")")}"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"
# shellcheck source=lib/emit.sh
. "$OTHALA_ROOT/lib/emit.sh"

emit_output() {
    printf '%s' "$OTHALA_GENERATED_DIR/look.lua"
}

emit_render() {
    emit_header '--'
    printf '\nreturn {\n'
    printf '    variant = "%s",\n' "$(emit_get .variant)"
    printf '    roles = {\n'
    emit_query '.colors | to_entries[] | "        \(.key) = \"\(.value)\","'
    printf '    },\n}\n'
}

emit_reload() {
    local socket
    ensure_cmd nvim || return 0

    # Neovim names its socket $XDG_RUNTIME_DIR/nvim.<pid>.<n>; older versions
    # and $TMPDIR fallbacks use a directory instead.
    for socket in "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"/nvim.* "${TMPDIR:-/tmp}/nvim.$(id -un)"/*/0; do
        [ -S "$socket" ] || continue
        if [ "$DRY_RUN" = 1 ]; then
            log_info "would run: nvim --server $socket --remote-expr execute('OthalaLook')"
            continue
        fi
        nvim --server "$socket" --remote-expr "execute('OthalaLook')" >/dev/null 2>&1 &&
            log_info "reloaded Neovim on $socket"
    done
    return 0
}

emit_run "$@"
