# shellcheck shell=bash
#
# What the checks under .ci/ share. Sourced, never executed; OTHALA_ROOT must
# already be set. The othala binary logs for itself; this is only the plain
# info:/warn:/error: lines the checks print about their own findings.

: "${OTHALA_ROOT:?OTHALA_ROOT must be set before sourcing .ci/lib.sh}"

# Read by the scripts that source this.
# shellcheck disable=SC2034
OTHALA_MODULES_DIR="$OTHALA_ROOT/modules"
# shellcheck disable=SC2034
OTHALA_DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/othala"

log_info() { printf 'info: %s\n' "$*" >&2; }
log_warn() { printf 'warn: %s\n' "$*" >&2; }
log_error() { printf 'error: %s\n' "$*" >&2; }

die() {
    log_error "$*"
    exit 1
}

ensure_cmd() { command -v "$1" >/dev/null 2>&1; }
require_cmd() { ensure_cmd "$1" || die "required command missing: $1"; }

# The othala binary the checks run: OTHALA_BIN, else the one on PATH. This
# repository holds data only, so there is nothing here to build one from.
find_othala() {
    if [ -n "${OTHALA_BIN:-}" ]; then
        [ -x "$OTHALA_BIN" ] || die "OTHALA_BIN is not executable: $OTHALA_BIN"
        printf '%s\n' "$OTHALA_BIN"
    elif ensure_cmd othala; then
        command -v othala
    else
        die "no othala binary: set OTHALA_BIN or put othala on PATH"
    fi
}
