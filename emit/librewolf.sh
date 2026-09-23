#!/usr/bin/env bash
#
# LibreWolf browser chrome. SPECS.md §3.5.
#
# The awkward one. A LibreWolf profile directory is named
# <random>.<profile>, so nothing inside it has a path stow could target, and
# the usual arrangement — hand-written file includes generated fragment — has
# to run backwards: the generated userChrome.css is what lands in the profile,
# and it @imports the hand-written ~/.librewolf/chrome.css that stow does own.
# Shape stays tracked, appearance stays generated, and neither file needs to
# know what the profile is called.
#
# Every profile in profiles.ini is written, because a look is a property of the
# machine and not of whichever profile happens to be default.
set -eu

# shellcheck source-path=SCRIPTDIR/..
emit_self="$(readlink -f "$0")"
OTHALA_ROOT="${OTHALA_ROOT:-$(dirname "$(dirname "$emit_self")")}"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"
# shellcheck source=lib/emit.sh
. "$OTHALA_ROOT/lib/emit.sh"

librewolf_home() {
    printf '%s' "$HOME/.librewolf"
}

# Absolute path of every profile listed in profiles.ini. Silent when LibreWolf
# has never run: a fresh machine has no profile, and that is not an error —
# the first launch creates one and `othala look reapply` fills it in.
librewolf_profiles() {
    local ini
    ini="$(librewolf_home)/profiles.ini"
    [ -r "$ini" ] || return 0
    awk -v home="$(librewolf_home)" '
        function flush() {
            if (path != "") print (rel == "0" ? path : home "/" path)
            path = ""; rel = "1"
        }
        /^\[/ { flush(); next }
        {
            eq = index($0, "=")
            if (eq == 0) next
            key = substr($0, 1, eq - 1)
            val = substr($0, eq + 1)
            if (key == "Path") path = val
            else if (key == "IsRelative") rel = val
        }
        END { flush() }
    ' "$ini"
}

# Only profiles that exist on disk. profiles.ini outlives the directories it
# names — a profile deleted by hand leaves its entry behind — and a stale entry
# must not be able to fail a look switch.
emit_output() {
    local profile
    while IFS= read -r profile; do
        [ -d "$profile" ] || continue
        printf '%s\n' "$profile/chrome/userChrome.css"
    done < <(librewolf_profiles)
}

emit_render() {
    printf '/*\n'
    emit_header ' *'
    printf ' */\n\n'

    # @import has to precede every rule, so the hand-written sheet is pulled in
    # before the variables it reads are defined. CSS resolves custom properties
    # at use, not at import, so the order costs nothing.
    printf '@import url("file://%s/chrome.css");\n\n' "$(librewolf_home)"

    printf ':root {\n'
    emit_query '.colors | to_entries[] | "  --othala-\(.key | gsub("_"; "-")): \(.value);"'
    cat <<CSS

  --othala-radius: $(emit_shape radius)px;
  --othala-gap: $(emit_shape gap)px;
  --othala-border-width: $(emit_shape border)px;
  --othala-font-ui: "$(emit_font ui)";
  --othala-font-size: $(emit_font size)px;
}
CSS
}

# userChrome.css is parsed once, when the window opens. There is no supported
# way to reload it from outside the browser, so a look switch reaches LibreWolf
# at its next start.
emit_reload() {
    :
}

emit_run "$@"
