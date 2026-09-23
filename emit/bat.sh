#!/usr/bin/env bash
#
# bat pager. SPECS.md §3.5.
#
# bat reads themes from $(bat --config-dir)/themes and finds them by name, so
# this emitter writes into that directory rather than into the state
# directory: `--theme="othala"` in the stowed bat config is what points at it.
#
# The format is a TextMate .tmTheme, an XML property list. bat does not read
# one directly: it reads the binary theme set built by `bat cache --build`,
# which is why this is one of the few emitters whose reload hook has to run
# for the new colours to exist at all.
set -eu

# shellcheck source-path=SCRIPTDIR/..
emit_self="$(readlink -f "$0")"
OTHALA_ROOT="${OTHALA_ROOT:-$(dirname "$(dirname "$emit_self")")}"
export OTHALA_ROOT
# shellcheck source=lib/common.sh
. "$OTHALA_ROOT/lib/common.sh"
# shellcheck source=lib/emit.sh
. "$OTHALA_ROOT/lib/emit.sh"

emit_output() {
    printf '%s' "${XDG_CONFIG_HOME:-$HOME/.config}/bat/themes/othala.tmTheme"
}

# One scope rule: a name, the scopes it covers, a role, and an optional
# fontStyle. Colours are the same role-to-syntax mapping Neovim uses in
# stow/nvim/.config/nvim/lua/look.lua, so a file looks the same in the editor
# and in the pager.
bat_scope() {
    local name="$1" scope="$2" role="$3" style="${4-}"
    printf '        <dict>\n'
    printf '            <key>name</key><string>%s</string>\n' "$name"
    printf '            <key>scope</key><string>%s</string>\n' "$scope"
    printf '            <key>settings</key>\n            <dict>\n'
    printf '                <key>foreground</key><string>%s</string>\n' "$(emit_color "$role")"
    [ -z "$style" ] || printf '                <key>fontStyle</key><string>%s</string>\n' "$style"
    printf '            </dict>\n        </dict>\n'
}

emit_render() {
    printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>'
    printf '%s\n' '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">'
    printf '<!--\n'
    emit_header ' '
    printf '%s\n' '-->'
    printf '%s\n' '<plist version="1.0">' '<dict>'
    printf '    <key>name</key><string>othala</string>\n'
    printf '    <key>settings</key>\n    <array>\n'

    # The first entry carries no scope: it is the editor-wide background and
    # foreground every other rule is read against.
    printf '        <dict>\n            <key>settings</key>\n            <dict>\n'
    printf '                <key>background</key><string>%s</string>\n' "$(emit_color base)"
    printf '                <key>foreground</key><string>%s</string>\n' "$(emit_color on_surface)"
    printf '                <key>caret</key><string>%s</string>\n' "$(emit_color primary)"
    printf '                <key>lineHighlight</key><string>%s</string>\n' "$(emit_color surface)"
    printf '                <key>selection</key><string>%s</string>\n' "$(emit_color overlay)"
    printf '                <key>invisibles</key><string>%s</string>\n' "$(emit_color on_surface_dim)"
    printf '                <key>gutter</key><string>%s</string>\n' "$(emit_color base)"
    printf '                <key>gutterForeground</key><string>%s</string>\n' "$(emit_color on_surface_dim)"
    printf '            </dict>\n        </dict>\n'

    bat_scope Comment 'comment, punctuation.definition.comment' on_surface_dim italic
    bat_scope String 'string, constant.character' success
    bat_scope Number 'constant.numeric, constant.language' tertiary
    bat_scope Escape 'constant.character.escape' accent
    bat_scope Keyword 'keyword, storage, storage.modifier' primary
    bat_scope Operator 'keyword.operator, punctuation.separator' on_surface
    bat_scope Function 'entity.name.function, support.function, meta.function-call' secondary
    bat_scope Type 'entity.name.type, entity.name.class, storage.type, support.type, support.class' accent
    bat_scope Variable 'variable, variable.parameter, variable.other' on_surface
    bat_scope Tag 'entity.name.tag' primary
    bat_scope Attribute 'entity.other.attribute-name' tertiary
    bat_scope Invalid 'invalid, invalid.illegal' error

    # Diffs and Markdown, the two things a pager is pointed at most often.
    bat_scope Inserted 'markup.inserted' success
    bat_scope Deleted 'markup.deleted' error
    bat_scope Changed 'markup.changed' warning
    bat_scope Heading 'markup.heading, entity.name.section' primary bold
    bat_scope Link 'markup.underline.link, string.other.link' secondary underline
    bat_scope Quote 'markup.quote' on_surface_dim italic

    printf '    </array>\n</dict>\n</plist>\n'
}

# bat serves colours from its cache, not from the theme file, so the look is
# not applied until the cache is rebuilt. It is slow enough to notice and
# quiet enough to hide: neither its progress nor a missing bat is a reason for
# a look switch to fail.
emit_reload() {
    ensure_cmd bat || return 0
    run bat cache --build >/dev/null 2>&1 || log_warn "bat cache --build failed; bat keeps its previous colours"
    return 0
}

emit_run "$@"
