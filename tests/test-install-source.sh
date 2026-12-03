#!/bin/sh
# Run with an absolute local seed path (a bare repository whose HEAD is the
# candidate) and a uv cache primed for Python 3.13 and the locked wheels.
set -eu

[ "$#" -eq 1 ] || {
    printf 'usage: sh %s /absolute/path/to/othala.git\n' "$0" >&2
    exit 1
}
seed=$1
case "$seed" in
/*) ;;
*)
    printf 'expected an absolute local seed path\n' >&2
    exit 1
    ;;
esac
pin=$(git -C "$seed" rev-parse HEAD)
version=$(git -C "$seed" show "$pin:cli/othala/__init__.py" | sed -n 's/^__version__ = "\(.*\)"$/\1/p')
installer="$(CDPATH='' cd "$(dirname "$0")/.." && pwd)/install-source.sh"

UV_CACHE_DIR="$(uv cache dir)"
UV_PYTHON_INSTALL_DIR="$(uv python dir)"
export UV_CACHE_DIR UV_PYTHON_INSTALL_DIR

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' INT TERM
export HOME="$tmp/home"
export XDG_DATA_HOME="$tmp/xdg data"
export GIT_ALLOW_PROTOCOL=file UV_OFFLINE=1 UV_LINK_MODE=copy
unset OTHALA_ROOT
cd "$tmp"

data="$XDG_DATA_HOME/othala"
checkout="$data/checkout"
config="$data/config"
agents="$HOME/.local/share/othala/agents"
bin="$HOME/.local/bin"
mkdir -p "$bin" "$config" "$agents"
git init --quiet --template= "$config"
git init --quiet --template= "$agents"
printf 'custom config\n' >"$config/othala.toml"
printf 'custom agents\n' >"$agents/local.md"
printf '#!/bin/sh\nprintf "legacy\\n"\n' >"$bin/othala"
chmod +x "$bin/othala"
ln -s othala "$bin/oth"
cp -RP "$config" "$agents" "$bin" "$tmp"

sh "$installer" "$seed" "$pin"
[ "$(git -C "$checkout" rev-parse HEAD)" = "$pin" ]
[ "$(git -C "$checkout" remote get-url origin)" = "$seed" ]
[ -z "$(git -C "$checkout" status --porcelain)" ]

project="$checkout/cli"
python="$project/.venv/bin/python"
PYTHONPATH="$project" "$python" -B -m othala self version >"$tmp/version"
grep -Fx "othala $version" "$tmp/version"
[ "$(PYTHONPATH="$project" "$python" -B -m othala root)" = "$config" ]
"$python" -I -B -c '
from importlib.metadata import distributions
import sys
import click, jinja2, numpy, PIL, tomlkit

assert sys.version_info[:2] == (3, 13)
assert sys.prefix == sys.argv[1]
assert {dist.metadata["Name"].lower() for dist in distributions()} == {
    "click", "jinja2", "markupsafe", "numpy", "pillow", "tomlkit"
}
print(f"Python {sys.version.split()[0]}: the locked runtime, no dev dependencies")
' "$project/.venv"

# The .pth the stager writes puts the CLI on sys.path without PYTHONPATH.
(cd / && "$python" -E -s -B -m othala self version) | grep -Fx "othala $version"

if sh "$installer" "$seed" "$pin" >"$tmp/repeat.log" 2>&1; then
    printf 'staging accepted an occupied checkout\n' >&2
    exit 1
fi
grep -F "cannot reserve $checkout" "$tmp/repeat.log"
[ "$(git -C "$checkout" rev-parse HEAD)" = "$pin" ]
PYTHONPATH="$project" "$python" -B -m othala self version | grep -Fx "othala $version"

diff -r "$tmp/config" "$config"
diff -r "$tmp/agents" "$agents"
diff -r "$tmp/bin" "$bin"
[ "$(readlink "$bin/oth")" = othala ]
[ "$("$bin/oth")" = legacy ]

# With an empty cache, the locked runtime dependencies cannot be installed offline.
export HOME="$tmp/recovery-home" XDG_DATA_HOME=relative
checkout="$HOME/.local/share/othala/checkout"
if UV_CACHE_DIR="$tmp/empty-cache" sh "$installer" "$seed" "$pin" >"$tmp/fail.log" 2>&1; then
    printf 'staging reported success after sync failed\n' >&2
    exit 1
fi
grep -F 'could not sync the locked runtime environment' "$tmp/fail.log"
grep -F "staging did not finish; inspect $checkout" "$tmp/fail.log"
if sh "$installer" "$seed" "$pin" >"$tmp/refuse.log" 2>&1; then
    printf 'staging accepted an incomplete checkout\n' >&2
    exit 1
fi
grep -F "cannot reserve $checkout" "$tmp/refuse.log"
mv "$checkout" "$checkout.incomplete"
sh "$installer" "$seed" "$pin"
project="$checkout/cli"
python="$project/.venv/bin/python"
[ "$(PYTHONPATH="$project" "$python" -B -m othala root)" = "$checkout/config" ]
[ "$(git -C "$checkout.incomplete" rev-parse HEAD)" = "$pin" ]
