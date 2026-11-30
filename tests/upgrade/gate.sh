#!/usr/bin/env bash
# The upgrade gate: for each distribution, a container with no network installs
# Rust othala 0.23.0 plus legacy clones, runs the new install.sh from a local
# seed of this repository (its committed HEAD), and checks the result with
# scenario.sh.
#
#   tests/upgrade/gate.sh [arch|fedora|all]
#   tests/upgrade/gate.sh --local     the scenarios in this very environment (CI
#                                     runs it in its Arch and Fedora jobs), in a
#                                     throwaway HOME; needs network for uv
#
# Needs podman or docker and the images from the Containerfiles here, built
# once with network (git and uv come from the distribution's own repositories);
# the -nouv images are the same without uv, for the uv bootstrap scenario:
#
#   for d in arch fedora; do
#     podman build --target gate -t othala-gate-$d      -f tests/upgrade/Containerfile.$d tests/upgrade
#     podman build --target nouv -t othala-gate-$d-nouv -f tests/upgrade/Containerfile.$d tests/upgrade
#   done
#
# The run itself uses --network=none. uv's cache and its managed Pythons come
# from the host (UV_CACHE_DIR / UV_PYTHON_INSTALL_DIR, default locations) and
# must already hold Python 3.13 and the locked wheels; the cache is mounted as a
# throwaway overlay. Nothing of the host's othala, ~/.local or ~/.config is
# mounted. RUST_BIN overrides the Rust build (cli/target/debug/othala by default).
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
local=0
[ "${1:-}" != --local ] || local=1
if [ "$local" = 0 ]; then
    engine=$(command -v podman || command -v docker) || {
        echo "gate: podman or docker is required" >&2
        exit 2
    }
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

if [ -n "$(git -C "$root" status --porcelain --untracked-files=no -- install.sh install-source.sh cli/othala tests/upgrade)" ]; then
    echo "gate: warning: uncommitted changes are not in the seed" >&2
fi
git clone -q --bare --no-local "$root" "$tmp/seed.git"
# A CI checkout is detached; the installer wants a branch to track.
git -C "$tmp/seed.git" update-ref refs/heads/master "$(git -C "$root" rev-parse HEAD)"
git -C "$tmp/seed.git" symbolic-ref HEAD refs/heads/master
strip -o "$tmp/rust-othala" "${RUST_BIN:-$root/cli/target/debug/othala}"
[ "$("$tmp/rust-othala" self version)" = 'othala 0.23.0' ] || {
    echo "gate: the Rust fixture is not othala 0.23.0" >&2
    exit 2
}

if [ "$local" = 0 ]; then
    uv_python=$(uv python dir)
    uv_cache=$(uv cache dir)
    volume=":O"
    [ "$(basename "$engine")" = podman ] || volume=":ro"
fi

run_local() { # run_local <name> <env...>: same scenario, no container
    echo "=== local: $1"
    shift
    env -i PATH="$PATH" HOME="$(mktemp -d)" USER=tester TERM=dumb UV_OFFLINE="${UV_OFFLINE:-0}" \
        ${UV_CACHE_DIR:+UV_CACHE_DIR="$UV_CACHE_DIR"} \
        ${UV_PYTHON_INSTALL_DIR:+UV_PYTHON_INSTALL_DIR="$UV_PYTHON_INSTALL_DIR"} \
        SEED="$tmp/seed.git" RUST_BIN="$tmp/rust-othala" "$@" bash "$root/tests/upgrade/scenario.sh"
}

run() { # run <distro> <name> <env...>
    local distro=$1 name=$2 image=$1
    shift 2
    case " $* " in *" UV_BOOTSTRAP=1 "*) image=$distro-nouv ;; esac
    if [ "$local" = 1 ]; then
        run_local "$name" "$@"
        return
    fi
    local env=()
    for pair in "$@"; do env+=(-e "$pair"); done
    echo "=== $distro: $name"
    "$engine" run --rm --network=none --userns=keep-id --user "$(id -u):$(id -g)" \
        --tmpfs /home/tester:rw,exec,mode=1777 \
        -v "$tmp/seed.git:/seed:ro" -v "$tmp/rust-othala:/rust-othala:ro" \
        -v "$root/tests/upgrade/scenario.sh:/scenario.sh:ro" \
        -v "$root/tests/upgrade/uv-bootstrap:/gate-shim:ro" \
        -v "$uv_python:/uv/python:ro" -v "$uv_cache:/uv/cache$volume" \
        -e HOME=/home/tester -e USER=tester -e SEED=/seed -e RUST_BIN=/rust-othala \
        -e UV_PYTHON_INSTALL_DIR=/uv/python -e UV_CACHE_DIR=/uv/cache \
        -e TERM=dumb "${env[@]}" \
        "localhost/othala-gate-$image" bash /scenario.sh
}

failed=0
distros=${1:-all}
[ "$distros" != all ] || distros="arch fedora"
[ "$local" = 0 ] || distros=local
for distro in $distros; do
    run "$distro" "clean config and agents, piped like curl | sh" CONFIG=clean AGENTS=clean PIPE=1 || failed=1
    run "$distro" "agents with the Paseo bridge, config clean" CONFIG=clean AGENTS=bridge PIPE=0 || failed=1
    run "$distro" "customized config, clean agents with the bridge" CONFIG=custom AGENTS=bridge PIPE=0 || failed=1
    run "$distro" "clean config, customized agents" CONFIG=clean AGENTS=custom PIPE=0 || failed=1
    run "$distro" "fresh install, no prior othala" RUST=0 CONFIG=none AGENTS=none PIPE=1 || failed=1
    # The local mode cannot take uv away from the job's own image.
    [ "$local" = 1 ] || run "$distro" "no uv: the installer fetches it (local installer file)" UV_BOOTSTRAP=1 CONFIG=clean AGENTS=bridge PIPE=1 || failed=1
done
exit "$failed"
