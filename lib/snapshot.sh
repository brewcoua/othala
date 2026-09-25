# shellcheck shell=bash
#
# othala snapshot: wrap a command in a snapper pre/post pair (SPECS.md §2.5, §7,
# docs/90-maintenance.md).
#
# snap-pac already does this for every pacman transaction. This is for
# everything else that changes the system and is not pacman: editing
# /etc by hand, a `paru` build that writes outside pacman's view, installing a
# service, trying something out.
#
# Adapted from the widely recommended `snp` script
# (https://gist.github.com/erikw/5229436), with four changes:
#
#   * the command is run as "$@", not assembled into a string and eval'd —
#     eval destroys quoting, so `snp touch 'a b'` created two files;
#   * the command's exit status is the command's own. The gist returns snapper's
#     (always 0), which makes the wrapper unusable in a script or a && chain;
#   * no tee to /var/local/log; logging goes to stderr with the same info: and
#     warn: prefixes as every other othala command (SPECS.md §12);
#   * sudo is resolved rather than assumed, so it works as root, as a user
#     with sudo, and under --dry-run.
#
# `snp` is kept as a zsh alias for this (stow/zsh/.../40-alias.zsh), so the
# habit transfers.

# snapper's config name, not a path. `root` is the only one othala sets up
# (/etc/conf.d/snapper); the variable exists so a machine with a second
# configuration can wrap a command against it without editing this file.
snapshot_config() {
    printf '%s' "${OTHALA_SNAPPER_CONFIG:-root}"
}

# snap-pac truncates descriptions at 72 characters, and snapper's own listing
# is laid out for about that. Matching it keeps `snapper list` readable when
# manual and pacman snapshots sit next to each other.
snapshot_describe() {
    local desc="$*"
    printf '%s' "${desc:0:72}"
}

# --cleanup-algorithm=number is what puts the pair under NUMBER_LIMIT in
# /etc/snapper/configs/root, so snapper-cleanup.timer can expire it. A pair
# created without it is kept forever, which is how a snapshot setup quietly
# fills a disk.
snapshot_create_pre() {
    local desc="$1"
    sudo_run snapper --config "$(snapshot_config)" create \
        --type pre --cleanup-algorithm number \
        --print-number --description "$desc"
}

snapshot_create_post() {
    local pre="$1" desc="$2"
    sudo_run snapper --config "$(snapshot_config)" create \
        --type post --cleanup-algorithm number \
        --pre-number "$pre" --print-number --description "$desc"
}

cmd_snapshot() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=snapshot
    if [ "$#" -eq 0 ]; then
        die "othala snapshot needs a command: othala snapshot make install"
    fi
    require_cmd snapper
    resolve_sudo

    local desc pre post status=0
    desc="$(snapshot_describe "$@")"

    # --dry-run cannot get a real number out of snapper, and there is nothing
    # to take a snapshot of either, so the pair is described rather than made.
    # The placeholder is what --pre-number would receive.
    if [ "$DRY_RUN" = 1 ]; then
        snapshot_create_pre "$desc" >/dev/null
        run "$@" || true
        snapshot_create_post "<pre>" "$desc" >/dev/null
        return 0
    fi

    pre="$(snapshot_create_pre "$desc")" ||
        die "snapper could not create the pre snapshot; snapper -c $(snapshot_config) list"
    [ -n "$pre" ] || die "snapper created the pre snapshot but printed no number"
    log_info "pre snapshot $pre: $desc"

    "$@" || status=$?

    # The post snapshot is created whether the command succeeded or not: a
    # failed command is exactly the case where `snapper diff $pre..$post`
    # matters, and refusing to record it would throw that away. A snapper that
    # fails here is a warning, not a failure of the command that already ran.
    # The post number is asked for rather than computed: snapper numbers
    # snapshots for the whole configuration, so snap-pac or the timeline timer
    # can take one in between and the post is then not pre + 1. The hint printed
    # here has to be a command that works.
    if ! post="$(snapshot_create_post "$pre" "$desc")"; then
        log_warn "the post snapshot failed; check snapper -c $(snapshot_config) list"
    elif [ -n "$post" ]; then
        log_info "post snapshot $post; snapper -c $(snapshot_config) status $pre..$post"
    else
        log_info "post snapshot taken; snapper -c $(snapshot_config) list"
    fi

    if [ "$status" -ne 0 ]; then
        log_warn "the command exited $status; the pair above is what changed before it did"
    fi

    # The command's status, never snapper's. This is what makes the wrapper
    # safe to put in front of something else in a script.
    return "$status"
}
