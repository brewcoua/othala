# othala

ᛟ The `othala` binary: one Rust program that provisions an Arch + KDE Plasma machine, or the tools
of a Fedora one, from a data checkout, links its dotfiles, renders themes and keeps itself updated.

Install the latest release to `~/.local/bin/othala`:

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://raw.githubusercontent.com/brewcoua/othala/master/install.sh | sh
```

Then `othala bootstrap` on Arch, which prepares the system layer, and `othala setup`, which clones the
data repository, asks which modules to use and applies them. Other distributions (Fedora) go
straight to `othala setup`. See [`docs/cli.md`](docs/cli.md).

| Repository | Holds |
|---|---|
| `othala/cli` (this one) | the Rust crate in [`cli/`](cli/), [`install.sh`](install.sh), [`docs/cli.md`](docs/cli.md) |
| [`othala/config`](https://gitlab.com/futharkd/othala/config) | modules (dotfiles, packages and emitters), presets, schemes, documentation (`OTHALA_ROOT`) |

[`docs/cli.md`](docs/cli.md) covers the checkout layout, `othala.toml` compatibility and state files.

## Development

```sh
(cd cli && cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked)
```

The tests use the minimal config in `cli/tests/fixtures/`. From the repository root,
run `.ci/check.sh` for the pre-commit checks or `config/.ci/check.sh` for config alone.

### Python CLI

Use uv from `cli/` as a non-root user. The project requires Python 3.13 or newer;
use 3.13 to match CI. The tests need Git and `ssh-keygen`. Install GNU Stow to
enable the optional Stow comparisons.

```sh
cd cli
uv sync --locked --python 3.13
uv run --locked python -m othala --version
uv run --locked ruff check othala tests
uv run --locked ruff format --check othala tests
uv run --locked ty check othala tests
uv run --locked python -m unittest discover -s tests
```

To include Rust interop tests and check the Rust CLI contracts, use a local
`target/debug/othala` or build it once:

```sh
cargo build --locked --bin othala
OTHALA_RUST_BIN="$PWD/target/debug/othala" uv run --locked python -m unittest discover -s tests
uv run --locked python tests/cli_parity.py target/debug/othala
```

GitHub Actions (`.github/workflows/ci.yml`) runs one job: ruff check and format, ty, the
unittest suite without `OTHALA_RUST_BIN` (so the Rust-twin tests skip), then `.ci/check.sh`
with the cargo hooks skipped (`SKIP=cargo-fmt,cargo-clippy,cargo-test`), the Python CLI
standing in as the `othala` binary. `.gitlab-ci.yml` still builds Rust and runs the upgrade
gate until Rust leaves the tree. To measure the Python CLI
against the same contract suite, run it locally. That run covers selected
commands and is not a Python CI gate during the transition.

```sh
PYTHONPATH=. uv run --locked python tests/cli_parity.py python -m othala
```
