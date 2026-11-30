#!/usr/bin/env bash
# One upgrade scenario, run by gate.sh inside a container (or by hand with a
# throwaway HOME): lay out a Rust 0.23.0 machine, run the new install.sh from
# a local seed, and check the result, a rerun and a rollback.
#
#   SEED       absolute path of a bare repository of the monorepo
#   RUST_BIN   the Rust othala 0.23.0 to install as the old launcher
#   CONFIG     clean | custom | none     the legacy config clone
#   AGENTS     clean | custom | bridge | none     the legacy agents clone
#   PIPE       1 runs install.sh as `cat install.sh | sh`, as curl | sh does
#   RUST       0 starts from nothing instead of Rust 0.23.0
#   UV_BOOTSTRAP  1 expects no uv on PATH: the installer must fetch it, with the
#                 curl in /gate-shim serving a local file for Astral's URL
#
# Refuses to run unless HOME is empty, so it cannot touch a real machine.
set -euo pipefail

: "${SEED:?}" "${RUST_BIN:?}"
CONFIG=${CONFIG:-clean} AGENTS=${AGENTS:-clean} PIPE=${PIPE:-0} RUST=${RUST:-1} UV_BOOTSTRAP=${UV_BOOTSTRAP:-0}

[ -z "$(ls -A "$HOME" 2>/dev/null)" ] || {
    echo "refusing: HOME=$HOME is not empty" >&2
    exit 2
}
case "$HOME" in /home/brewen | /root) exit 2 ;; esac
unset XDG_DATA_HOME XDG_STATE_HOME XDG_CONFIG_HOME XDG_CACHE_HOME OTHALA_ROOT

export GIT_ALLOW_PROTOCOL=file GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=Fixture GIT_AUTHOR_EMAIL=fixture@example.test
export GIT_COMMITTER_NAME=Fixture GIT_COMMITTER_EMAIL=fixture@example.test
export PATH="$HOME/.local/bin:$PATH" USER="${USER:-tester}" UV_OFFLINE="${UV_OFFLINE:-1}" UV_LINK_MODE=copy

if [ "$UV_BOOTSTRAP" = 1 ]; then
    PATH="/gate-shim:$PATH"
    ! command -v uv >/dev/null || fail "uv is on PATH; the bootstrap scenario needs an image without it"
fi

# The import commit the migration is pinned to; its config and agents trees are the legacy clones.
ANCHOR=40476ac005feece9b81fb3f72c627a8d756eec9b
data=$HOME/.local/share/othala
bin=$HOME/.local/bin
checkout=$data/checkout
passed=0

ok() {
    passed=$((passed + 1))
    printf 'PASS %s\n' "$*"
}
fail() {
    printf 'FAIL %s\n' "$*" >&2
    exit 1
}
check() { # check <description> <command...>
    local what=$1
    shift
    if "$@"; then ok "$what"; else fail "$what"; fi
}

is_elf() { [ "$(head -c 4 "$1" | od -An -c | tr -d ' ')" = '177ELF' ]; }
not_elf() { ! is_elf "$1"; }
is_dir() { [ -d "$1" ] && [ ! -L "$1" ]; }
links_to() { [ -L "$1" ] && [ "$(readlink -f "$1")" = "$(readlink -f "$2")" ]; }

# --- the Rust machine --------------------------------------------------------

mkdir -p "$data" "$bin"
if [ "$RUST" = 1 ]; then
    install -m 0755 "$RUST_BIN" "$bin/othala"
    ln -s othala "$bin/oth"
    rust_sum=$(sha256sum "$bin/othala" | cut -d' ' -f1)

    if [ "$CONFIG" != none ]; then
        config=$data/config
        git init -q --object-format=sha256 -b master "$config"
        # SHA-256 like the installed clone; the SHA-1 seed cannot be fetched into it.
        git -C "$SEED" archive "$ANCHOR:config" | tar -x -C "$config"
        git -C "$config" add -A
        git -C "$config" commit -q -m import
        git -C "$config" remote add origin https://gitlab.com/futharkd/othala/config.git
        git -C "$config" update-ref refs/remotes/origin/master HEAD
        git -C "$config" symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/master
        git -C "$config" config branch.master.remote origin
        git -C "$config" config branch.master.merge refs/heads/master
        [ "$CONFIG" != custom ] || echo '# local change' >>"$config/othala.toml"
    fi
    if [ "$AGENTS" != none ]; then
        agents=$data/agents
        git init -q --object-format=sha1 -b master "$agents"
        git -C "$SEED" archive "$ANCHOR:agents" | tar -x -C "$agents"
        git -C "$agents" add -A
        git -C "$agents" commit -q -m import
        git -C "$agents" remote add origin https://github.com/brewcoua/agents.git
        git -C "$agents" update-ref refs/remotes/origin/master HEAD
        git -C "$agents" symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/master
        git -C "$agents" config branch.master.remote origin
        git -C "$agents" config branch.master.merge refs/heads/master
        case "$AGENTS" in
        bridge)
            mkdir -p "$agents/plugins/paseo-managed-bridge"
            echo '{"paired":true}' >"$agents/plugins/paseo-managed-bridge/state.json"
            ;;
        custom) echo '# local change' >>"$agents/AGENTS.md" ;;
        esac
        # What Rust's agents module links, through the legacy path.
        mkdir -p "$HOME/.agents/skills"
        ln -s "$agents/skills/grill" "$HOME/.agents/skills/grill"
    fi
    "$bin/othala" self version | grep -Fx 'othala 0.23.0' >/dev/null
    ok "Rust othala 0.23.0 installed with its legacy clones (config=$CONFIG agents=$AGENTS)"
fi
# Path, type, link target (and file size) of everything outside the checkout, the
# transaction state and caches.
snapshot() {
    find "$HOME" \( -path "$checkout" -o -path "$HOME/.local/state" -o -path "$HOME/.cache" \) -prune -o \
        -path "$bin/uv" -prune -o \( -type f -printf '%p f %s\n' -o -printf '%p %y %l\n' \) | sort
}
before=$(snapshot)

# --- the install -------------------------------------------------------------

# A copy the checkout can fetch from after this script adds a release to it.
seed=$(mktemp -d)/seed.git
git clone -q --bare --no-local "$SEED" "$seed"
installer=$(mktemp -d)/install.sh
git -C "$SEED" show master:install.sh >"$installer"
export OTHALA_SOURCE=$seed OTHALA_REF=master
install_log=$(mktemp)
run_install() {
    if [ "$PIPE" = 1 ]; then sh <"$installer" >"$1" 2>&1; else sh "$installer" >"$1" 2>&1; fi
}
run_install "$install_log" || {
    cat "$install_log" >&2
    fail "install.sh exited non-zero"
}
cat "$install_log"
ok "install.sh finished ($([ "$PIPE" = 1 ] && echo piped || echo from a file))"

python=$checkout/cli/.venv/bin/python
if [ "$UV_BOOTSTRAP" = 1 ]; then
    check "the installer fetched uv" grep -Fq 'installing uv' "$install_log"
    check "uv is installed in ~/.local/bin" test -x "$bin/uv"
    check "the fetched uv runs" "$bin/uv" --version
fi
check "the checkout is staged with its venv" test -x "$python"
check "the launcher is a script, not the Rust binary" not_elf "$bin/othala"
check "the launcher execs the checkout's Python" grep -Fq "exec $python -s -B -m othala" "$bin/othala"
check "oth still points at othala" test "$(readlink "$bin/oth")" = othala
check "othala self version says 0.23.0" test "$(othala self version)" = 'othala 0.23.0'
check "the launcher runs the checkout's Python code" bash -c \
    "PYTHONVERBOSE=1 othala self version 2>&1 | grep -q 'code object from $checkout/cli/othala/__init__.py'"

if [ "$RUST" = 1 ] && { [ "$CONFIG" = custom ] || [ "$AGENTS" = custom ]; }; then
    # One customized clone keeps both where they are: the pair moves together.
    for pair in "config:$CONFIG" "agents:$AGENTS"; do
        name=${pair%%:*}
        [ "${pair#*:}" != none ] || continue
        check "$name stays a real clone" is_dir "$data/$name/.git"
        check "$name was not archived" test ! -e "$data/$name.pre-monorepo"
    done
    if [ "$CONFIG" = custom ]; then
        check "the customized config edit survives" grep -Fq '# local change' "$data/config/othala.toml"
        check "the kept config is reported" grep -Fq "kept $data/config" "$install_log"
    fi
    if [ "$AGENTS" = custom ]; then
        check "the customized agents edit survives" grep -Fq '# local change' "$data/agents/AGENTS.md"
        check "the kept agents is reported" grep -Fq "kept $data/agents" "$install_log"
    fi
    if [ "$AGENTS" = bridge ]; then
        check "the Paseo bridge stays in the kept clone" test -e "$data/agents/plugins/paseo-managed-bridge/state.json"
    fi
elif [ "$RUST" = 1 ]; then
    if [ "$CONFIG" != none ]; then
        check "config is linked to the checkout" links_to "$data/config" "$checkout/config"
        check "config was archived with its clone" is_dir "$data/config.pre-monorepo/.git"
    fi
    if [ "$AGENTS" != none ]; then
        check "agents is linked to the checkout" links_to "$data/agents" "$checkout/agents"
        check "agents was archived with its clone" is_dir "$data/agents.pre-monorepo/.git"
        check "the home link through the legacy path still resolves" test -d "$HOME/.agents/skills/grill"
    fi
    if [ "$AGENTS" = bridge ]; then
        check "the Paseo bridge was carried into the checkout" \
            test "$(cat "$checkout/agents/plugins/paseo-managed-bridge/state.json")" = '{"paired":true}'
        check "the archive no longer holds the bridge" \
            test ! -e "$data/agents.pre-monorepo/plugins/paseo-managed-bridge"
    fi
fi

# Clean: it succeeds, reports no problem, and the repo section (the checkout and
# the CLI's own compatibility) has no warning at all. The one exception is a kept
# clone: the install is then not managed, and doctor says so by warning that the
# CLI runs from the checkout and not from ~/.local/bin.
doctor=$(mktemp)
othala doctor >"$doctor" 2>&1 || {
    cat "$doctor" >&2
    fail "othala doctor failed"
}
! grep -q '^  problem' "$doctor" || {
    cat "$doctor" >&2
    fail "othala doctor reported a problem"
}
repo_issues=$(awk '/^[a-z]/ { section = $1 } section == "repo" && /^  warn/' "$doctor")
if [ "$RUST" = 1 ] && { [ "$CONFIG" = custom ] || [ "$AGENTS" = custom ]; }; then
    repo_issues=$(printf '%s\n' "$repo_issues" | grep -v 'othala runs from' || true)
fi
[ -z "$repo_issues" ] || {
    printf '%s\n' "$repo_issues" >&2
    fail "othala doctor warned about the checkout"
}
ok "othala doctor is clean ($(grep -c '^  warn' "$doctor") warnings about links and settings, as before setup)"

# `sync pkg --dry-run` with the agents module enabled: its git recipe's dest is
# the legacy agents path, now a link into the checkout, and must read as
# already cloned. Release recipes download, so a stub on PYTHONPATH makes them
# plan nothing, and a pnpm stub lets the npm recipe plan. The git recipe applies
# on Arch only.
if [ "$RUST" = 1 ] && [ "$AGENTS" != none ] && grep -q '^ID=arch' /etc/os-release 2>/dev/null &&
    [ -L "$data/agents" ]; then
    stub=$(mktemp -d)
    printf 'import othala.recipe as r\nr.release_ops = lambda *a, **k: []\n' >"$stub/sitecustomize.py"
    # Nor can a dry run plan npm installs without pnpm; the module needs it.
    mkdir -p "$stub/bin"
    printf '#!/bin/sh\nexit 0\n' >"$stub/bin/pnpm"
    chmod +x "$stub/bin/pnpm"
    mkdir -p "$HOME/.config/othala"
    printf '[modules]\nenabled = ["agents"]\n' >"$HOME/.config/othala/local.toml"
    sync_log=$(mktemp)
    PATH="$stub/bin:$PATH" PYTHONPATH=$stub othala sync pkg agents --dry-run >"$sync_log" 2>&1 || {
        cat "$sync_log" >&2
        fail "othala sync pkg --dry-run failed after the cutover"
    }
    ! grep -q 'is not a directory' "$sync_log" || fail "sync pkg still refuses the linked agents clone"
    rm -rf "$HOME/.config"
    ok "othala sync pkg --dry-run accepts the linked agents clone (release recipes stubbed)"
fi

txn_id=$(othala txn list --json | "$python" -c 'import json,sys; print(next((t["id"] for t in json.load(sys.stdin) if t["command"] == "othala cutover"), ""))')
if [ "$RUST" = 1 ] || [ -n "$txn_id" ]; then
    check "a committed cutover journal exists" test -n "$txn_id"
    othala txn show "$txn_id" | head -3
fi

# --- a rerun changes nothing ---------------------------------------------------

after=$(snapshot)
run_install "$install_log.2" || {
    cat "$install_log.2" >&2
    fail "the rerun exited non-zero"
}
check "the rerun reused the checkout" grep -Fq 'using the checkout' "$install_log.2"
check "the rerun changed nothing on disk" test "$(snapshot)" = "$after"
check "the rerun wrote no second journal" \
    test "$(othala txn list --json | "$python" -c 'import json,sys; print(sum(t["command"] == "othala cutover" for t in json.load(sys.stdin)))')" = "$([ -n "$txn_id" ] && echo 1 || echo 0)"

# --- rollback ------------------------------------------------------------------

[ -n "$txn_id" ] || {
    printf '%s checks passed\n' "$passed"
    exit 0
}
othala txn rollback "$txn_id" --yes
if [ "$RUST" = 1 ]; then
    check "the Rust launcher is the same bytes again" test "$(sha256sum "$bin/othala" | cut -d' ' -f1)" = "$rust_sum"
    check "the restored launcher is Rust" is_elf "$bin/othala"
    check "the Rust launcher runs" test "$("$bin/othala" self version)" = 'othala 0.23.0'
    check "the Rust binary reads the cutover journal" bash -c "'$bin/othala' txn list | grep -q '$txn_id'"
    check "the layout is the Rust layout again" test "$(snapshot)" = "$before"
else
    check "rollback removed the launcher" test ! -e "$bin/othala"
fi

run_install "$install_log.3" || {
    cat "$install_log.3" >&2
    fail "installing again after the rollback failed"
}
check "installing again after the rollback works" test "$(othala self version)" = 'othala 0.23.0'

# --- a kept clone, once dealt with, lets the installer finish ---------------------

if [ "$RUST" = 1 ] && { [ "$CONFIG" = custom ] || [ "$AGENTS" = custom ]; }; then
    check "self update refuses while a clone is kept" bash -c "! othala self update >/dev/null 2>&1"
    [ "$CONFIG" != custom ] || git -C "$data/config" checkout -q -- .
    [ "$AGENTS" != custom ] || git -C "$data/agents" checkout -q -- .
    run_install "$install_log.4" || {
        cat "$install_log.4" >&2
        fail "installing again after the customization was undone failed"
    }
    [ "$CONFIG" = none ] || check "config is linked once it is clean" links_to "$data/config" "$checkout/config"
    [ "$AGENTS" = none ] || check "agents is linked once it is clean" links_to "$data/agents" "$checkout/agents"
    if [ "$AGENTS" = bridge ]; then
        check "the bridge came along" test -e "$checkout/agents/plugins/paseo-managed-bridge/state.json"
    fi
fi

# --- self update moves the app, the payload and the venv together ---------------

work=$(mktemp -d)/work
git clone -q "$seed" "$work"
sed -i 's/^version = "0.23.0"/version = "0.23.1"/' "$work/cli/pyproject.toml"
sed -i '/^name = "othala"$/{n;s/version = "0.23.0"/version = "0.23.1"/}' "$work/cli/uv.lock"
sed -i 's/^__version__ = "0.23.0"/__version__ = "0.23.1"/' "$work/cli/othala/__init__.py"
git -C "$work" commit -q -am "release 0.23.1"
git -C "$work" push -q origin master
othala self update
check "self update moved the checkout to the release" \
    test "$(git -C "$checkout" rev-parse HEAD)" = "$(git -C "$work" rev-parse HEAD)"
check "the launcher runs the new version" test "$(othala self version)" = 'othala 0.23.1'
check "the venv was swapped in whole" bash -c "test -x '$python' && test ! -e '$checkout/cli/.venv.new' && test ! -e '$checkout/cli/.venv.old'"
check "the swapped venv still imports the locked runtime" "$python" -I -B -c 'import jinja2, tomlkit, numpy, PIL'
check "the second self update has nothing to do" bash -c "othala self update 2>&1 | grep -q 'up to date'"
printf '%s checks passed\n' "$passed"
