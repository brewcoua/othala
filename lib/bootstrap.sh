# shellcheck shell=bash
#
# othala bootstrap: take a machine from a fresh checkout to a working desktop
# (SPECS.md §10, docs/01-bootstrap.md).
#
# Composition only. Every step below is a command that exists on its own, and
# that is the contract: a bootstrap which stops halfway is resumed by running
# the remaining steps by hand, and any single step can be re-run afterwards.
# Logic that belongs to a step belongs in that step's library, never here.
#
# The order matters in five places:
#
#   * packages first, because every later step calls a program;
#   * assets before looks, because a look that matches its colours to its
#     wallpaper cannot resolve without the image;
#   * links before the look, because the fragments a look writes are only read
#     through configs that are already symlinked;
#   * the system files after the shell backend, because the greeter they
#     configure launches the session the backend has to be ready for;
#   * chsh last, so a failure never leaves an account with an unusable shell.

BOOTSTRAP_STEPS=10
bootstrap_step_n=0

bootstrap_step() {
    bootstrap_step_n=$((bootstrap_step_n + 1))
    log_step "$bootstrap_step_n" "$BOOTSTRAP_STEPS" "$*"
}

# The look to apply, in the order of increasing desperation: what was asked
# for, what this machine already had, then any look at all — a machine with no
# local.toml is the normal first-boot case and must not stop here.
bootstrap_look() {
    local name="${OTHALA_LOOK:-}"
    [ -n "$name" ] || name="$(look_default 2>/dev/null || true)"
    if [ -z "$name" ]; then
        if [ -d "$OTHALA_ROOT/looks/nocturne" ]; then
            name=nocturne
        else
            name="$(look_names | head -1)"
        fi
        [ -n "$name" ] || die "no looks in $OTHALA_ROOT/looks"
        log_warn "local.toml names no look; applying $name (othala look use <name> changes it)"
    fi
    printf '%s' "$name"
}

# Enabled, not started. A socket unit only has to be listening, and starting a
# user service from a TTY mid-bootstrap asks it to find a Wayland session that
# does not exist yet.
bootstrap_services() {
    local -a units=(
        foot-server.socket
        pipewire.socket
        pipewire-pulse.socket
        wireplumber.service
        gpg-agent.socket
    )
    local unit
    if ! ensure_cmd systemctl; then
        log_warn "no systemctl; skipping user services"
        return 0
    fi
    for unit in "${units[@]}"; do
        # list-unit-files exits zero with no rows when nothing matches, so
        # the output is what says whether the unit is there.
        if [ -z "$(systemctl --user list-unit-files --no-legend "$unit" 2>/dev/null)" ]; then
            log_warn "no user unit $unit on this machine; skipping it"
            continue
        fi
        run systemctl --user enable "$unit" >/dev/null ||
            log_warn "could not enable $unit"
    done
}

# chsh, and only when it would change something: it prompts for a password, and
# a bootstrap that asks for one it does not need trains the wrong reflex.
bootstrap_login_shell() {
    local zsh current
    if ! zsh="$(command -v zsh)"; then
        log_warn "zsh is not installed; leaving the login shell alone"
        return 0
    fi
    current="$(getent passwd "$(id -un)" 2>/dev/null | cut -d: -f7)"
    if [ "$current" = "$zsh" ]; then
        log_info "login shell is already $zsh"
        return 0
    fi
    if ! grep -qxF "$zsh" /etc/shells 2>/dev/null; then
        log_warn "$zsh is not listed in /etc/shells; chsh would refuse it"
        return 0
    fi
    if ! ensure_cmd chsh; then
        log_warn "chsh is missing; set the login shell by hand"
        return 0
    fi
    run chsh -s "$zsh" || log_warn "chsh failed; set the login shell by hand"
    log_info "log out and back in for the login shell to take effect"
}

cmd_bootstrap() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=bootstrap
    # install.sh refuses on a non-Arch system, but bootstrap is also run
    # directly from a checkout, where nothing has refused anything yet. It
    # comes before the dependency check so that the wrong distribution is
    # reported as itself rather than as a missing stow.
    is_arch || die "othala bootstrap provisions Arch (this is $(detect_os_id)); SPECS.md §1"

    require_cmd git
    require_cmd jq
    require_cmd stow

    local look backend
    look="$(bootstrap_look)"
    backend="${OTHALA_SHELL_BACKEND:-astral}"
    shell_profile "$backend" >/dev/null || die "unknown shell backend: $backend"

    bootstrap_step "packages"
    cmd_sync pkg

    bootstrap_step "assets"
    cmd_assets fetch

    bootstrap_step "links"
    cmd_link

    bootstrap_step "plugins"
    cmd_sync plugins

    bootstrap_step "look catalogue"
    cmd_look index

    bootstrap_step "look $look"
    cmd_look use "$look"

    bootstrap_step "shell backend $backend"
    cmd_shell use "$backend"

    bootstrap_step "system files"
    cmd_system

    bootstrap_step "user services"
    bootstrap_services

    bootstrap_step "login shell"
    bootstrap_login_shell

    log_info "bootstrap complete; othala doctor checks the result"
}
