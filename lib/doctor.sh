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
        done < <(pkg_files "$OTHALA_STOW_DIR" "$pkg")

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
    done < <(stow_packages "$OTHALA_STOW_DIR")
}

# Vendor install scripts (rustup, bun, deno, nvm, the various curl | sh
# installers) append to shell rc files. Ours are symlinks into the checkout, so
# an append edits tracked content. ZDOTDIR blunts this by moving the file zsh
# actually reads, which turns most appends into a stray inert ~/.zshrc.
doctor_check_installer_damage() {
    local stray dirty line
    if is_repo_link "$HOME/.zshenv"; then
        for stray in .zshrc .zprofile .zlogin .zlogout; do
            if [ -e "$HOME/$stray" ] && ! is_repo_link "$HOME/$stray"; then
                doctor_note "$HOME/$stray exists, and zsh never reads it: ZDOTDIR points at \$HOME/.config/zsh. An installer most likely wrote it; move anything worth keeping into \$HOME/.config/zsh/conf.d/99-local.zsh and delete the file"
            fi
        done
    fi

    if [ -d "$OTHALA_ROOT/.git" ] && ensure_cmd git; then
        dirty="$(git -C "$OTHALA_ROOT" status --porcelain -- stow 2>/dev/null || true)"
        if [ -n "$dirty" ]; then
            doctor_note "stow/ has uncommitted changes. If they are not yours, something wrote through a symlink:"
            printf '%s\n' "$dirty" | while IFS= read -r line; do
                log_warn "    $line"
            done
        fi
    fi
}

# The look engine: is a look applied, and is every fragment on disk?
doctor_check_look() {
    local state active emitter output missing=0
    state="$(look_state_file)"
    if [ ! -r "$state" ]; then
        doctor_note "no look applied yet; run othala look use <name>"
        return 0
    fi

    active="$(jq -r '.look // "?"' "$state" 2>/dev/null || printf '?')"
    if [ -r "$OTHALA_ROOT/looks/$active/look.json" ]; then
        doctor_ok "look $active applied $(jq -r '.applied_at // "?"' "$state")"
    else
        doctor_problem "look $active is active but $OTHALA_ROOT/looks/$active no longer exists"
    fi

    while IFS= read -r emitter; do
        [ -n "$emitter" ] || continue
        # An emitter may own several files, one per line (lib/emit.sh), and
        # may own none: emit/librewolf.sh has nothing to write until the
        # browser has created a profile.
        while IFS= read -r output || [ -n "$output" ]; do
            [ -n "$output" ] || continue
            if [ ! -r "$output" ]; then
                doctor_problem "$(basename "$emitter" .sh): $output is missing; run othala look reapply"
                missing=$((missing + 1))
            fi
        done < <("$emitter" output)
    done < <(look_emitters)
    [ "$missing" -eq 0 ] && doctor_ok "every look fragment is present"

    if ! ensure_cmd matugen &&
        jq -e -s 'any(.[]; .match_wallpaper == true)' \
            "$OTHALA_ROOT"/looks/*/look.json >/dev/null 2>&1; then
        doctor_note "matugen is not installed; looks that match colours to their wallpaper cannot be applied"
    fi

    if ! thumb_tool >/dev/null; then
        doctor_note "imagemagick is not installed; the switcher shows full-size wallpapers instead of thumbnails"
    fi
    return 0
}

# Wallpapers and fonts (SPECS.md §5). Sizes rather than checksums: doctor is
# run often and hashing the whole collection costs half a second every time.
# `othala assets verify` is the thorough one, and this points at it.
doctor_check_assets() {
    local id file want missing=0 wrong=0 fonts=0 family package
    while IFS= read -r id; do
        [ -n "$id" ] || continue
        if ! file="$(wallpaper_path "$id")"; then
            missing=$((missing + 1))
            continue
        fi
        want="$(jq -r --arg id "$id" '.[$id].bytes' "$(wallpaper_manifest)")"
        [ "$(stat -c %s "$file")" = "$want" ] || wrong=$((wrong + 1))
    done < <(jq -r 'keys[]' "$(wallpaper_manifest)")

    if [ "$wrong" -gt 0 ]; then
        doctor_problem "$wrong wallpaper(s) are not the size the manifest records; run othala assets verify"
    elif [ "$missing" -gt 0 ]; then
        doctor_note "$missing wallpaper(s) are not installed; run othala assets fetch"
    else
        doctor_ok "every wallpaper in the manifest is installed"
    fi

    if ensure_cmd fc-list; then
        while IFS=$'\t' read -r family package; do
            [ -n "$family" ] || continue
            fc-list -q "$family" 2>/dev/null && continue
            doctor_note "font $family is missing; install $package"
            fonts=$((fonts + 1))
        done < <(jq -r 'to_entries[] | "\(.key)\t\(.value.package)"' "$(assets_fonts_manifest)")
        [ "$fonts" -eq 0 ] && doctor_ok "every font the looks name is installed"
    fi
    return 0
}

# The shell backend: is one installed, are its links in place, is it running,
# and is anything it replaces running alongside it?
doctor_check_shell() {
    local name rel target pkg missing=0 stray
    name="$(shell_active || true)"
    if [ -z "$name" ]; then
        doctor_note "no shell backend installed; run othala shell use astral"
        return 0
    fi
    if ! shell_profile "$name" >/dev/null; then
        doctor_problem "shell backend $name is recorded as active but shells/$name no longer exists"
        return 0
    fi
    doctor_ok "shell backend $name"

    while IFS= read -r pkg; do
        [ -n "$pkg" ] || continue
        while IFS= read -r rel; do
            target="$HOME/$rel"
            is_repo_link "$target" && [ -e "$target" ] && continue
            missing=$((missing + 1))
        done < <(pkg_files "$(shell_stow_dir "$name")" "$pkg")
    done < <(shell_packages "$name")
    if [ "$missing" -gt 0 ]; then
        doctor_problem "$name: $missing file(s) not linked; run othala shell use $name"
    else
        doctor_ok "$name: linked"
    fi

    if [ -r "$(shell_hypr_fragment)" ]; then
        doctor_ok "Hyprland knows about $name ($(shell_hypr_fragment))"
    else
        doctor_problem "$(shell_hypr_fragment) is missing; run othala shell use $name"
    fi

    # Two notification daemons is not an error either can report: the second
    # one to ask for the D-Bus name simply never receives anything, and the
    # symptom is notifications silently going to the wrong place.
    while IFS= read -r stray; do
        [ -n "$stray" ] || continue
        if pgrep -x "$stray" >/dev/null 2>&1; then
            doctor_problem "$stray is running, and $name replaces it; stop and disable it"
        fi
    done < <(shell_query "$name" '.replaces // [] | .[]')
    return 0
}

# The root-owned side (SPECS.md §2.4). doctor never uses sudo — it is run
# often and must not ask for a password — so a file it cannot read is reported
# as unknown rather than guessed at.
doctor_check_system() {
    local rel dest matched=0 seen=0
    while IFS= read -r rel; do
        [ -n "$rel" ] || continue
        seen=$((seen + 1))
        dest="/$rel"
        if [ ! -e "$dest" ]; then
            doctor_note "$dest is not installed; run othala system"
            continue
        fi
        if [ ! -r "$dest" ]; then
            doctor_note "$dest is not readable without sudo; cannot compare it"
            continue
        fi
        if cmp -s "$(system_root)/$rel" "$dest"; then
            matched=$((matched + 1))
            continue
        fi
        doctor_note "$dest differs from the repository; othala system backs it up and replaces it"
    done < <(system_files)
    if [ "$seen" -gt 0 ] && [ "$matched" -eq "$seen" ]; then
        doctor_ok "$seen system file(s) match the repository"
    fi

    # No greeter means no way into a session except a TTY, which is a warning
    # rather than a problem only because a TTY is still a way in.
    if ! ensure_cmd systemctl; then
        return 0
    fi
    if [ -z "$(systemctl list-unit-files --no-legend greetd.service 2>/dev/null)" ]; then
        doctor_note "greetd is not installed; nothing presents a login prompt at boot"
    elif [ "$(systemctl is-enabled greetd.service 2>/dev/null)" = enabled ]; then
        doctor_ok "greetd.service is enabled"
    else
        doctor_note "greetd.service is not enabled; boot lands on a TTY (othala system)"
    fi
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
    doctor_check_installer_damage
    doctor_check_look
    doctor_check_assets
    doctor_check_shell
    doctor_check_system
    doctor_check_state

    if [ "$doctor_errors" -gt 0 ]; then
        log_error "$doctor_errors problem(s), $doctor_warnings warning(s)"
        return 1
    fi
    log_info "no problems, $doctor_warnings warning(s)"
    return 0
}
