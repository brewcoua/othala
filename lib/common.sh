# shellcheck shell=bash
#
# Shared helpers. Logging descends from the previous generation's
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

# --- logging ---------------------------------------------------------------
#
# Every message goes to stderr, one line each, at one of three levels. On a
# colour terminal a line reads
#
#   ! link    conflict: ~/.zshrc exists and is not ours, backing it up
#
# a coloured glyph for the level, the subsystem talking, then the message with
# the commands it suggests and the paths it names picked out. Anywhere else —
# a pipe, a file, CI, NO_COLOR — it is the plain `warn: message` othala has
# always printed, byte for byte: look_index_build parses `error: ` out of a
# redirected stderr, and the docs quote the prefixes.
#
# The subsystem is $log_scope. Set it with `local log_scope=<name>` at the top
# of an entry point; bash scoping is dynamic, so everything that entry point
# calls inherits it, and a nested entry point (bootstrap calling cmd_link)
# shows its own.
#
# Colours are the terminal's own sixteen, never RGB, so they follow whatever
# palette the active look gave foot.

log_scope="${log_scope:-}"

# Decided per call rather than once: a function whose stderr is redirected
# (`look_resolve 2>file`) must log plainly into that file.
log_color_on() {
    [ -z "${NO_COLOR:-}" ] || return 1
    case "${OTHALA_COLOR:-auto}" in
    never) return 1 ;;
    always) return 0 ;;
    esac
    case "${CLICOLOR_FORCE:-${FORCE_COLOR:-}}" in
    '' | 0) ;;
    *) return 0 ;;
    esac
    case "${TERM:-dumb}" in
    dumb) return 1 ;;
    esac
    [ -t 2 ]
}

# The glyphs need a UTF-8 terminal; anything else gets ASCII stand-ins.
case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
*UTF-8* | *utf-8* | *UTF8* | *utf8*) log_utf8=1 ;;
*) log_utf8=0 ;;
esac

# log_paint <style> <text>: the text in a style, or unchanged when colour is
# off. Styles: bold, dim, and one per level (ok, info, warn, error, step).
log_paint() {
    local sgr
    if ! log_color_on; then
        printf '%s' "$2"
        return 0
    fi
    case "$1" in
    bold) sgr=1 ;;
    dim) sgr=2 ;;
    ok) sgr=32 ;;
    info) sgr=34 ;;
    warn) sgr='33;1' ;;
    error) sgr='31;1' ;;
    step) sgr='35;1' ;;
    esac
    printf '\e[%sm%s\e[0m' "$sgr" "$2"
}

# log_glyph <level>: the level's mark, painted in its colour.
log_glyph() {
    local glyph
    case "$log_utf8:$1" in
    1:ok) glyph='✓' ;;
    0:ok) glyph='+' ;;
    1:info) glyph='•' ;;
    0:info) glyph='*' ;;
    *:warn) glyph='!' ;;
    1:error) glyph='✗' ;;
    0:error) glyph='x' ;;
    1:step) glyph='▸' ;;
    0:step) glyph='>' ;;
    esac
    log_paint "$1" "$glyph"
}

# Pick out what the eye looks for in a message: the subject before its first
# colon (the package, emitter or file it is about) in bold, the counts
# ("12 file(s)", "3 path(s)") in magenta, the command it says to run (after
# "run " or an opening parenthesis) and the package it says to install in
# cyan, the paths it names underlined,
# and the SPECS.md and docs/ references dimmed as asides. Each span ends with
# the SGR that undoes only its own attribute, so a path inside a command does
# not end the command's colour. Colour mode only: the caller checks.
log_highlight() {
    local msg="$1"
    msg="${msg//"$HOME"\//\~/}"
    printf '%s' "$msg" | sed -E \
        -e $'s#(SPECS\\.md §[0-9.]+|docs/[0-9a-z-]+\\.md( §[0-9.]+)?)#\e[2m\\1\e[22m#g' \
        -e $'s#(^|[ (=])((~|/)[^ ;,)]*)#\\1\e[4m\\2\e[24m#g' \
        -e $'s#^([A-Za-z0-9._-]+):( |$)#\e[1m\\1\e[22m:\\2#' \
        -e $'s#(^|[ (])([0-9]+ [a-z-]+(\\([a-z]+\\))?)#\\1\e[35m\\2\e[39m#g' \
        -e $'s#(; install )([^ ;,()]+)#\\1\e[36m\\2\e[39m#g' \
        -e $'s#(run |\\()((sudo [^ ;,()]+|othala|oth|snapper)( [^ ;,()]+)+)#\\1\e[36m\\2\e[39m#g'
}

# log_line <level> <message>. The level doubles as the plain prefix.
log_line() {
    local level="$1" msg="$2" scope=""
    if ! log_color_on; then
        printf '%s\n' "$level: $msg" >&2
        return 0
    fi
    [ -z "$log_scope" ] || scope="$(log_paint dim "$(printf '%-10s' "$log_scope")")"
    printf '%s %s%s\n' "$(log_glyph "$level")" "$scope" "$(log_highlight "$msg")" >&2
}

log_info() {
    log_line info "$*"
}

log_warn() {
    log_line warn "$*"
}

log_error() {
    log_line error "$*"
}

# A numbered step of a long composite command (bootstrap, update): the lines
# that the rest of its output hangs off.
log_step() {
    local n="$1" total="$2"
    shift 2
    if ! log_color_on; then
        printf '%s\n' "info: [$n/$total] $*" >&2
        return 0
    fi
    printf '\n%s %s %s\n' "$(log_glyph step)" "$(log_paint dim "[$n/$total]")" \
        "$(log_paint bold "$*")" >&2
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
