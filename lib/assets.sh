# shellcheck shell=bash
#
# Wallpapers and fonts (SPECS.md §5).
#
# Every look a machine can switch to has to be installed before the switcher
# opens, because switching provisions nothing: no download, no spinner, no
# install step (SPECS.md §1, §4.5). That makes this the one place allowed to
# reach the network, and it does so only from `assets fetch`.
#
# Sourced, never executed.

assets_wallpaper_dir() {
    printf '%s' "$OTHALA_DATA_DIR/wallpapers"
}

assets_fonts_manifest() {
    printf '%s' "$OTHALA_ROOT/assets/fonts.json"
}

# The manifest records the extension in source_url, because a wallhaven id
# says nothing about whether the file is a png or a jpg.
assets_wallpaper_ext() {
    local url="$1"
    printf '%s' "${url##*.}"
}

assets_sha256() {
    sha256sum "$1" | cut -d' ' -f1
}

# assets_wallpaper_state <id>
# One of: missing, ok, corrupt. A file that is present but does not match its
# recorded checksum is never silently replaced — see assets_fetch_one.
assets_wallpaper_state() {
    local id="$1" want file
    file="$(wallpaper_path "$id")" || {
        printf 'missing'
        return 0
    }
    want="$(jq -r --arg id "$id" '.[$id].sha256' "$(wallpaper_manifest)")"
    if [ "$(assets_sha256 "$file")" = "$want" ]; then
        printf 'ok'
    else
        printf 'corrupt'
    fi
}

# assets_fetch_one <id>
# Downloads to a .part file and only moves it into place once the checksum
# matches, so an interrupted fetch leaves nothing that looks installed.
assets_fetch_one() {
    local id="$1" url want dest got
    url="$(jq -r --arg id "$id" '.[$id].source_url' "$(wallpaper_manifest)")"
    want="$(jq -r --arg id "$id" '.[$id].sha256' "$(wallpaper_manifest)")"
    dest="$(assets_wallpaper_dir)/$id.$(assets_wallpaper_ext "$url")"

    if [ "$DRY_RUN" = 1 ]; then
        log_info "would fetch $id from $url"
        return 0
    fi

    log_info "fetching $id"
    mkdir -p "$(assets_wallpaper_dir)"
    curl --proto '=https' --tlsv1.2 -fsSL --retry 2 -o "$dest.part" "$url" || {
        rm -f "$dest.part"
        die "$id: download failed ($url)"
    }

    got="$(assets_sha256 "$dest.part")"
    if [ "$got" != "$want" ]; then
        rm -f "$dest.part"
        # A mismatch means the file on the other end is not the file this
        # manifest describes. Repairing that is a decision about which of the
        # two is right, and only a person can make it (SPECS.md §5.1).
        die "$id: checksum mismatch (expected $want, got $got); the manifest and $url disagree"
    fi
    mv -f "$dest.part" "$dest"
}

# assets_ids [id...]
# The manifest keys, or the named ones after checking they exist.
assets_ids() {
    local id
    if [ $# -eq 0 ]; then
        jq -r 'keys[]' "$(wallpaper_manifest)"
        return 0
    fi
    for id in "$@"; do
        jq -e --arg id "$id" 'has($id)' "$(wallpaper_manifest)" >/dev/null ||
            die "no wallpaper $id in assets/wallpapers.json"
        printf '%s\n' "$id"
    done
}

assets_cmd_fetch() {
    local id state fetched=0 present=0
    require_cmd curl
    require_cmd sha256sum

    while IFS= read -r id; do
        [ -n "$id" ] || continue
        state="$(assets_wallpaper_state "$id")"
        case "$state" in
        ok)
            present=$((present + 1))
            ;;
        corrupt)
            die "$id: the local file does not match its checksum; delete it and fetch again, or fix the manifest"
            ;;
        missing)
            assets_fetch_one "$id"
            fetched=$((fetched + 1))
            ;;
        esac
    done < <(assets_ids "$@")

    if [ "$DRY_RUN" = 1 ]; then
        log_info "wallpapers: $present already installed, $fetched would be fetched"
    else
        log_info "wallpapers: $present already installed, $fetched fetched"
    fi
    assets_check_fonts || true
}

assets_cmd_verify() {
    local id state missing=0 corrupt=0 ok=0
    require_cmd sha256sum

    while IFS= read -r id; do
        [ -n "$id" ] || continue
        state="$(assets_wallpaper_state "$id")"
        case "$state" in
        ok) ok=$((ok + 1)) ;;
        missing)
            log_warn "$id: not installed; run othala assets fetch"
            missing=$((missing + 1))
            ;;
        corrupt)
            log_error "$id: does not match its recorded checksum"
            corrupt=$((corrupt + 1))
            ;;
        esac
    done < <(assets_ids "$@")

    log_info "wallpapers: $ok verified, $missing missing, $corrupt corrupt"
    assets_check_fonts || missing=$((missing + 1))
    [ "$((missing + corrupt))" -eq 0 ]
}

# Everything under the wallpaper directory that the manifest does not
# describe, plus thumbnails of wallpapers that are no longer installed.
assets_orphans() {
    local file id
    for file in "$(assets_wallpaper_dir)"/*; do
        [ -f "$file" ] || continue
        id="$(basename "$file")"
        id="${id%.*}"
        jq -e --arg id "$id" 'has($id)' "$(wallpaper_manifest)" >/dev/null 2>&1 ||
            printf '%s\n' "$file"
    done
    for file in "$(thumb_dir)"/*.png; do
        [ -f "$file" ] || continue
        id="$(basename "$file" .png)"
        wallpaper_path "$id" >/dev/null || printf '%s\n' "$file"
    done
}

assets_cmd_prune() {
    local assume_yes=0 arg file count=0 reply
    for arg in "$@"; do
        case "$arg" in
        -y | --yes) assume_yes=1 ;;
        *) die "usage: othala assets prune [--yes]" ;;
        esac
    done

    local -a doomed=()
    while IFS= read -r file; do
        [ -n "$file" ] || continue
        doomed+=("$file")
    done < <(assets_orphans)

    count="${#doomed[@]}"
    if [ "$count" -eq 0 ]; then
        log_info "nothing to prune"
        return 0
    fi

    log_warn "$count file(s) belong to no wallpaper in assets/wallpapers.json:"
    for file in "${doomed[@]}"; do
        printf '  %s\n' "$file" >&2
    done

    # Pruning deletes a wallpaper that may exist nowhere else — the manifest
    # only promises a URL for files it lists. So this asks, every time, and
    # refuses rather than guessing when there is nobody to ask (SPECS.md §5.3).
    if [ "$DRY_RUN" = 1 ]; then
        log_info "would delete $count file(s)"
        return 0
    fi
    if [ "$assume_yes" != 1 ]; then
        [ -t 0 ] || die "prune needs a confirmation and stdin is not a terminal; pass --yes to mean it"
        printf 'delete these %s file(s)? [y/N] ' "$count" >&2
        read -r reply
        case "$reply" in
        y | Y | yes | YES) ;;
        *) die "nothing deleted" ;;
        esac
    fi

    for file in "${doomed[@]}"; do
        rm -f "$file"
    done
    log_info "deleted $count file(s)"
}

# Fonts are installed as packages, not fetched: `othala bootstrap` installs
# them before it ever applies a look (SPECS.md §5.2, §10). What this checks is
# the thing that actually breaks a look — whether fontconfig can see the
# family a look names — rather than whether a package is recorded as present.
assets_check_fonts() {
    local family package source missing=0
    ensure_cmd fc-list || {
        log_warn "fontconfig is not installed; cannot tell whether the looks' fonts are available"
        return 0
    }

    while IFS=$'\t' read -r family package source; do
        [ -n "$family" ] || continue
        if ! fc-list -q "$family" 2>/dev/null; then
            log_warn "font $family is missing; install $package ($source)"
            missing=$((missing + 1))
        fi
    done < <(jq -r 'to_entries[] | "\(.key)\t\(.value.package)\t\(.value.source)"' "$(assets_fonts_manifest)")

    [ "$missing" -eq 0 ] || return 1
    log_info "fonts: every family the looks name is installed"
}

# Every font a look names must be in assets/fonts.json, or a fresh machine
# renders that look in a fallback face and nothing says why. `used_for` is
# checked against the slot the look puts it in, because swapping the two is a
# typo that produces a working config and an unreadable terminal.
assets_fonts_declared() {
    jq -r -s '
        (.[0]) as $known
        | [.[1:][] | {ui: .fonts.ui, mono: .fonts.mono}]
        | [ (map({font: .ui, slot: "ui"}), map({font: .mono, slot: "mono"})) | .[] ]
        | unique
        | map(
            if ($known[.font] | not) then
              "\(.font): not in assets/fonts.json"
            elif $known[.font].used_for != .slot then
              "\(.font): listed as \($known[.font].used_for), used as \(.slot)"
            else empty
            end)
        | .[]' "$(assets_fonts_manifest)" "$OTHALA_ROOT"/looks/*/look.json
}

cmd_assets() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=assets
    require_cmd jq
    local sub="${1:-verify}"
    shift || true

    case "$sub" in
    fetch) assets_cmd_fetch "$@" ;;
    verify) assets_cmd_verify "$@" ;;
    prune) assets_cmd_prune "$@" ;;
    *)
        die "unknown assets subcommand: $sub (fetch, verify, prune)"
        ;;
    esac
}
