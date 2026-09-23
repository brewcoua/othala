# shellcheck shell=bash
#
# The stow layer. SPECS.md §2.1 fixes the invocation:
#
#     stow --dir stow --target "$HOME" --no-folding --restow <pkg>...
#
# --no-folding is mandatory, --adopt is forbidden, --restow re-applies and -D
# removes. Read §2.1 before changing any flag here.

# Backup directory for this invocation, created on first conflict.
link_backup_dir=""

# Names stow ignores by default, so the conflict pre-pass and doctor agree with
# what stow will actually link.
link_is_ignored() {
    case "${1##*/}" in
    .gitignore | .stow-local-ignore | README* | LICENSE* | COPYING | *~) return 0 ;;
    *) return 1 ;;
    esac
}

# Every stow package in the repository, one per line.
stow_packages() {
    [ -d "$OTHALA_STOW_DIR" ] || die "no stow directory at $OTHALA_STOW_DIR"
    find "$OTHALA_STOW_DIR" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort
}

# Paths a package owns, relative to $HOME.
pkg_files() {
    local pkg="$1" rel
    while IFS= read -r rel; do
        link_is_ignored "$rel" || printf '%s\n' "$rel"
    done < <(cd "$OTHALA_STOW_DIR/$pkg" && find . -mindepth 1 \( -type f -o -type l \) -printf '%P\n' | sort)
}

# True when the path is a symlink resolving inside the repository, which is what
# a correctly linked target looks like.
is_repo_link() {
    local resolved
    [ -L "$1" ] || return 1
    resolved="$(readlink -f "$1" 2>/dev/null)" || return 1
    case "$resolved" in
    "$OTHALA_ROOT"/*) return 0 ;;
    *) return 1 ;;
    esac
}

link_backup() {
    local rel="$1" target="$HOME/$1" dest
    if [ -z "$link_backup_dir" ]; then
        link_backup_dir="$OTHALA_BACKUP_DIR/$(date +%Y%m%d-%H%M%S)"
    fi
    dest="$link_backup_dir/$rel"
    log_warn "conflict: $target exists and is not ours, backing it up to $dest"
    run mkdir -p "${dest%/*}"
    run mv "$target" "$dest"
}

# SPECS.md §2.3: move anything in the way out of the way, so stow never has to
# resolve a conflict itself.
link_prepass() {
    local pkg rel target
    for pkg in "$@"; do
        while IFS= read -r rel; do
            target="$HOME/$rel"
            if [ -e "$target" ] || [ -L "$target" ]; then
                if is_repo_link "$target"; then
                    continue
                fi
                link_backup "$rel"
            fi
        done < <(pkg_files "$pkg")
    done
}

link_assert_packages() {
    local pkg
    for pkg in "$@"; do
        [ -d "$OTHALA_STOW_DIR/$pkg" ] || die "unknown stow package: $pkg"
    done
}

cmd_link() {
    require_cmd stow
    local -a pkgs=("$@") flags
    if [ "${#pkgs[@]}" -eq 0 ]; then
        mapfile -t pkgs < <(stow_packages)
    fi
    [ "${#pkgs[@]}" -gt 0 ] || die "no stow packages found in $OTHALA_STOW_DIR"
    link_assert_packages "${pkgs[@]}"
    link_prepass "${pkgs[@]}"

    flags=(--dir "$OTHALA_STOW_DIR" --target "$HOME" --no-folding --restow)
    if [ "$DRY_RUN" = 1 ]; then
        flags+=(--simulate --verbose)
        # The pre-pass moved nothing, so stow may still see the conflicts it
        # just reported. That is expected here and not an error.
        stow "${flags[@]}" "${pkgs[@]}" ||
            log_warn "stow reported conflicts that a real run would back up first"
        return 0
    fi
    stow "${flags[@]}" "${pkgs[@]}"
    log_info "linked: ${pkgs[*]}"
}

cmd_unlink() {
    require_cmd stow
    local -a pkgs=("$@") flags
    if [ "${#pkgs[@]}" -eq 1 ] && [ "${pkgs[0]}" = "--all" ]; then
        mapfile -t pkgs < <(stow_packages)
    fi
    if [ "${#pkgs[@]}" -eq 0 ]; then
        die "unlink needs package names, or --all to remove every link"
    fi
    link_assert_packages "${pkgs[@]}"

    flags=(--dir "$OTHALA_STOW_DIR" --target "$HOME" --delete)
    if [ "$DRY_RUN" = 1 ]; then
        flags+=(--simulate --verbose)
    fi
    stow "${flags[@]}" "${pkgs[@]}"
    [ "$DRY_RUN" = 1 ] || log_info "unlinked: ${pkgs[*]}"
}
