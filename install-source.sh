#!/bin/sh
#
# Stage and test a source candidate without installing a launcher or running setup.
# install.sh runs this, then the cutover. A `.pth` in the venv puts the checkout's
# CLI on sys.path, so the launcher needs no PYTHONPATH.
# Usage: sh install-source.sh <https Git URL or absolute local seed> <branch, tag or full commit ID>
# Requires git and uv on PATH. uv provisions Python 3.13 if it is missing.
set -eu

die() {
    printf 'error: %s\n' "$*" >&2
    exit 1
}

[ "$#" -eq 2 ] || die "usage: sh install-source.sh <Git URL or absolute local seed> <ref>"
source=$1
ref=$2
case "$source" in
https://*/* | /*) ;;
*) die "the source must be an https Git URL or an absolute local seed path" ;;
esac
case "$ref" in
'' | -*) die "expected a branch, tag or full commit ID" ;;
esac
case "${HOME:-}" in
/*) ;;
*) die "HOME must be an absolute path" ;;
esac
case "${XDG_DATA_HOME:-}" in
/*) data="$XDG_DATA_HOME/othala" ;;
*) data="$HOME/.local/share/othala" ;;
esac

for tool in git uv; do
    command -v "$tool" >/dev/null 2>&1 || die "$tool is required"
done

# Do not inherit an index, worktree or object directory from the caller's Git.
git_env="$(git rev-parse --local-env-vars)"
for name in $git_env; do
    unset "$name"
done

checkout="$data/checkout"
mkdir -p "$data"
# Reserve the final path without overwriting an existing directory or symlink.
# The venv is created here too, so absolute paths in it never need rewriting.
mkdir "$checkout" || die "cannot reserve $checkout; move any existing entry aside and retry"
trap 'if [ "$?" -ne 0 ]; then
    printf "error: staging did not finish; inspect %s and move it aside before retrying\n" "$checkout" >&2
fi' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

clone_source() {
    git -c core.hooksPath=/dev/null clone --no-local --template= "$@" -- "$source" "$checkout"
}

if printf '%s\n' "$ref" | grep -Eqx '[0-9a-fA-F]{40}|[0-9a-fA-F]{64}'; then
    clone_source --no-checkout || die "could not clone $source"
    git -C "$checkout" -c core.hooksPath=/dev/null switch --detach "$ref" ||
        die "could not select commit $ref"
else
    clone_source --branch="$ref" || die "could not clone ref $ref from $source"
fi

project="$checkout/cli"
venv="$project/.venv"
[ ! -L "$project" ] && [ -f "$project/pyproject.toml" ] && [ ! -L "$project/pyproject.toml" ] &&
    [ -f "$project/uv.lock" ] && [ ! -L "$project/uv.lock" ] &&
    [ -f "$project/othala/__main__.py" ] && [ ! -L "$checkout/config" ] &&
    [ -f "$checkout/config/othala.toml" ] && [ ! -L "$checkout/agents" ] &&
    [ -d "$checkout/agents" ] || die "$ref does not contain the CLI, Config and Agents payloads"
[ ! -e "$venv" ] && [ ! -L "$venv" ] || die "source already contains $venv"

cd "$project"
unset VIRTUAL_ENV
UV_PROJECT_ENVIRONMENT="$venv" uv sync --project "$project" --locked --no-dev --python 3.13 ||
    die "could not sync the locked runtime environment"

python="$venv/bin/python"
"$python" -I -B -c 'import sys, jinja2, tomlkit; sys.exit(not (
    sys.version_info >= (3, 13) and sys.prefix != sys.base_prefix
))' || die "the candidate Python environment failed its self-test"
purelib="$("$python" -I -B -c 'import sysconfig; print(sysconfig.get_path("purelib"))')" ||
    die "could not find the venv's site-packages"
printf '%s\n' "$project" >"$purelib/othala.pth"
version="$(cd / && "$python" -E -s -B -m othala self version)" ||
    die "the source candidate failed its self-test"
case "$version" in
'othala '[0-9]*) ;;
*) die "the source candidate returned an unexpected version: $version" ;;
esac
printf 'info: staged %s at %s\n' "$version" "$checkout" >&2
