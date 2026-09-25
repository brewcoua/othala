# shellcheck shell=bash
#
# Root-owned files: othala system (SPECS.md §2.4).
#
# Everything else othala manages lives in $HOME and is a symlink into the
# checkout. system/ is the exception: the greeter, the boot loader, the
# snapshot stack — configuration read by root processes, some of them before
# any user session exists. Those files are copied, with sudo, and never
# linked; a root process must not take its configuration, and in greetd's and
# GRUB's case its command line, from a directory the invoking user can write.
#
# The command is therefore not idempotent in the stow sense but in the rsync
# sense: it compares, copies what differs, and says what it did.

system_root() {
    printf '%s' "$OTHALA_ROOT/system"
}

# Every tracked system file, as a path relative to /.
system_files() {
    local root
    root="$(system_root)"
    [ -d "$root" ] || return 0
    find "$root" -type f | sed -e "s|^$root/||" | sort
}

# Whether the destination already is the file in the repository. Most of /etc
# is world-readable, and comparing those directly is what keeps `othala system`
# from asking for a password only to discover that nothing changed. The sudo
# detour is for a destination this user cannot read — a tighter mode set by a
# package or by hand — where an unprivileged cmp would report "differs" about a
# file that is in fact identical.
system_same() {
    local src="$1" dest="$2"
    [ -e "$dest" ] || return 1
    if [ -r "$dest" ]; then
        cmp -s "$src" "$dest"
    elif [ -n "$othala_sudo" ]; then
        "$othala_sudo" cmp -s "$src" "$dest"
    else
        return 1
    fi
}

system_install_one() {
    local rel="$1" src dest backup
    src="$(system_root)/$rel"
    dest="/$rel"

    if system_same "$src" "$dest"; then
        log_info "/$rel is current"
        return 0
    fi

    # A file already there and different is someone's work — the package's own
    # default, or an edit made on this machine. Same rule as the link
    # pre-pass: move it aside, never over it.
    if [ -e "$dest" ]; then
        backup="$OTHALA_BACKUP_DIR/$(date +%Y%m%d-%H%M%S)/$rel"
        log_warn "/$rel differs from the repository, backing it up to $backup"
        run mkdir -p "${backup%/*}"
        sudo_run cp -p "$dest" "$backup"
    fi

    log_info "installing /$rel"
    sudo_run install -D -m 0644 -o root -g root "$src" "$dest"
}

# The system units othala enables, each earning the exception for its own
# reason: none of them can be left to the user systemd instance, which only
# exists once a session has started.
system_units() {
    # What starts a session at all, so there is no user instance yet when it
    # runs. Enabling it takes tty1 from the getty — greetd.service declares
    # Conflicts=getty@tty1.service — so nothing has to be disabled by hand.
    printf '%s\n' greetd.service

    # Watches /.snapshots and regenerates the snapshot submenu. Without it a
    # snapshot exists on disk but never appears in the boot menu, which is the
    # half of the feature you only find missing when you need it.
    printf '%s\n' grub-btrfsd.service

    # Creates the hourly snapshots that the daily and weekly buckets in
    # /etc/snapper/configs/root are filled from. snapper has no "create daily"
    # setting; the buckets are retention, not creation.
    printf '%s\n' snapper-timeline.timer

    # Not optional. snap-pac creates a pre/post pair for every pacman
    # transaction and nothing else ever deletes one, so this timer is the only
    # thing that applies NUMBER_LIMIT and the timeline buckets. Without it the
    # whole retention config is decorative and the disk fills.
    printf '%s\n' snapper-cleanup.timer
}

# What a missing unit actually costs, for the ones where "skipping it" would
# understate it.
system_unit_missing() {
    case "$1" in
    greetd.service) printf '%s' "nothing will present a login prompt" ;;
    snapper-cleanup.timer) printf '%s' "snapshots would accumulate unbounded" ;;
    *) printf '%s' "skipping it" ;;
    esac
}

system_enable_units() {
    local unit
    if ! ensure_cmd systemctl; then
        log_warn "no systemctl; enable the system units by hand"
        return 0
    fi
    while IFS= read -r unit; do
        [ -n "$unit" ] || continue
        # list-unit-files exits zero with no rows when nothing matches, so the
        # output is what says whether the unit is there.
        if [ -z "$(systemctl list-unit-files --no-legend "$unit" 2>/dev/null)" ]; then
            log_warn "$unit is not installed; $(system_unit_missing "$unit")"
            continue
        fi
        if [ "$(systemctl is-enabled "$unit" 2>/dev/null)" = enabled ]; then
            log_info "$unit is already enabled"
            continue
        fi
        # enable, not enable --now: starting greetd from a TTY takes that TTY
        # away mid-bootstrap, and the rest have nothing to do until the next
        # boot anyway. It is that boot's job.
        sudo_run systemctl enable "$unit" >/dev/null ||
            log_warn "could not enable $unit; enable it before rebooting"
    done < <(system_units)
}

cmd_system() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=system
    local rel count=0
    local -a files=()
    mapfile -t files < <(system_files)
    if [ "${#files[@]}" -eq 0 ]; then
        log_info "no system files in $(system_root)"
        return 0
    fi

    resolve_sudo
    for rel in "${files[@]}"; do
        system_install_one "$rel"
        count=$((count + 1))
    done
    log_info "$count system file(s) checked"

    system_enable_units
}
