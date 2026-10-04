#!/usr/bin/env bash
#
# Validate the data the theme engine reads: every scheme resolves, every theme
# names a scheme, a wallpaper and fonts that exist, and the wallpaper manifest
# and the themes agree about each other.
#
# This is `othala theme check`, so it cannot drift from what `othala theme use`
# will accept: both call the same resolver.
set -eu

OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT

othala="${OTHALA_BIN:-$OTHALA_ROOT/cli/target/debug/othala}"
if [ -z "${OTHALA_BIN:-}" ]; then
    # From cli/, not with --manifest-path: rustup picks the toolchain from
    # the working directory, and only there does it see rust-toolchain.toml.
    (cd "$OTHALA_ROOT/cli" && cargo build --quiet --locked)
fi
exec "$othala" theme check
