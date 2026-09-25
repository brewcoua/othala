#!/usr/bin/env bash
#
# Sign an othala release, on the owner's machine (SPECS.md §10).
#
#   .ci/release-sign.sh init          make a release key, and pin it
#   .ci/release-sign.sh sign vX.Y.Z   sign the release CI built for vX.Y.Z
#
# CI builds and publishes the binary and SHA256SUMS, but never signs: the key
# is not a CI variable, so a compromised pipeline cannot ship an update that
# install.sh or `othala self update` would accept. The signature is the
# owner saying "this is the release I tagged", so `sign` first checks what it
# is about to vouch for: the tag is a signed commit of this checkout, and the
# published binary is the one SHA256SUMS lists.
#
# The secret key lives in pass (OTHALA_SIGN_KEY, default othala/release/minisign),
# and the GitLab token that uploads the signature in pass as well
# (OTHALA_GITLAB_TOKEN, default othala/gitlab-token), or GITLAB_TOKEN.
set -euo pipefail

root="$(dirname "$(dirname "$(readlink -f "$0")")")"
releases="${OTHALA_RELEASES:-https://gitlab.com/brewcoua/othala}"
key_entry="${OTHALA_SIGN_KEY:-othala/release/minisign}"
token_entry="${OTHALA_GITLAB_TOKEN:-othala/gitlab-token}"
asset=othala-x86_64-linux-musl
selfupdate="$root/cli/src/selfupdate.rs"
installer="$root/install.sh"

die() {
    printf 'error: %s\n' "$*" >&2
    exit 1
}
info() { printf 'info: %s\n' "$*" >&2; }

need() {
    local c
    for c in "$@"; do
        command -v "$c" >/dev/null 2>&1 || die "$c is required"
    done
}

# A private scratch directory on tmpfs where there is one, so the secret key
# never touches a disk.
scratch() {
    local base="${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}"
    tmp="$(mktemp -d "$base/othala-sign.XXXXXX")"
    chmod 700 "$tmp"
    trap 'rm -rf "$tmp"' EXIT
}

# The keys pinned in a selfupdate.rs, one per line.
pinned_keys() {
    sed -n 's/^pub const KEYS: &\[&str\] = &\[\(.*\)\];$/\1/p' "$1" |
        tr ',' '\n' | tr -d ' "' | sed '/^$/d'
}

# Pin `keys` (one per line) in the binary and the installer, together.
pin() {
    local keys="$1" rust sh
    rust="$(printf '%s\n' "$keys" | sed 's/.*/"&"/' | paste -sd, - | sed 's/,/, /g')"
    sh="$(printf '%s\n' "$keys" | paste -sd' ' -)"
    sed -i "s|^pub const KEYS: &\[&str\] = &\[.*\];\$|pub const KEYS: \&[\&str] = \&[$rust];|" "$selfupdate"
    sed -i "s|^OTHALA_KEYS=\".*\"\$|OTHALA_KEYS=\"$sh\"|" "$installer"
    grep -qF "$sh" "$installer" || die "could not pin the key in $installer"
}

init() {
    need minisign pass
    if pass show "$key_entry" >/dev/null 2>&1; then
        die "pass already holds a key at $key_entry; set OTHALA_SIGN_KEY to make the next one"
    fi
    local keys
    keys="$(pinned_keys "$selfupdate")"
    [ "$(printf '%s' "$keys" | grep -c .)" -lt 2 ] ||
        die "two keys are pinned already; drop the retired one from $selfupdate and $installer first"

    scratch
    # No minisign password: pass encrypts the key at rest, and a second
    # passphrase would only be typed into the same terminal.
    minisign -G -W -p "$tmp/key.pub" -s "$tmp/key.sec" >/dev/null
    pass insert -m "$key_entry" <"$tmp/key.sec" >/dev/null
    local pk
    pk="$(sed -n 2p "$tmp/key.pub")"
    pin "$(printf '%s\n%s\n' "$keys" "$pk" | sed '/^$/d')"
    info "the key is in pass at $key_entry"
    info "pinned $pk in cli/src/selfupdate.rs and install.sh; commit both, then release"
}

gitlab_token() {
    if [ -n "${GITLAB_TOKEN:-}" ]; then
        printf '%s' "$GITLAB_TOKEN"
    else
        pass show "$token_entry" | head -n1
    fi
}

fetch() {
    curl --proto '=https' --proto-redir '=https' --tlsv1.2 -fsSL --max-filesize 67108864 -o "$2" "$1"
}

sign() {
    local tag="$1"
    need minisign pass curl git sha256sum
    [[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "not a release tag: $tag (expected vX.Y.Z)"
    [[ "$releases" =~ ^https://([^/]+)/(.+)$ ]] || die "OTHALA_RELEASES must be an https project URL"
    local host="${BASH_REMATCH[1]}" project="${BASH_REMATCH[2]}"
    local api="https://$host/api/v4/projects/${project//\//%2F}"

    # What is being vouched for: a tag of this checkout, on a commit the
    # owner signed, whose binary would call itself this version.
    git -C "$root" rev-parse -q --verify "refs/tags/$tag" >/dev/null ||
        die "no tag $tag in this checkout; git fetch --tags"
    git -C "$root" verify-commit "$tag^{commit}" 2>/dev/null ||
        die "$tag is not a signed commit; not signing its release"
    local version
    version="$(git -C "$root" show "$tag:cli/Cargo.toml" | sed -n 's/^version = "\(.*\)"$/\1/p' | head -n1)"
    [ "v$version" = "$tag" ] || die "$tag builds othala $version, not ${tag#v}"

    scratch
    local base="$releases/-/releases/$tag/downloads"
    if curl --proto '=https' -fsSI -o /dev/null "$base/SHA256SUMS.minisig" 2>/dev/null; then
        die "$tag is signed already"
    fi
    info "downloading the $tag release"
    fetch "$base/SHA256SUMS" "$tmp/SHA256SUMS" || die "$tag has no SHA256SUMS; did its pipeline finish?"
    fetch "$base/$asset" "$tmp/$asset" || die "$tag has no $asset"
    grep -E "^[0-9a-f]{64} [ *]$asset\$" "$tmp/SHA256SUMS" >"$tmp/sum" || die "SHA256SUMS lists no $asset"
    (cd "$tmp" && sha256sum --check --status sum) || die "the published $asset does not match SHA256SUMS"
    info "$asset $(cut -d' ' -f1 "$tmp/sum")"

    pass show "$key_entry" >"$tmp/key.sec"
    minisign -S -s "$tmp/key.sec" -m "$tmp/SHA256SUMS" -x "$tmp/SHA256SUMS.minisig" -t "othala $tag" >/dev/null
    rm -f "$tmp/key.sec"

    # The signature must verify the way clients will verify it: against a
    # key the release pins, with the comment naming the release.
    git -C "$root" show "$tag:cli/src/selfupdate.rs" >"$tmp/selfupdate.rs"
    pinned_keys "$tmp/selfupdate.rs" >"$tmp/keys"
    local ok="" pk comment
    while read -r pk; do
        if comment="$(minisign -V -Q -P "$pk" -m "$tmp/SHA256SUMS" -x "$tmp/SHA256SUMS.minisig" 2>/dev/null)"; then
            ok=1
            break
        fi
    done <"$tmp/keys"
    [ -n "$ok" ] || die "the signature does not verify against the keys $tag pins; is $key_entry one of them?"
    [ "$comment" = "othala $tag" ] || die "the signature says \"$comment\""

    info "uploading SHA256SUMS.minisig"
    local token url
    token="$(gitlab_token)"
    [ -n "$token" ] || die "no GitLab token; set GITLAB_TOKEN or store one in pass at $token_entry"
    url="$api/packages/generic/othala/${tag#v}/SHA256SUMS.minisig"
    curl --proto '=https' -fsS -o /dev/null --header "PRIVATE-TOKEN: $token" \
        --upload-file "$tmp/SHA256SUMS.minisig" "$url"
    curl --proto '=https' -fsS -o /dev/null --header "PRIVATE-TOKEN: $token" \
        --data-urlencode "name=SHA256SUMS.minisig" \
        --data-urlencode "url=$url" \
        --data-urlencode "direct_asset_path=/SHA256SUMS.minisig" \
        --data-urlencode "link_type=other" \
        "$api/releases/$tag/assets/links"
    info "$tag is signed; othala self update and install.sh will now take it"
}

case "${1:-}" in
init) init ;;
sign)
    [ $# -eq 2 ] || die "usage: $0 sign vX.Y.Z"
    sign "$2"
    ;;
*) die "usage: $0 init | sign vX.Y.Z" ;;
esac
