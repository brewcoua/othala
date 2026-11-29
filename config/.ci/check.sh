#!/usr/bin/env bash
#
# Run only the config files through the shared pre-commit gate.
set -eu

root="$(dirname "$(dirname "$(dirname "$(readlink -f "$0")")")")"
exec "$root/.ci/check.sh" --config-only "$@"
