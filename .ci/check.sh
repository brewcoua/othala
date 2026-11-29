#!/usr/bin/env bash
#
# Every static check, over every file. The checks themselves live in
# .pre-commit-config.yaml so that the hooks git runs and the command you run
# by hand cannot disagree.
#
# Arguments are passed through: .ci/check.sh --hook-stage pre-push, or
# .ci/check.sh shellcheck to run one hook.
set -eu

root="$(dirname "$(dirname "$(readlink -f "$0")")")"
cd "$root"

if [ "${1:-}" = --config-only ]; then
    shift
    mapfile -d '' -t files < <(git ls-files -z -- config/)
    set -- "$@" --files "${files[@]}"
else
    set -- --all-files "$@"
fi

if command -v pre-commit >/dev/null 2>&1; then
    exec pre-commit run "$@"
fi

# No pre-commit on PATH: borrow one. This works, but git's own hooks need it
# installed, so prefer `uv tool install pre-commit && pre-commit install`.
if command -v uvx >/dev/null 2>&1; then
    exec uvx pre-commit run "$@"
fi

printf '%s\n' \
    "error: pre-commit is not installed." \
    "Install it with: uv tool install pre-commit && pre-commit install" >&2
exit 1
