# shellcheck shell=bash
#
# Shared helpers. Logging block ported from the previous generation's
# .chezmoitemplates/common.tmpl; paths follow SPECS.md §7.
#
# Sourced, never executed. OTHALA_ROOT must already be set.

: "${OTHALA_ROOT:?OTHALA_ROOT must be set before sourcing lib/common.sh}"

# Exported so emitters and reload hooks inherit them (SPECS.md §3.5).
export OTHALA_STOW_DIR="$OTHALA_ROOT/stow"
export OTHALA_CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/othala"
export OTHALA_STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/othala"
export OTHALA_DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/othala"
export OTHALA_CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/othala"
export OTHALA_GENERATED_DIR="$OTHALA_STATE_DIR/generated"
export OTHALA_BACKUP_DIR="$OTHALA_STATE_DIR/backup"
export OTHALA_SHELL_STATE="$OTHALA_STATE_DIR/shell"

# Set by the --dry-run flag. Every mutating command honours it.
DRY_RUN="${DRY_RUN:-0}"

log_info() {
    printf '%s\n' "info: $*" >&2
}

log_warn() {
    printf '%s\n' "warn: $*" >&2
}

log_error() {
    printf '%s\n' "error: $*" >&2
}

die() {
    log_error "$*"
    exit 1
}

require_cmd() {
    command -v "$1" >/dev/null 2>&1 || die "required command missing: $1"
}

ensure_cmd() {
    command -v "$1" >/dev/null 2>&1
}

# Run a command, or describe it when --dry-run is in effect.
run() {
    if [ "$DRY_RUN" = 1 ]; then
        log_info "would run: $*"
        return 0
    fi
    "$@"
}

# True when there is a running Hyprland to talk to. Reload hooks and the shell
# switcher both check first: neither may fail because nothing is running.
have_hyprland() {
    ensure_cmd hyprctl && [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]
}

detect_os_id() {
    if [ -n "${OTHALA_OS_ID:-}" ]; then
        printf '%s\n' "$OTHALA_OS_ID"
        return
    fi
    if [ -r /etc/os-release ]; then
        # shellcheck disable=SC1091
        . /etc/os-release
        printf '%s\n' "${ID:-unknown}"
        return
    fi
    printf '%s\n' "unknown"
}

is_arch() {
    [ "$(detect_os_id)" = "arch" ]
}

# --- privilege -------------------------------------------------------------
#
# Two commands need root for part of what they do — `othala system` writes
# under /etc, `othala snapshot` calls snapper — and neither may assume it is
# already root or that sudo exists. resolve_sudo answers that once; sudo_run
# is the only way either of them reaches a privileged command, so --dry-run
# describes the sudo and the command together rather than half of each.

# Set by resolve_sudo: `sudo`, or empty when already root.
othala_sudo=""

resolve_sudo() {
    if [ "$(id -u)" = 0 ]; then
        othala_sudo=""
        return 0
    fi
    require_cmd sudo
    othala_sudo=sudo
}

sudo_run() {
    if [ -n "$othala_sudo" ]; then
        run "$othala_sudo" "$@"
        return
    fi
    run "$@"
}
