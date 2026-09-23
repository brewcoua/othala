#!/usr/bin/env bash
#
# SPECS.md §2.2: every managed application falls into exactly one of three
# categories, and the category decides whether stow owns a package for it.
# Getting that wrong is not a documentation slip — a stowed file an emitter
# also writes is a look switch clobbering a tracked file, and a generated app
# with a stow package is a symlink the emitter writes straight through.
#
# So this check reads the table in SPECS.md and holds the repository to it:
#
#   * no application appears in two categories;
#   * every stowed or hybrid application has a directory in stow/;
#   * every directory in stow/ is named by the table;
#   * no generated application has one.
set -eu

# shellcheck source-path=SCRIPTDIR/..
OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"

specs="$OTHALA_ROOT/SPECS.md"
failures=0
fail() {
    log_error "$*"
    failures=$((failures + 1))
}

# The applications named in one row of the §2.2 table, one per line. The row
# is found by its bold category name, and the names are the backticked words
# in its last column.
category() {
    local row
    row="$(grep -m1 "^| \*\*$1\*\* |" "$specs" || true)"
    if [ -z "$row" ]; then
        fail "SPECS.md §2.2 has no $1 row; this check cannot verify anything"
        return 1
    fi
    # The row ends with a trailing pipe, so the applications are what is left
    # after dropping it and everything before the last one.
    local column="${row%|}" bt
    # A backtick inside single quotes reads as a command substitution, so the
    # pattern is built from a variable rather than written literally.
    bt="$(printf '\140')"
    printf '%s\n' "${column##*|}" | grep -o "${bt}[^${bt}]\+${bt}" | tr -d "$bt"
}

mapfile -t stowed < <(category Stowed)
mapfile -t hybrid < <(category Hybrid)
mapfile -t generated < <(category Generated)
[ "$failures" -eq 0 ] || exit 1

log_info "§2.2 names ${#stowed[@]} stowed, ${#hybrid[@]} hybrid and ${#generated[@]} generated applications"

contains() {
    local needle="$1" item
    shift
    for item in "$@"; do
        [ "$item" = "$needle" ] && return 0
    done
    return 1
}

# Exactly one category, which is the rule §2.2 states outright.
for app in "${stowed[@]}"; do
    contains "$app" "${hybrid[@]}" && fail "$app is both stowed and hybrid"
    contains "$app" "${generated[@]}" && fail "$app is both stowed and generated"
done
for app in "${hybrid[@]}"; do
    contains "$app" "${generated[@]}" && fail "$app is both hybrid and generated"
done

# The table and stow/ describe the same thing from two sides, so they have to
# agree in both directions.
for app in "${stowed[@]}" "${hybrid[@]}"; do
    [ -d "$OTHALA_STOW_DIR/$app" ] ||
        fail "$app is stowed or hybrid in §2.2 but stow/$app does not exist"
done

for app in "${generated[@]}"; do
    [ -d "$OTHALA_STOW_DIR/$app" ] &&
        fail "$app is generated in §2.2 but stow/$app exists; an emitter would write through the symlink"
done

while IFS= read -r pkg; do
    contains "$pkg" "${stowed[@]}" "${hybrid[@]}" ||
        fail "stow/$pkg is not named by the §2.2 table; classify it before linking it"
done < <(find "$OTHALA_STOW_DIR" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort)

if [ "$failures" -gt 0 ]; then
    log_error "$failures problem(s) against SPECS.md §2.2"
    exit 1
fi
log_info "every application is in exactly one category, and stow/ agrees"
