# shellcheck shell=bash
#
# Root-owned files: othala system (SPECS.md §2.4).
#
# Everything else othala manages lives in $HOME and is a symlink into the
# checkout. system/ is the exception, and there is exactly one thing in it:
# the greeter's configuration, which a root daemon reads before any user
# session exists. Those files are copied, with sudo, and never linked — a root
# process must not take its command line from a directory the user can write.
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

# Set once by cmd_system: `sudo`, or empty when already root.
system_sudo=""

system_resolve_sudo() {
    if [ "$(id -u)" = 0 ]; then
        system_sudo=""
        return 0
    fi
    require_cmd sudo
    system_sudo=sudo
}

# Every privileged step goes through here, so --dry-run describes the sudo and
# the command together rather than half of each.
system_run() {
    if [ -n "$system_sudo" ]; then
        run "$system_sudo" "$@"
        return
    fi
    run "$@"
}

# Whether the destination already is the file in the repository. /etc is
# world-readable in practice, but the comparison goes through sudo when there
# is one so that a mode-0600 system file does not read as "differs".
system_same() {
    local src="$1" dest="$2"
    [ -e "$dest" ] || return 1
    if [ -n "$system_sudo" ]; then
        "$system_sudo" cmp -s "$src" "$dest"
    else
        cmp -s "$src" "$dest"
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
        system_run cp -p "$dest" "$backup"
    fi

    log_info "installing /$rel"
    system_run install -D -m 0644 -o root -g root "$src" "$dest"
}

# greetd is the one *system* unit othala enables, and it earns the exception:
# it is what starts a session at all, so it cannot be left to the user systemd
# instance that only exists once a session has started. Enabling it also takes
# over tty1 — greetd.service declares Conflicts=getty@tty1.service — so there
# is no getty to disable by hand afterwards.
system_enable_greeter() {
    local unit=greetd.service
    if ! ensure_cmd systemctl; then
        log_warn "no systemctl; enable $unit by hand"
        return 0
    fi
    if [ -z "$(systemctl list-unit-files --no-legend "$unit" 2>/dev/null)" ]; then
        log_warn "greetd is not installed; nothing will present a login prompt"
        return 0
    fi
    if [ "$(systemctl is-enabled "$unit" 2>/dev/null)" = enabled ]; then
        log_info "$unit is already enabled"
        return 0
    fi
    # enable, not enable --now: starting it from a TTY takes that TTY away
    # mid-bootstrap. It is the next boot's job.
    system_run systemctl enable "$unit" >/dev/null ||
        log_warn "could not enable $unit; enable it before rebooting"
}

cmd_system() {
    local rel count=0
    local -a files=()
    mapfile -t files < <(system_files)
    if [ "${#files[@]}" -eq 0 ]; then
        log_info "no system files in $(system_root)"
        return 0
    fi

    system_resolve_sudo
    for rel in "${files[@]}"; do
        system_install_one "$rel"
        count=$((count + 1))
    done
    log_info "$count system file(s) checked"

    system_enable_greeter
}
