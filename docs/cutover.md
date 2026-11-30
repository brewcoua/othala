# Installing the managed checkout and cutting over from Rust

`install.sh` takes a machine from nothing, or from the Rust othala 0.23.0 with its separate config and agents clones, to the Python othala in the managed checkout `${XDG_DATA_HOME:-~/.local/share}/othala/checkout`.

```
OTHALA_SOURCE=<https Git URL | absolute local seed> OTHALA_REF=<branch | tag | commit> sh install.sh
```

The one-line install is `curl --proto '=https' --tlsv1.2 -fsSL https://raw.githubusercontent.com/brewcoua/othala/master/install.sh | sh`. Both variables default to `DEFAULT_SOURCE` (`https://github.com/brewcoua/othala.git`, HTTPS so a machine without GitHub SSH keys can install) and `DEFAULT_REF` (`master`) in the marked block at the top of the script, the one place that names the published location. When the installer is piped it fetches `install-source.sh` from `raw.githubusercontent.com/brewcoua/othala/<ref>/` for a GitHub source (GitLab's `/-/raw/<ref>/` form otherwise). A local seed is a Git repository on disk; it is what the upgrade gate uses.

## Steps

| Step | What | Undone by |
| --- | --- | --- |
| uv, Python | `uv` from pacman or dnf (else Astral's installer over https), then `uv python install 3.13` if no 3.13 is found | not undone |
| stage | [`install-source.sh`](../install-source.sh): clone, `uv sync --locked --no-dev` into `cli/.venv`, a `.pth` that puts `cli/` on `sys.path`, self-test. An existing working checkout is reused as it is | `rm -r` the checkout; nothing else changed |
| cutover | `python -m othala.cutover`, one transaction under the mutation lock | `othala txn rollback <id>` |

## The cutover transaction

`othala/cutover.py` plans again under the lock (`plan_migration`), refuses when any transaction is unfinished, checks that the staged config is readable by this CLI, then runs these ops in order:

1. per clean legacy clone: for the agents clone with Paseo's local state, a `move` of `plugins/paseo-managed-bridge` into `checkout/agents/plugins/`; then one `symlink` whose `backup` is `<clone>.pre-monorepo` (`.1`, `.2`, ... when taken). The op renames the clone to the archive, refusing an existing one, and links the old path to `checkout/config` or `checkout/agents`;
2. `write_file` of `~/.local/bin/othala`, mode 0755: `exec <checkout>/cli/.venv/bin/python -s -B -m othala "$@"`. The Rust binary is stashed in the journal (a link left by the bash era is `remove`d first, which is also reversible);
3. `symlink` `~/.local/bin/oth -> othala`.

The launcher is last. After the commit the new launcher must answer `self version` and `root`; if not, the transaction is rolled back before the installer reports anything, which restores the clones, the bridge and the Rust binary.

The journal is Rust format 1, made of ops the Rust binary also reverts, so either CLI can read and roll it back (only the Python CLI recreates a parent directory a move removed).

### A customized clone

A clone that is not provably the imported one (an edit, a local commit, another origin) stays where it is and is reported as `kept <path>: <reason>`. Because discovery uses the managed checkout only when both legacy paths are absent or linked, the other clone is kept too, nothing is archived, and only the launcher is swapped: the Python CLI reads the legacy clones as the Rust one did, and `self update` says the install is not managed. Deal with the kept clone, then run `install.sh` again.

### Rerun

A finished cutover changes nothing: the checkout is reused, every op is already done, and no journal is written.

## Self update

`othala self update` fast-forwards the checkout, so the app, the config and agents payloads move together. When `cli/uv.lock` or `cli/pyproject.toml` differs, the target's venv is built at `cli/.venv.new` with `uv sync --locked --no-dev`, started once to check it reports the target's version, and renamed over `cli/.venv` only after the link transaction. Any failure resets the checkout to the old commit and discards `.venv.new`. After the swap the command execs the new venv's `python -m othala self version`, so no more imports happen on the replaced packages. Without `uv` on `PATH` such an update is refused before it moves anything.

## Upgrade gate

[`tests/upgrade/gate.sh`](../tests/upgrade/gate.sh) runs [`scenario.sh`](../tests/upgrade/scenario.sh) in Arch and Fedora containers with `--network=none`, against a bare seed of the committed `HEAD`. Scenarios per distribution: clean clones piped as `curl | sh` does; clean config with the Paseo bridge; customized config; customized agents; and a machine with no othala. Each checks the launcher, `doctor`, the links and archives, the bridge, a rerun with an identical file listing, `txn rollback` back to the Rust layout (the Rust binary lists the journal), reinstalling, and a `self update` to a release that changes the lock.

The images come from `Containerfile.arch` and `Containerfile.fedora` (git and uv installed from the distribution once, with network). uv's cache and managed Pythons are the host's, the cache as a throwaway overlay. `gate.sh --local` runs the same scenarios in the current environment with a throwaway `HOME`; the `upgrade-gate` CI job uses it.
