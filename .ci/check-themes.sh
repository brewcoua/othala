#!/usr/bin/env bash
#
# Validate the data the theme engine reads: every scheme resolves, every theme
# names a scheme, a wallpaper and fonts that exist, and the wallpaper manifest
# and the presets agree about each other.
#
# This is `othala theme check`, so it cannot drift from what `othala preset use`
# will accept: both call the same resolver.
# shellcheck source-path=SCRIPTDIR/..
set -eu

OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT
# shellcheck source=.ci/lib.sh
. "$OTHALA_ROOT/.ci/lib.sh"

exec "$(find_othala)" theme check
