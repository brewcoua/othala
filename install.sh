#!/bin/sh
#
# othala installer (SPECS.md §10, docs/01-bootstrap.md).
#
#   curl --proto '=https' --tlsv1.2 -fsSL \
#     https://gitlab.com/brewcoua/othala/-/raw/master/install.sh | sh
#
# Deliberately thin: it gets a checkout onto the machine and hands over to
# `othala bootstrap`, which owns every provisioning decision. Anything that
# belongs to a step belongs in lib/, not here — this file is the one piece of
# othala that runs before the repository exists, so it stays small enough to
# read in full before trusting it.
#
# POSIX sh, because /bin/sh is what the pipe above runs. Safe to re-run, and
# runnable from a local checkout as ./install.sh.
set -eu

OTHALA_REPO="${OTHALA_REPO:-https://gitlab.com/brewcoua/othala.git}"
# Beside the wallpapers othala downloads, which lib/common.sh already resolves
# to $XDG_DATA_HOME/othala. XDG has no slot for a source checkout, so this
# borrows the one directory othala already owns rather than inventing a new one.
OTHALA_ROOT="${OTHALA_ROOT:-${XDG_DATA_HOME:-$HOME/.local/share}/othala/repo}"

# Same output as lib/common.sh, which cannot be sourced here: it is bash, and
# on the piped path it is not on disk yet. Coloured glyphs on a colour
# terminal, the plain info:/warn:/error: prefixes anywhere else; the rules for
# which is which are log_color_on's.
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
# prompt — pacman, sudo, makepkg — must be handed the terminal explicitly.
# Reopening stdin for the whole script is not an option: sh is still reading
# it, and dash reads it in chunks.
with_tty() {
    if [ -r /dev/tty ]; then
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

# The directory this script was run from, when that is a checkout — so a local
# ./install.sh uses the tree it lives in rather than cloning over the top of
# it. Piped to sh, $0 is `sh` and there is nothing to find; that is the signal
# to clone. The predecessor repository's installer solved this first.
local_checkout() {
    _dir=""
    case "$(basename -- "$0" 2>/dev/null || true)" in
    sh | bash | dash | ksh | zsh | - | "") return 1 ;;
    esac
    [ -f "$0" ] || return 1
    # CDPATH='' rather than unset: a CDPATH in the environment would make cd
    # resolve a relative $0 against it and land somewhere else entirely.
    _dir="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
    [ -x "$_dir/bin/othala" ] || return 1
    printf '%s\n' "$_dir"
}

# --- 1. refuse what cannot work --------------------------------------------

[ "$(id -u)" != 0 ] ||
    die "do not run this as root: it installs into \$HOME and paru refuses to build as root"

[ "$(os_id)" = arch ] ||
    die "othala targets Arch Linux (this is $(os_id)); see docs/00-arch-install.md"

command -v sudo >/dev/null 2>&1 || die "sudo is required to install packages"

# --- 2. the dependencies every later step calls ----------------------------

info "installing git, base-devel, jq and stow"
with_tty sudo pacman -S --needed git base-devel jq stow

# --- 3. an AUR helper ------------------------------------------------------

if command -v paru >/dev/null 2>&1 || command -v yay >/dev/null 2>&1; then
    info "an AUR helper is already installed"
else
    # paru-bin rather than paru: the source package builds a Rust toolchain
    # first, which is a long way round for a machine that has none yet.
    info "installing paru from the AUR"
    _build="$(mktemp -d)"
    git clone --quiet --depth 1 https://aur.archlinux.org/paru-bin.git "$_build/paru-bin"
    (cd "$_build/paru-bin" && with_tty makepkg -si) ||
        warn "paru could not be installed; othala sync will skip the AUR packages"
    rm -rf "$_build"
fi

# --- 4. the checkout -------------------------------------------------------

if _here="$(local_checkout)"; then
    OTHALA_ROOT="$_here"
    info "using the checkout at $OTHALA_ROOT"
elif [ -d "$OTHALA_ROOT/.git" ]; then
    info "updating the checkout at $OTHALA_ROOT"
    # --ff-only, so a machine with local commits stops here rather than having
    # them merged by an installer.
    git -C "$OTHALA_ROOT" pull --ff-only ||
        warn "could not fast-forward $OTHALA_ROOT; bootstrapping the checkout as it is"
elif [ -e "$OTHALA_ROOT" ]; then
    die "$OTHALA_ROOT exists and is not a git checkout; move it or set OTHALA_ROOT"
else
    info "cloning $OTHALA_REPO into $OTHALA_ROOT"
    mkdir -p "$(dirname -- "$OTHALA_ROOT")"
    git clone "$OTHALA_REPO" "$OTHALA_ROOT"
    # Cloned over https so this works before any key exists. Pushing wants ssh.
    info "to push from this machine: git -C $OTHALA_ROOT remote set-url origin git@gitlab.com:brewcoua/othala.git"
fi

[ -x "$OTHALA_ROOT/bin/othala" ] || die "no othala checkout at $OTHALA_ROOT"

# --- 5. hand over ----------------------------------------------------------

export OTHALA_ROOT
info "running othala bootstrap"
if [ -r /dev/tty ]; then
    exec "$OTHALA_ROOT/bin/othala" bootstrap </dev/tty
fi
exec "$OTHALA_ROOT/bin/othala" bootstrap
