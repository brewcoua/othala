#!/usr/bin/env bash
#
# Every module has a README.md whose first paragraph after the heading is the
# description in its module.json, word for word. The README repeats it for
# someone browsing modules/; this keeps the copy from drifting.
set -eu

# shellcheck source-path=SCRIPTDIR/..
OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT
# shellcheck source=.ci/lib.sh
. "$OTHALA_ROOT/.ci/lib.sh"
require_cmd jq

failures=0
for manifest in "$OTHALA_MODULES_DIR"/*/*/module.json; do
    dir="$(dirname "$manifest")"
    readme="$dir/README.md"
    if [ ! -f "$readme" ]; then
        log_error "${dir#"$OTHALA_ROOT"/} has no README.md"
        failures=$((failures + 1))
        continue
    fi
    want="$(jq -r .description "$manifest")"
    # Line 1 is the heading and line 2 is blank; the paragraph runs to the next blank line.
    have="$(awk 'NR > 2 && /^$/ { exit } NR > 2 { printf "%s%s", (NR > 3 ? " " : ""), $0 }' "$readme")"
    if [ "$have" != "$want" ]; then
        log_error "${readme#"$OTHALA_ROOT"/} does not open with the description in module.json"
        failures=$((failures + 1))
    fi
done

[ "$failures" -eq 0 ] || exit 1
log_info "every module has a README that matches its module.json"
