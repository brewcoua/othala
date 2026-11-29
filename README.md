# othala

ᛟ The `othala` binary: one Rust program that provisions an Arch + KDE Plasma machine, or the tools
of a Fedora one, from a data checkout, links its dotfiles, renders themes and keeps itself updated.

Install the latest release to `~/.local/bin/othala`:

```sh
curl --proto '=https' --tlsv1.2 -fsSL \
  https://gitlab.com/futharkd/othala/cli/-/raw/master/install.sh | sh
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
