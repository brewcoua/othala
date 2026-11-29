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
| `othala/cli` (this one) | the binary, `install.sh`, [`docs/cli.md`](docs/cli.md) |
| [`othala/config`](https://gitlab.com/futharkd/othala/config) | modules (dotfiles, packages and emitters), presets, schemes, documentation (`OTHALA_ROOT`) |

[`docs/cli.md`](docs/cli.md) covers the checkout layout, `othala.toml` compatibility and state files.

## Development

```sh
cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test --locked
```

The tests run against the minimal data in `tests/fixtures/` (`config/`), not the real
repositories. `.ci/check.sh` runs the same checks through pre-commit.
