#!/usr/bin/env bash
#
# Syntax-check Lua. Hyprland reads modules/desktop/hyprland/home/**.lua and
# Neovim reads modules/tools/nvim/home/**.lua, and in both cases a syntax error is only discovered when
# the session or the editor next starts, which is the worst moment for it.
#
# Takes files as arguments (pre-commit passes them) or checks every tracked
# .lua file.
set -eu

root="$(dirname "$(dirname "$(readlink -f "$0")")")"

# The first of these that exists, or whatever OTHALA_LUA names. Neovim is the
# fallback because it is in the nvim module's packages, so a machine running othala
# always has one of them.
lua_tool="${OTHALA_LUA:-}"
for candidate in ${lua_tool:+"$lua_tool"} luac luac5.4 luac5.1 lua luajit nvim; do
    if command -v "$candidate" >/dev/null 2>&1; then
        lua_tool="$candidate"
        break
    fi
done
[ -n "$lua_tool" ] || {
    printf '%s\n' "error: no Lua available (tried luac, lua, luajit, nvim)" >&2
    exit 1
}

lua_check() {
    local file="$1"
    case "$lua_tool" in
    luac*)
        "$lua_tool" -p "$file"
        ;;
    lua | luajit)
        "$lua_tool" -e "local f, e = loadfile('$file'); if not f then io.stderr:write(e, '\n'); os.exit(1) end"
        ;;
    nvim)
        nvim --headless -u NONE -c \
            "lua local f, e = loadfile('$file'); if not f then io.stderr:write(e, '\n'); vim.cmd('cq') end" \
            -c q 2>&1
        ;;
    esac
}

files=("$@")
if [ "${#files[@]}" -eq 0 ]; then
    mapfile -t files < <(git -C "$root" ls-files '*.lua')
fi

status=0
for file in "${files[@]}"; do
    [ -f "$file" ] || continue
    if ! lua_check "$file"; then
        printf '%s\n' "error: $file does not parse as Lua" >&2
        status=1
    fi
done

exit "$status"
