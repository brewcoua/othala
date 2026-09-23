# shellcheck shell=bash
#
# othala doctor: verify, change nothing, exit non-zero on a real problem.
# Warnings describe things that are not yet wrong, and do not affect the exit
# code.

doctor_errors=0
doctor_warnings=0

doctor_ok() {
    log_info "ok: $*"
}

doctor_problem() {
    log_error "$*"
    doctor_errors=$((doctor_errors + 1))
}

doctor_note() {
    log_warn "$*"
    doctor_warnings=$((doctor_warnings + 1))
}

doctor_check_deps() {
    local cmd
    for cmd in git stow jq; do
        if ensure_cmd "$cmd"; then
            doctor_ok "$cmd present"
        else
            doctor_problem "required command missing: $cmd"
        fi
    done
}

doctor_check_repo() {
    if [ -d "$OTHALA_ROOT/.git" ]; then
        doctor_ok "repository at $OTHALA_ROOT"
    else
        doctor_problem "$OTHALA_ROOT is not a git checkout of othala"
    fi
    if [ "$(readlink -f "$OTHALA_ROOT/bin/oth" 2>/dev/null)" = "$OTHALA_ROOT/bin/othala" ]; then
        doctor_ok "bin/oth aliases bin/othala"
    else
        doctor_problem "bin/oth does not resolve to bin/othala"
    fi
}

doctor_check_platform() {
    if is_arch; then
        doctor_ok "running on Arch Linux"
    else
        doctor_note "not Arch Linux (found $(detect_os_id)); package and service commands will not work"
    fi
}

# Every file a package owns must be a symlink pointing back into the repository.
doctor_check_links() {
    local pkg rel target broken unlinked foreign
    while IFS= read -r pkg; do
        broken=0
        unlinked=0
        foreign=0
        while IFS= read -r rel; do
            target="$HOME/$rel"
            if is_repo_link "$target"; then
                [ -e "$target" ] || broken=$((broken + 1))
            elif [ -e "$target" ] || [ -L "$target" ]; then
                foreign=$((foreign + 1))
            else
                unlinked=$((unlinked + 1))
            fi
        done < <(pkg_files "$pkg")

        if [ "$broken" -gt 0 ]; then
            doctor_problem "$pkg: $broken link(s) point at a missing file"
        fi
        if [ "$foreign" -gt 0 ]; then
            doctor_problem "$pkg: $foreign path(s) occupied by something othala does not own; run othala link"
        fi
        if [ "$unlinked" -gt 0 ]; then
            doctor_note "$pkg: $unlinked file(s) not linked; run othala link $pkg"
        fi
        if [ "$broken" -eq 0 ] && [ "$foreign" -eq 0 ] && [ "$unlinked" -eq 0 ]; then
            doctor_ok "$pkg: linked"
        fi
    done < <(stow_packages)
}

doctor_check_state() {
    if [ -f "$OTHALA_CONFIG_DIR/local.toml" ]; then
        doctor_ok "machine config at $OTHALA_CONFIG_DIR/local.toml"
    else
        doctor_note "no $OTHALA_CONFIG_DIR/local.toml yet (SPECS.md §9)"
    fi
}

cmd_doctor() {
    doctor_check_deps
    doctor_check_repo
    doctor_check_platform
    doctor_check_links
    doctor_check_state

    if [ "$doctor_errors" -gt 0 ]; then
        log_error "$doctor_errors problem(s), $doctor_warnings warning(s)"
        return 1
    fi
    log_info "no problems, $doctor_warnings warning(s)"
    return 0
}
