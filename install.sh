#!/bin/sh
#
# othala installer (docs/01-bootstrap.md in the config payload).
#
#   curl --proto '=https' --tlsv1.2 -fsSL \
#     https://raw.githubusercontent.com/brewcoua/othala/master/install.sh | sh
#
# OTHALA_SOURCE (an https Git URL or an absolute local seed) and OTHALA_REF (a
# branch, tag or full commit ID) override the published defaults below.
#
# It takes a machine from nothing, or from the Rust othala with its separate
# config and agents clones, to the Python othala in a managed checkout:
#
#   1. uv, and Python 3.13 through uv, when missing
#   2. the checkout at ${XDG_DATA_HOME:-~/.local/share}/othala/checkout, staged
#      by install-source.sh (clone, locked runtime venv, self-test)
#   3. the cutover (python -m othala.cutover): in one transaction, the legacy
#      clones are archived as *.pre-monorepo and linked to the checkout, and the
#      launcher in ~/.local/bin is swapped for one that runs the checkout's
#      Python. The Rust launcher stays in the journal until the new one passes
#      its self-test; `othala txn rollback <id>` puts the Rust layout back.
#
# Everything else is `othala bootstrap`, which this offers to run at the end.
# This is the one piece of othala that runs unverified, so keep it small enough
# to read in full.
#
# Safe to re-run: an existing checkout is used as it is (`othala self update`
# moves it), and a finished cutover changes nothing.
#
# POSIX sh, because /bin/sh is what a pipe runs. Needs git, and curl to fetch
# uv or install-source.sh; git and uv are installed with pacman when missing.

# --- the published location ------------------------------------------------
# The one place that names where othala is published. HTTPS, so a fresh machine
# without GitHub SSH keys can install; a developer's own remote is
# git@github.com:brewcoua/othala.git. OTHALA_SOURCE and OTHALA_REF override
# both, and select a local seed (an absolute path to a Git repository). The ref
# is a branch, a tag or a full commit ID.
DEFAULT_SOURCE="https://github.com/brewcoua/othala.git"
DEFAULT_REF="master"
# ---------------------------------------------------------------------------

set -eu

OTHALA_SOURCE="${OTHALA_SOURCE:-$DEFAULT_SOURCE}"
OTHALA_REF="${OTHALA_REF:-$DEFAULT_REF}"
OTHALA_MODE="${OTHALA_MODE:-auto}"
OTHALA_NO_PROMPT_NEXT="${OTHALA_NO_PROMPT_NEXT:-0}"

# The same output as the binary's: coloured glyphs on a colour terminal, the
# plain info:/warn:/error: prefixes anywhere else, decided by the same rules.
color_on() {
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

# say <plain prefix> <sgr> <glyph> <message>
say() {
    if color_on; then
        printf '\033[%sm%s\033[0m %s\n' "$2" "$3" "$4" >&2
    else
        printf '%s\n' "$1: $4" >&2
    fi
}

info() { say info 34 '*' "$*"; }
warn() { say warn '33;1' '!' "$*"; }
die() {
    say error '31;1' 'x' "$*"
    exit 1
}

# curl | sh leaves stdin pointing at the script, so a command that has to
# prompt must be handed the terminal explicitly. /dev/tty exists even without a
# controlling terminal (cron, CI), so it is opened to find out rather than
# tested.
has_tty() { (: </dev/tty) 2>/dev/null; }

with_tty() {
    if has_tty; then
        "$@" </dev/tty
    else
        "$@"
    fi
}

os_id() {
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
    printf '%s\n' unknown
}

# https only, redirects included, with a cap so a hostile server cannot fill
# the disk.
fetch() {
    curl --proto '=https' --proto-redir '=https' --tlsv1.2 -fsSL \
        --max-filesize 67108864 --retry 2 -o "$2" "$1"
}

# install_package <arch package>
install_package() {
    command -v sudo >/dev/null 2>&1 || return 1
    [ "$os" = arch ] || return 1
    with_tty sudo pacman -S --needed "$1"
}

# --- 1. refuse what cannot work --------------------------------------------

[ -n "$OTHALA_SOURCE" ] && [ -n "$OTHALA_REF" ] ||
    die "set OTHALA_SOURCE (an https Git URL or an absolute local seed) and OTHALA_REF (a branch, tag or full commit ID)"
case "$OTHALA_SOURCE" in
https://*/* | /*) ;;
*) die "OTHALA_SOURCE must be an https Git URL or an absolute local seed path (got $OTHALA_SOURCE)" ;;
esac
case "$OTHALA_REF" in
-*) die "OTHALA_REF must be a branch, tag or full commit ID (got $OTHALA_REF)" ;;
esac

mode="$OTHALA_MODE"
case "$mode" in
auto)
    if [ -d /run/archiso ]; then
        mode=iso
    else
        mode=tool
    fi
    ;;
iso | tool) ;;
*) die "OTHALA_MODE must be auto, iso or tool (got $OTHALA_MODE)" ;;
esac

if [ "$mode" = iso ]; then
    dry_run=0
    for arg in "$@"; do
        if [ "$arg" = --dry-run ]; then
            dry_run=1
            break
        fi
    done
    if [ "$dry_run" = 0 ]; then
        [ -d /run/archiso ] ||
            die "OTHALA_MODE=iso requires the Arch live ISO (/run/archiso); pass --dry-run to preview on an installed system"
        [ "$(id -u)" = 0 ] ||
            die "the Arch live ISO installer must run as root"
        [ -d /sys/firmware/efi/efivars ] ||
            die "UEFI boot is required (/sys/firmware/efi/efivars is missing)"
    fi
    command -v python3 >/dev/null 2>&1 || die "python3 is required"

    installer_root=""
    tmp_iso=""
    case "$OTHALA_SOURCE" in
    /*)
        if [ -d "$OTHALA_SOURCE/cli/othala/installer" ]; then
            installer_root="$OTHALA_SOURCE"
        fi
        ;;
    esac
    if [ -z "$installer_root" ]; then
        tmp_iso="$(mktemp -d)"
        trap 'rm -rf "$tmp_iso"' EXIT INT TERM
        installer_root="$tmp_iso/repo"
        if command -v git >/dev/null 2>&1; then
            if ! git clone --quiet --depth 1 --branch "$OTHALA_REF" -- "$OTHALA_SOURCE" "$installer_root" 2>/dev/null; then
                rm -rf "$installer_root"
                git clone --quiet -- "$OTHALA_SOURCE" "$installer_root" ||
                    die "could not clone $OTHALA_SOURCE"
                git -C "$installer_root" checkout --quiet "$OTHALA_REF" ||
                    die "could not check out $OTHALA_REF from $OTHALA_SOURCE"
            fi
        else
            case "$OTHALA_SOURCE" in
            /*) die "git is required to check out local seed $OTHALA_SOURCE" ;;
            esac
            command -v curl >/dev/null 2>&1 || die "curl or git is required to fetch the installer"
            command -v tar >/dev/null 2>&1 || die "tar or git is required to unpack the installer"
            repo="${OTHALA_SOURCE%.git}"
            case "$repo" in
            https://github.com/*) archive_url="$repo/archive/$OTHALA_REF.tar.gz" ;;
            *) archive_url="$repo/-/archive/$OTHALA_REF/${repo##*/}-$OTHALA_REF.tar.gz" ;;
            esac
            fetch "$archive_url" "$tmp_iso/src.tar.gz" ||
                die "could not download archive $archive_url"
            mkdir -p "$installer_root"
            tar -xzf "$tmp_iso/src.tar.gz" -C "$installer_root" --strip-components=1 ||
                die "could not unpack $archive_url"
        fi
    fi
    [ -d "$installer_root/cli/othala/installer" ] ||
        die "othala installer not found in $installer_root"

    export OTHALA_SOURCE OTHALA_REF
    PYTHONPATH="$installer_root/cli"
    export PYTHONPATH
    if [ -n "$tmp_iso" ]; then
        status=0
        if has_tty; then
            python3 -B -m othala.installer "$@" </dev/tty || status=$?
        else
            python3 -B -m othala.installer "$@" || status=$?
        fi
        rm -rf "$tmp_iso"
        trap - EXIT INT TERM
        exit "$status"
    fi
    if has_tty; then
        exec python3 -B -m othala.installer "$@" </dev/tty
    fi
    exec python3 -B -m othala.installer "$@"
fi

[ "$(id -u)" != 0 ] ||
    die "do not run this as root: othala lives in your \$HOME, and bootstrap refuses root too"

case "${HOME:-}" in
/*) ;;
*) die "HOME must be an absolute path" ;;
esac

case "${XDG_DATA_HOME:-}" in
/*) data="$XDG_DATA_HOME/othala" ;;
*) data="$HOME/.local/share/othala" ;;
esac
checkout="$data/checkout"
bin_dir="$HOME/.local/bin"
os="$(os_id)"
[ "$os" = arch ] || die "othala supports Arch Linux only (this is $os)"

if pacman -Qoq "$bin_dir/othala" >/dev/null 2>&1; then
    die "$bin_dir/othala belongs to the $(pacman -Qoq "$bin_dir/othala") package; update it with pacman"
fi

# --- 2. what the install needs ---------------------------------------------

command -v git >/dev/null 2>&1 || install_package git || true
command -v git >/dev/null 2>&1 || die "git is required; install it and run this again (this is $os)"

if ! command -v uv >/dev/null 2>&1; then
    info "installing uv"
    install_package uv || true
fi
if ! command -v uv >/dev/null 2>&1; then
    # Astral's installer, https only, into ~/.local/bin without touching shell
    # profiles; the venv and the launcher never depend on it being on PATH.
    command -v curl >/dev/null 2>&1 || die "uv is required, and curl to install it"
    tmp_uv="$(mktemp)"
    fetch https://astral.sh/uv/install.sh "$tmp_uv" || die "could not download the uv installer"
    UV_NO_MODIFY_PATH=1 UV_INSTALL_DIR="$bin_dir" sh "$tmp_uv" || die "could not install uv"
    rm -f "$tmp_uv"
    PATH="$bin_dir:$PATH"
    command -v uv >/dev/null 2>&1 || die "uv is still missing after its installer"
fi
uv python find 3.13 >/dev/null 2>&1 || {
    info "installing Python 3.13"
    uv python install 3.13 || die "could not install Python 3.13"
}

# --- 3. the checkout -------------------------------------------------------

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT INT TERM
python="$checkout/cli/.venv/bin/python"

if [ -e "$checkout" ] || [ -L "$checkout" ]; then
    [ -x "$python" ] || die "$checkout exists but is not a working checkout; move it aside and run this again"
    (cd / && "$python" -E -s -B -m othala self version >/dev/null 2>&1) ||
        die "$checkout exists but its Python does not run othala; move it aside and run this again"
    info "using the checkout at $checkout; othala self update moves it"
else
    # install-source.sh next to this file, or else the one in the ref itself.
    stager=
    case "$0" in
    */install.sh | install.sh) [ ! -f "$0" ] || stager="$(dirname "$0")/install-source.sh" ;;
    esac
    if [ -z "$stager" ] || [ ! -f "$stager" ]; then
        stager="$tmp/install-source.sh"
        case "$OTHALA_SOURCE" in
        /*)
            git -C "$OTHALA_SOURCE" show "$OTHALA_REF:install-source.sh" >"$stager" ||
                die "$OTHALA_REF in $OTHALA_SOURCE has no install-source.sh"
            ;;
        *)
            command -v curl >/dev/null 2>&1 || die "curl is required"
            repo="${OTHALA_SOURCE%.git}"
            case "$repo" in
            https://github.com/*) raw="https://raw.githubusercontent.com/${repo#https://github.com/}/$OTHALA_REF" ;;
            *) raw="$repo/-/raw/$OTHALA_REF" ;; # GitLab's form
            esac
            fetch "$raw/install-source.sh" "$stager" ||
                die "could not download install-source.sh for $OTHALA_REF"
            ;;
        esac
    fi
    sh "$stager" "$OTHALA_SOURCE" "$OTHALA_REF" || die "staging the checkout failed"
fi

# --- 4. the cutover --------------------------------------------------------

# Everything above left the Rust install as it was; from here the cutover is
# one transaction and reverts itself when the new launcher fails its check.
(cd / && "$python" -E -s -B -m othala.cutover) ||
    die "the cutover did not finish; read the log above (a failed launcher check rolls itself back, and so does any failed step)"
info "installed $(cd / && "$python" -E -s -B -m othala self version) as $bin_dir/othala"

case ":${PATH:-}:" in
*":$bin_dir:"*) ;;
*) warn "$bin_dir is not on PATH; add it, or run $bin_dir/othala directly" ;;
esac

# --- 5. hand over ----------------------------------------------------------

next=bootstrap
if [ "$OTHALA_NO_PROMPT_NEXT" != 1 ] && has_tty && [ -t 2 ]; then
    printf 'run othala %s now? [Y/n] ' "$next" >&2
    read -r answer </dev/tty || answer=n
    case "$answer" in
    '' | y | Y | yes)
        exec "$bin_dir/othala" "$next" </dev/tty
        ;;
    esac
fi
info "next: othala $next"
