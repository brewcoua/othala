#!/usr/bin/env bash
#
# Unit tests for the Pi extensions' pure logic (modules/tools/pi/test). Node
# strips TypeScript types itself, so there is nothing to build or install.
set -eu

root="$(dirname "$(dirname "$(readlink -f "$0")")")"
cd "$root"

command -v node >/dev/null 2>&1 || {
    printf '%s\n' "error: node is not installed (the pi module's packages include it)" >&2
    exit 1
}

exec node --test modules/tools/pi/test/
