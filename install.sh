#!/bin/sh
#
# othala installer (SPECS.md §10, docs/01-bootstrap.md).
#
#   curl --proto '=https' --tlsv1.2 -fsSL \
#     https://gitlab.com/brewcoua/othala/-/raw/master/install.sh | sh
#
# It installs one file: the othala binary of the latest release, into
# ~/.local/bin, after checking that the release was signed by an othala
# release key. Everything else, the checkout included, is `othala bootstrap`,
# which this offers to run at the end. Keep it that way: this is the one piece
# of othala that runs unverified, so it stays small enough to read in full
# before trusting it.
#
# POSIX sh, because /bin/sh is what the pipe above runs. Safe to re-run: it
# replaces the binary, including the link the shell othala left in its place.
#
#   OTHALA_VERSION=v1.2.3   install that release instead of the latest
#   OTHALA_RELEASES=<url>   the GitLab project releases come from (https)
set -eu

# The minisign public keys a release may be signed with, separated by
# spaces: the current key and, during a rotation, the next. The same keys are
# compiled into the binary (cli/src/selfupdate.rs); `.ci/release-sign.sh init`
# writes both.
OTHALA_KEYS="RWSd7UGWXedWiLMpID0V2DCCYPY0NPHkce6PFcE5vTZZ6I7SOi1PhdYv"

OTHALA_RELEASES="${OTHALA_RELEASES:-https://gitlab.com/brewcoua/othala}"
ASSET=othala-x86_64-linux-musl
BIN_DIR="$HOME/.local/bin"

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
# prompt must be handed the terminal explicitly. Reopening stdin for the whole
# script is not an option: sh is still reading it, and dash reads in chunks.
# /dev/tty exists even without a controlling terminal (cron, CI), so it is
# opened to find out rather than tested.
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

# --- 1. refuse what cannot work --------------------------------------------

[ "$(id -u)" != 0 ] ||
    die "do not run this as root: othala lives in your \$HOME, and bootstrap refuses root too"

[ "$(os_id)" = arch ] ||
    die "othala targets Arch Linux (this is $(os_id)); see docs/00-arch-install.md"

command -v sudo >/dev/null 2>&1 || die "sudo is required to install packages"

[ -n "$OTHALA_KEYS" ] ||
    die "this installer has no release key; use the install.sh of a published release"

case "$OTHALA_RELEASES" in
https://*/*) ;;
*) die "OTHALA_RELEASES must be an https project URL (got $OTHALA_RELEASES)" ;;
esac

# --- 2. what the check needs -----------------------------------------------

# git is for bootstrap, which clones the checkout; minisign checks the
# signature below. curl and sha256sum come with every Arch install.
info "installing git and minisign"
with_tty sudo pacman -S --needed git minisign

# --- 3. the release --------------------------------------------------------

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT INT TERM

tag="${OTHALA_VERSION:-}"
if [ -z "$tag" ]; then
    _host="${OTHALA_RELEASES#https://}"
    _project="${_host#*/}"
    _host="${_host%%/*}"
    # The API wants the project path with its slashes escaped.
    _id="$(printf '%s' "$_project" | sed 's|/|%2F|g')"
    fetch "https://$_host/api/v4/projects/$_id/releases/permalink/latest" "$tmp/latest.json" ||
        die "could not find the latest release at $OTHALA_RELEASES"
    tag="$(sed -n 's/.*"tag_name" *: *"\([^"]*\)".*/\1/p' "$tmp/latest.json")"
fi
printf '%s\n' "$tag" | grep -Eqx 'v[0-9]+\.[0-9]+\.[0-9]+' ||
    die "not a release tag: '$tag' (expected vX.Y.Z)"

info "downloading othala $tag"
base="$OTHALA_RELEASES/-/releases/$tag/downloads"
fetch "$base/SHA256SUMS" "$tmp/SHA256SUMS" || die "could not download SHA256SUMS for $tag"
fetch "$base/SHA256SUMS.minisig" "$tmp/SHA256SUMS.minisig" ||
    die "$tag has no signature (SHA256SUMS.minisig); an unsigned release is refused"
fetch "$base/$ASSET" "$tmp/$ASSET" || die "could not download $ASSET for $tag"

# --- 4. the checks ---------------------------------------------------------

# Any one of the keys will do. The trusted comment is signed too, and it
# names the release, so a signature cannot be replayed onto another one.
verified=""
for key in $OTHALA_KEYS; do
    if comment="$(minisign -V -Q -P "$key" -m "$tmp/SHA256SUMS" -x "$tmp/SHA256SUMS.minisig" 2>/dev/null)"; then
        verified=1
        break
    fi
done
[ -n "$verified" ] || die "SHA256SUMS for $tag is not signed by an othala release key"
[ "$comment" = "othala $tag" ] ||
    die "the signature is for \"$comment\", not \"othala $tag\""

# Exactly the one line for the binary, so nothing else in the file is checked
# against a file that happens to be lying around.
grep -E "^[0-9a-f]{64} [ *]$ASSET\$" "$tmp/SHA256SUMS" >"$tmp/sum" || die "SHA256SUMS lists no $ASSET"
[ "$(wc -l <"$tmp/sum")" -eq 1 ] || die "SHA256SUMS lists $ASSET more than once"
(cd "$tmp" && sha256sum --check --status sum) || die "$ASSET does not match SHA256SUMS; not installing it"

chmod 0755 "$tmp/$ASSET"
got="$("$tmp/$ASSET" self version 2>/dev/null || true)"
[ "$got" = "othala ${tag#v}" ] || die "the downloaded othala failed its self-test (said '$got')"

# --- 5. install ------------------------------------------------------------

target="$BIN_DIR/othala"
if pacman -Qoq "$target" >/dev/null 2>&1; then
    die "$target belongs to the $(pacman -Qoq "$target") package; update it with pacman"
fi

mkdir -p "$BIN_DIR"
# A rename within the directory: the old binary, or the link the shell othala
# left, is replaced in one step, never half-written.
cp "$tmp/$ASSET" "$BIN_DIR/.othala.new"
chmod 0755 "$BIN_DIR/.othala.new"
mv -f "$BIN_DIR/.othala.new" "$target"
ln -sfn othala "$BIN_DIR/.oth.new"
mv -Tf "$BIN_DIR/.oth.new" "$BIN_DIR/oth"
info "installed othala ${tag#v} as $target"

case ":${PATH:-}:" in
*":$BIN_DIR:"*) ;;
*) warn "$BIN_DIR is not on PATH; add it, or run $target directly" ;;
esac

# --- 6. hand over ----------------------------------------------------------

if has_tty && [ -t 2 ]; then
    printf 'run othala bootstrap now? [Y/n] ' >&2
    read -r answer </dev/tty || answer=n
    case "$answer" in
    '' | y | Y | yes)
        exec "$target" bootstrap </dev/tty
        ;;
    esac
fi
info "next: othala bootstrap"
