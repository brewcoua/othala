# shellcheck shell=bash
#
# The stow layer. SPECS.md §2.1 fixes the invocation:
#
#     stow --dir <dir> --target "$HOME" --no-folding --restow <pkg>...
#
# --no-folding is mandatory, --adopt is forbidden, --restow re-applies and -D
# removes. Read §2.1 before changing any flag here.
#
# Every function takes the stow directory as its first argument, because there
# is more than one: stow/ holds the machine's configuration and
# shells/<name>/stow/ holds a shell backend's (SPECS.md §6.2). They get the
# same conflict pre-pass and the same flags; only the directory differs.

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

# Every stow package in a stow directory, one per line.
stow_packages() {
    local dir="$1"
    [ -d "$dir" ] || die "no stow directory at $dir"
    find "$dir" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort
}

# Paths a package owns, relative to $HOME.
pkg_files() {
    local dir="$1" pkg="$2" rel
    while IFS= read -r rel; do
        link_is_ignored "$rel" || printf '%s\n' "$rel"
    done < <(cd "$dir/$pkg" && find . -mindepth 1 \( -type f -o -type l \) -printf '%P\n' | sort)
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
    local dir="$1" pkg rel target
    shift
    for pkg in "$@"; do
        while IFS= read -r rel; do
            target="$HOME/$rel"
            if [ -e "$target" ] || [ -L "$target" ]; then
                if is_repo_link "$target"; then
                    continue
                fi
                link_backup "$rel"
            fi
        done < <(pkg_files "$dir" "$pkg")
    done
}

link_assert_packages() {
    local dir="$1" pkg
    shift
    for pkg in "$@"; do
        [ -d "$dir/$pkg" ] || die "unknown stow package: $pkg (in $dir)"
    done
}

# Link packages from one stow directory. The single implementation behind both
# othala link and othala shell use.
link_stow() {
    local dir="$1"
    shift
    local -a pkgs=("$@") flags
    link_assert_packages "$dir" "${pkgs[@]}"
    link_prepass "$dir" "${pkgs[@]}"

    flags=(--dir "$dir" --target "$HOME" --no-folding --restow)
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

# Remove a stow directory's packages. Missing packages are not an error here:
# unlinking is how a backend is swapped out, and one that was never linked is
# already in the state being asked for.
link_unstow() {
    local dir="$1"
    shift
    local -a pkgs=() flags
    local pkg
    for pkg in "$@"; do
        [ -d "$dir/$pkg" ] && pkgs+=("$pkg")
    done
    [ "${#pkgs[@]}" -gt 0 ] || return 0

    flags=(--dir "$dir" --target "$HOME" --delete)
    if [ "$DRY_RUN" = 1 ]; then
        flags+=(--simulate --verbose)
    fi
    stow "${flags[@]}" "${pkgs[@]}"
    [ "$DRY_RUN" = 1 ] || log_info "unlinked: ${pkgs[*]}"
}

cmd_link() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=link
    require_cmd stow
    local -a pkgs=("$@")
    if [ "${#pkgs[@]}" -eq 0 ]; then
        mapfile -t pkgs < <(stow_packages "$OTHALA_STOW_DIR")
    fi
    [ "${#pkgs[@]}" -gt 0 ] || die "no stow packages found in $OTHALA_STOW_DIR"
    link_stow "$OTHALA_STOW_DIR" "${pkgs[@]}"
}

cmd_unlink() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=link
    require_cmd stow
    local -a pkgs=("$@")
    if [ "${#pkgs[@]}" -eq 1 ] && [ "${pkgs[0]}" = "--all" ]; then
        mapfile -t pkgs < <(stow_packages "$OTHALA_STOW_DIR")
    fi
    if [ "${#pkgs[@]}" -eq 0 ]; then
        die "unlink needs package names, or --all to remove every link"
    fi
    link_assert_packages "$OTHALA_STOW_DIR" "${pkgs[@]}"
    link_unstow "$OTHALA_STOW_DIR" "${pkgs[@]}"
}
