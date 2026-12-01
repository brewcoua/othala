# othala

ᛟ The `othala` binary: one Python program that provisions an Arch + KDE Plasma machine, or the tools
of a Fedora one, from a data checkout, links its dotfiles, installs its Plasma Global Themes and keeps itself updated.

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
| `othala/cli` (this one) | the Python package in [`cli/`](cli/), [`install.sh`](install.sh), [`docs/cli.md`](docs/cli.md) |
| [`othala/config`](https://gitlab.com/futharkd/othala/config) | modules (dotfiles, packages and Global Themes), assets, documentation (`OTHALA_ROOT`) |

[`docs/cli.md`](docs/cli.md) covers the checkout layout, `othala.toml` compatibility and state files.

## Development

The tests use the minimal config in `cli/tests/fixtures/`. From the repository root,
run `.ci/check.sh` for the pre-commit checks or `config/.ci/check.sh` for config alone.

### CLI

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
uv run --locked python tests/run.py
```

`tests/run.py` runs the suite in parallel, one test module per process: a few seconds
on a multi-core machine. `-j N` sets the workers, `-v` times each module, and module
names select some (`tests/run.py test_merge`). `python -m unittest discover -s tests`
runs the same tests serially and is what CI uses.

GitHub Actions (`.github/workflows/ci.yml`) runs ruff check and format, ty, the unittest
suite, then `.ci/check.sh`.
