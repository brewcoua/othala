#!/usr/bin/env bash
#
# foot: colours, font and padding. SPECS.md §3.5.
#
# Pulled in by the include= line in stow/foot/.config/foot/foot.ini. foot
# rereads its configuration on SIGUSR1, but only for new windows, so there is
# no reload hook worth firing: existing windows keep the colours they opened
# with.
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
    printf '%s' "$OTHALA_GENERATED_DIR/foot.ini"
}

emit_render() {
    emit_header '#'
    cat <<INI

[main]
font=$(emit_font mono):size=$(emit_font size)
pad=$(emit_shape gap)x$(emit_shape gap)

[colors]
alpha=$(emit_shape opacity)
cursor=$(emit_hex base) $(emit_hex primary)
background=$(emit_hex base)
foreground=$(emit_hex on_surface)
selection-background=$(emit_hex overlay)
selection-foreground=$(emit_hex on_surface)
urls=$(emit_hex primary)

regular0=$(emit_hex ansi0)
regular1=$(emit_hex ansi1)
regular2=$(emit_hex ansi2)
regular3=$(emit_hex ansi3)
regular4=$(emit_hex ansi4)
regular5=$(emit_hex ansi5)
regular6=$(emit_hex ansi6)
regular7=$(emit_hex ansi7)

bright0=$(emit_hex ansi8)
bright1=$(emit_hex ansi9)
bright2=$(emit_hex ansi10)
bright3=$(emit_hex ansi11)
bright4=$(emit_hex ansi12)
bright5=$(emit_hex ansi13)
bright6=$(emit_hex ansi14)
bright7=$(emit_hex ansi15)
INI
}

emit_reload() {
    :
}

emit_run "$@"
