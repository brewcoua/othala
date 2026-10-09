# shellcheck shell=bash
#
# What the checks under .ci/ share. Sourced, never executed. Plain
# info:/warn:/error: lines, the same shape the othala binary logs.

log_info() { printf 'info: %s\n' "$*" >&2; }
log_warn() { printf 'warn: %s\n' "$*" >&2; }
log_error() { printf 'error: %s\n' "$*" >&2; }

die() {
    log_error "$*"
    exit 1
}
