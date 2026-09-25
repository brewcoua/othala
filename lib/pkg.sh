# shellcheck shell=bash
#
# Package reconciliation: othala sync (SPECS.md §7, §9).
#
# What is declared lives in packages/<set>.json, each splitting `pacman` from
# `aur`, plus `[packages] extra` in local.toml for the one-off things a single
# machine needs. Reconciling means installing what is declared and missing.
#
# It never removes anything. Nothing here can tell a package this repository
# used to declare from one installed by hand, so pruning would be guesswork
# with root privileges — `pacman -Qdtq` is the tool for that, by hand.

pkg_manifest() {
    local file="$OTHALA_ROOT/packages/$1.json"
    [ -r "$file" ] || die "unknown package set: $1 (packages/$1.json does not exist)"
    printf '%s' "$file"
}

pkg_sets() {
    find "$OTHALA_ROOT/packages" -maxdepth 1 -name '*.json' 2>/dev/null |
        sed -e 's|.*/||' -e 's|\.json$||' | sort
}

# The sets sync installs when it is given none.
#
# A backend's own set is left out: `othala shell use` installs that one, and
# installing every backend's packages would defeat the point of having
# backends (SPECS.md §6). The installed backend is included, so a machine
# already running one keeps it current.
pkg_sets_default() {
    local set active
    active="$(shell_active || true)"
    while IFS= read -r set; do
        [ -n "$set" ] || continue
        case "$set" in
        shell-*)
            if [ -n "$active" ] && [ "$set" = "shell-$active" ]; then
                printf '%s\n' "$set"
            fi
            ;;
        *) printf '%s\n' "$set" ;;
        esac
    done < <(pkg_sets)
}

# Every package of one kind (pacman or aur) declared by the named sets.
pkg_declared() {
    local kind="$1" set
    shift
    for set in "$@"; do
        jq -r --arg kind "$kind" '(.[$kind] // []) | .[]' "$(pkg_manifest "$set")"
    done | sort -u
}

pkg_extra() {
    local_toml_json | jq -r '.packages.extra // [] | .[]'
}

# Of the names on stdin, the ones pacman does not report as installed.
#
# A package installed under a name that only *provides* the declared one reads
# as missing here. That costs an entry in the summary and nothing else, because
# every install below passes --needed.
pkg_missing() {
    local index
    index="$(mktemp)"
    pacman -Qq 2>/dev/null | sort >"$index"
    sort -u | comm -23 - "$index"
    rm -f "$index"
}

# pacman needs root and paru refuses to run as it, so the privilege decision
# belongs to the caller of each, not to a shared wrapper.
#
# The operation is a parameter because two callers need different ones and
# neither should be spelled in terms of the other: `sync` installs a named list
# with -S --needed, `update` upgrades the whole system with -Syu. The default
# is sync's, which is the older caller.
pkg_pacman_cmd() {
    local -a op=("$@") cmd=()
    if [ "${#op[@]}" -eq 0 ]; then
        op=(-S --needed)
    fi
    if [ "$(id -u)" != 0 ]; then
        require_cmd sudo
        cmd=(sudo)
    fi
    cmd+=(pacman "${op[@]}")
    if [ "${OTHALA_NOCONFIRM:-0}" = 1 ]; then
        cmd+=(--noconfirm)
    fi
    printf '%s\n' "${cmd[@]}"
}

# paru by preference, yay if that is what the machine has. OTHALA_AUR_HELPER
# overrides both; nothing in the repository depends on which one answers.
pkg_aur_helper() {
    local -a candidates=(paru yay)
    local helper
    if [ -n "${OTHALA_AUR_HELPER:-}" ]; then
        candidates=("$OTHALA_AUR_HELPER" "${candidates[@]}")
    fi
    for helper in "${candidates[@]}"; do
        if ensure_cmd "$helper"; then
            printf '%s' "$helper"
            return 0
        fi
    done
    return 1
}

# Upgrade everything installed, for `othala update`.
#
# One transaction, through the AUR helper when there is one: a helper covers
# the official repositories too, so `pacman -Syu` followed by `paru -Syu` would
# refresh the databases twice and leave the machine partially upgraded in
# between — which is the one state Arch tells you never to be in.
pkg_upgrade() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=pkg
    local helper
    local -a cmd=()
    if ! ensure_cmd pacman; then
        log_warn "pacman is missing; skipping the system upgrade (SPECS.md §9)"
        return 0
    fi
    helper="$(pkg_aur_helper || true)"
    if [ -n "$helper" ]; then
        cmd=("$helper" -Syu)
        if [ "${OTHALA_NOCONFIRM:-0}" = 1 ]; then
            cmd+=(--noconfirm)
        fi
    else
        mapfile -t cmd < <(pkg_pacman_cmd -Syu)
        log_warn "no AUR helper found; AUR packages will not be upgraded"
    fi
    log_info "upgrading with ${cmd[*]}"
    # snap-pac wraps this in a snapper pre/post pair on its own, which is why
    # `othala update` does not put `othala snapshot` in front of it.
    run "${cmd[@]}"
}

pkg_install_repo() {
    local -a cmd=()
    mapfile -t cmd < <(pkg_pacman_cmd)
    run "${cmd[@]}" "$@"
}

pkg_install_aur() {
    local helper="$1"
    shift
    local -a cmd=("$helper" -S --needed)
    if [ "${OTHALA_NOCONFIRM:-0}" = 1 ]; then
        cmd+=(--noconfirm)
    fi
    run "${cmd[@]}" "$@"
}

# --- packages --------------------------------------------------------------

pkg_sync_packages() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=pkg
    local -a sets=("$@")
    local set
    if [ "${#sets[@]}" -eq 0 ]; then
        mapfile -t sets < <(pkg_sets_default)
    fi
    [ "${#sets[@]}" -gt 0 ] || die "no package sets found in $OTHALA_ROOT/packages"
    for set in "${sets[@]}"; do
        pkg_manifest "$set" >/dev/null
    done

    # Nothing in here is portable, and pretending otherwise would run pacman
    # commands on a machine that has no pacman.
    ensure_cmd pacman || die "pacman is missing; package sets are Arch-only (SPECS.md §9)"

    local -a repo=() aur=() extra=()
    mapfile -t repo < <(pkg_declared pacman "${sets[@]}" | pkg_missing)
    mapfile -t aur < <(pkg_declared aur "${sets[@]}" | pkg_missing)
    mapfile -t extra < <(pkg_extra | pkg_missing)

    log_info "package sets: ${sets[*]}"

    if [ "${#repo[@]}" -gt 0 ]; then
        log_info "installing ${#repo[@]} package(s) from the repositories"
        pkg_install_repo "${repo[@]}"
    fi

    # An extra goes through the AUR helper when there is one, because a helper
    # covers the official repositories too and local.toml does not say which
    # side an extra came from.
    local helper=""
    helper="$(pkg_aur_helper || true)"
    if [ "${#aur[@]}" -gt 0 ] || [ "${#extra[@]}" -gt 0 ]; then
        if [ -n "$helper" ]; then
            log_info "installing $((${#aur[@]} + ${#extra[@]})) package(s) with $helper"
            pkg_install_aur "$helper" "${aur[@]}" "${extra[@]}"
        elif [ "${#aur[@]}" -gt 0 ]; then
            log_warn "no AUR helper found; ${aur[*]} stay missing (install.sh installs paru)"
            if [ "${#extra[@]}" -gt 0 ]; then
                pkg_install_repo "${extra[@]}"
            fi
        else
            pkg_install_repo "${extra[@]}"
        fi
    fi

    if [ "${#repo[@]}" -eq 0 ] && [ "${#aur[@]}" -eq 0 ] && [ "${#extra[@]}" -eq 0 ]; then
        log_info "every declared package is installed"
    fi
}

# --- plugins ---------------------------------------------------------------

# lazy.nvim's lockfile is the declaration, so this restores rather than
# updates: bootstrap must reproduce the plugin set that was committed, and
# moving it is a decision made by hand (docs/90-maintenance.md).
pkg_sync_nvim_plugins() {
    local config="${XDG_CONFIG_HOME:-$HOME/.config}/nvim/init.lua"
    if ! ensure_cmd nvim; then
        log_warn "nvim is not installed; skipping its plugins"
        return 0
    fi
    if [ ! -e "$config" ]; then
        log_warn "no $config yet; run othala link, then othala sync plugins"
        return 0
    fi
    log_info "restoring Neovim plugins from lazy-lock.json"
    run nvim --headless '+Lazy! restore' +qa || log_warn "lazy.nvim reported a problem"
}

# tpm is cloned rather than packaged — that is what "cloned by bootstrap, not
# by this file" in tmux.conf refers to. tmux.conf pins it beside the config
# instead of tpm's own ~/.tmux default, so the path is repeated here.
pkg_tmux_plugin_dir() {
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/tmux/plugins"
}

pkg_sync_tmux_plugins() {
    local dir tpm
    dir="$(pkg_tmux_plugin_dir)"
    tpm="$dir/tpm"
    if ! ensure_cmd tmux; then
        log_warn "tmux is not installed; skipping its plugins"
        return 0
    fi
    require_cmd git

    if [ -d "$tpm/.git" ]; then
        run git -C "$tpm" pull --quiet --ff-only || log_warn "could not update tpm"
    else
        log_info "cloning tpm into $dir"
        run mkdir -p "$dir"
        run git clone --quiet --depth 1 https://github.com/tmux-plugins/tpm "$tpm"
    fi

    if [ "$DRY_RUN" = 1 ]; then
        log_info "would install the tmux plugins tmux.conf declares"
        return 0
    fi
    if [ ! -x "$tpm/bin/install_plugins" ]; then
        log_warn "$tpm/bin/install_plugins is missing; run prefix + I inside tmux instead"
        return 0
    fi
    # tpm reads the path from the tmux environment, which only exists once a
    # server has read tmux.conf. Passing it explicitly works with no server.
    log_info "installing tmux plugins"
    TMUX_PLUGIN_MANAGER_PATH="$dir/" "$tpm/bin/install_plugins" >/dev/null ||
        log_warn "tpm could not install every plugin"
}

pkg_sync_plugins() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=plugins
    pkg_sync_nvim_plugins
    pkg_sync_tmux_plugins
}

# --- command ---------------------------------------------------------------

cmd_sync() {
    # shellcheck disable=SC2034 # read by log_line, lib/common.sh
    local log_scope=sync
    require_cmd jq
    local what="${1:-all}"
    shift || true

    case "$what" in
    pkg | pkgs | packages) pkg_sync_packages "$@" ;;
    plugins) pkg_sync_plugins ;;
    all)
        pkg_sync_packages
        pkg_sync_plugins
        ;;
    *)
        die "unknown sync target: $what (pkg, plugins, all)"
        ;;
    esac
}
