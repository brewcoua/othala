# shellcheck shell=bash
#
# othala update: the maintenance loop as one command (SPECS.md §2.5, §7,
# docs/90-maintenance.md).
#
# Composition only, the same contract as cmd_bootstrap: every step below is a
# command that exists on its own, so an update that stops halfway is finished
# by running the rest by hand. Logic that belongs to a step belongs in that
# step's library, never here.
#
# The order is the one docs/90-maintenance.md prescribed as seven commands to
# copy and paste, and it matters in three places:
#
#   * the pull comes first, because everything after it acts on what it
#     brought — including this file;
#   * the upgrade comes before sync, so a newly declared package is installed
#     against current databases rather than a stale -Sy;
#   * link comes before the look, because a look's fragments are only read
#     through configs that are already symlinked.
#
# There is no `othala snapshot` around any of it. snap-pac already wraps the
# pacman transaction in a pre/post pair, and every other step here writes into
# $HOME, which is on @home and deliberately not snapshotted.

UPDATE_STEPS=7
update_step_n=0

update_step() {
    update_step_n=$((update_step_n + 1))
    log_step "$update_step_n" "$UPDATE_STEPS" "$*"
}

# HEAD, or empty when this is not a git checkout — which `othala doctor` will
# report as a problem in the last step either way.
update_head() {
    git -C "$OTHALA_ROOT" rev-parse HEAD 2>/dev/null || true
}

# --ff-only: a machine carrying local commits stops here rather than having
# them merged by an update command. That is a decision to make by hand, and
# docs/90-maintenance.md says so.
update_pull() {
    if ! ensure_cmd git; then
        log_warn "git is missing; skipping the pull"
        return 0
    fi
    if [ ! -d "$OTHALA_ROOT/.git" ]; then
        log_warn "$OTHALA_ROOT is not a git checkout; skipping the pull"
        return 0
    fi
    run git -C "$OTHALA_ROOT" pull --ff-only ||
        log_warn "could not fast-forward $OTHALA_ROOT; updating the checkout as it is"
}

cmd_update() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=update
    local before after

    before="$(update_head)"

    update_step "pull"
    update_pull
    after="$(update_head)"

    # bin/othala sourced every library before this function existed, so a pull
    # that moved HEAD has replaced the code the remaining steps would run.
    # Re-exec once, from the new checkout, rather than finishing the update
    # with a mixture of both versions.
    #
    # The guard is what makes it once: the re-executed process sees the same
    # HEAD it pulled, so it would not re-exec anyway, but a pull that races
    # another one must not be able to loop.
    if [ -n "$before" ] && [ -n "$after" ] && [ "$before" != "$after" ] &&
        [ -z "${OTHALA_UPDATE_RESUMED:-}" ]; then
        log_info "the pull moved HEAD to ${after:0:12}; restarting from the new checkout"
        export OTHALA_UPDATE_RESUMED=1
        exec "$OTHALA_ROOT/bin/othala" update
    fi

    update_step "system upgrade"
    pkg_upgrade

    update_step "declared packages"
    cmd_sync pkg

    update_step "links"
    cmd_link

    update_step "look"
    cmd_look reapply

    update_step "system files"
    cmd_system

    # Last, and its exit status is the command's: an update that leaves the
    # machine in a state doctor calls a problem has not succeeded, whatever the
    # steps above reported.
    update_step "doctor"
    cmd_doctor
}
