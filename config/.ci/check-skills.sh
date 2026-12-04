#!/usr/bin/env bash
#
# A user-invoked skill says so to every harness. Claude Code, Pi, Vibe and
# Antigravity read `disable-model-invocation: true` in SKILL.md; Codex reads
# only agents/openai.yaml beside it. Each skill carries both or neither, so
# Codex cannot fire a skill the others keep out of the prompt.
set -eu

# shellcheck source-path=SCRIPTDIR/..
OTHALA_ROOT="$(dirname "$(dirname "$(readlink -f "$0")")")"
export OTHALA_ROOT
# shellcheck source=.ci/lib.sh
. "$OTHALA_ROOT/.ci/lib.sh"

skills="$(dirname "$OTHALA_ROOT")/agents/skills"
failures=0
for skill in "$skills"/*/SKILL.md; do
    dir="$(dirname "$skill")"
    name="${dir##*/}"
    frontmatter=no
    if awk '/^---$/ { n++; next } n == 1 && /^disable-model-invocation: true$/ { found = 1 } END { exit !found }' "$skill"; then
        frontmatter=yes
    fi
    sidecar=no
    if grep -qx '  allow_implicit_invocation: false' "$dir/agents/openai.yaml" 2>/dev/null; then
        sidecar=yes
    fi
    if [ "$frontmatter" = yes ] && [ "$sidecar" = no ]; then
        log_error "$name: disable-model-invocation is set, but agents/openai.yaml lacks allow_implicit_invocation: false"
        failures=$((failures + 1))
    elif [ "$frontmatter" = no ] && [ "$sidecar" = yes ]; then
        log_error "$name: agents/openai.yaml disables implicit invocation, but SKILL.md lacks disable-model-invocation: true"
        failures=$((failures + 1))
    fi
done

[ "$failures" -eq 0 ] || exit 1
log_info "every user-invoked skill is user-invoked in Codex too"
