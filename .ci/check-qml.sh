#!/usr/bin/env bash
#
# Syntax-check QML. A shell backend's QML is only parsed when Quickshell
# starts, and a shell that will not start is a session with no bar, no
# launcher and no way to lock.
#
# This checks syntax only. qmllint cannot resolve Quickshell's own modules
# without its qmltypes, so every Quickshell type reads as unknown and the
# semantic warnings are all false: [unqualified], [missing-property],
# [import], [unresolved-type] and the [required] properties that Variants and
# Repeater inject. Those are filtered out here deliberately; a [syntax] error
# is real, and is what this hook is for.
#
# Takes files as arguments (pre-commit passes them) or checks every .qml file
# of the shells and of lib/, tracked or not yet added. Skips loudly rather
# than failing when qmllint is absent: it ships with qt6-declarative, which
# is a dependency of quickshell, so a machine running astral has it and a
# machine only editing the repository may not.
set -eu

root="$(dirname "$(dirname "$(readlink -f "$0")")")"

qmllint="${OTHALA_QMLLINT:-}"
if [ -z "$qmllint" ]; then
    # Qt 6's first: Arch's /usr/bin/qmllint is Qt 5's, which exits 255 on
    # Qt 6 QML without printing why, so a syntax error passed unseen.
    for candidate in \
        /usr/lib/qt6/bin/qmllint \
        /usr/lib64/qt6/bin/qmllint \
        qmllint-qt6 qmllint \
        /usr/lib/qt/bin/qmllint; do
        if command -v "$candidate" >/dev/null 2>&1; then
            qmllint="$candidate"
            break
        fi
    done
fi

if [ -z "$qmllint" ]; then
    printf '%s\n' \
        "warn: qmllint not found, skipping the QML syntax check." \
        "warn: install qt6-declarative, or set OTHALA_QMLLINT to a qmllint binary." >&2
    exit 0
fi

files=("$@")
if [ "${#files[@]}" -eq 0 ]; then
    mapfile -t files < <(git -C "$root" ls-files -co --exclude-standard -- 'shells/*.qml' 'lib/*.qml')
fi

status=0
for file in "${files[@]}"; do
    [ -f "$file" ] || continue
    output="$("$qmllint" "$file" 2>&1 || true)"
    if printf '%s\n' "$output" | grep -q '\[syntax\]'; then
        printf '%s\n' "error: $file does not parse as QML" >&2
        printf '%s\n' "$output" | grep -B1 -A2 '\[syntax\]' >&2
        status=1
    fi
done

exit "$status"
