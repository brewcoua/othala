#!/usr/bin/env bash
#
# Validate the data the look engine reads: every scheme resolves, every look
# names a scheme, a wallpaper and fonts that exist, and the wallpaper manifest
# and the looks agree about each other.
#
# This is `othala look check`, so it cannot drift from what `othala look use`
# will accept: both call the same resolver.
set -eu

OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT

othala="${OTHALA_BIN:-$OTHALA_ROOT/cli/target/debug/othala}"
if [ -z "${OTHALA_BIN:-}" ]; then
    cargo build --quiet --locked --manifest-path "$OTHALA_ROOT/cli/Cargo.toml"
fi
exec "$othala" look check
