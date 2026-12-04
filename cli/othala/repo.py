"""The managed checkout: its state, and fast-forwarding it."""

from collections.abc import Iterator
from pathlib import Path

from . import __version__, compat
from .context import Options
from .paths import PathError, Paths
from .selfupdate.updater import Updater
from .txn import engine as txn
from .txn.fs import show_path
from .txn.ops.checkout import git, head
from .txn.ops.pkg import _check, _run

Row = tuple[str, str, str]
"""(label, text, tone): an empty label continues the row above; tone is "", "good", "warn" or "bad"."""


def status(paths: Paths) -> Iterator[Row]:
    """The checkout's head, upstream, uncommitted changes and compatibility."""
    directory = Path(paths.managed_checkout or paths.root)
    label = "managed" if paths.managed_checkout else "config"
    yield label, show_path(directory, paths.home), ""
    if not (directory / ".git").exists():
        yield "", "not a git checkout; run othala bootstrap", "bad"
        return

    current = head(directory)
    branch = _run(git(directory, "symbolic-ref", "--quiet", "--short", "HEAD"))
    name = branch.stdout.decode(errors="replace").strip() or "detached"
    yield "head", f"{current[:12]} ({name})", ""
    upstream = _run(
        git(directory, "rev-parse", "--verify", "--quiet", "@{upstream}^{commit}")
    )
    if upstream.code == 0:
        target = upstream.stdout.decode(errors="replace").strip()
        count = (
            _check(
                git(
                    directory,
                    "rev-list",
                    "--left-right",
                    "--count",
                    "@{upstream}...HEAD",
                )
            )
            .stdout.decode(errors="replace")
            .split()
        )
        if len(count) != 2 or not all(n.isdecimal() for n in count):
            raise PathError(f"unexpected git rev-list output: {' '.join(count)}")
        behind, ahead = count
        yield (
            "upstream",
            f"{target[:12]}: {behind} behind, {ahead} ahead (as of the last fetch)",
            "warn" if behind != "0" else "",
        )
    else:
        yield "upstream", "none", ""
    dirty = [
        line
        for line in _check(
            git(directory, "status", "--porcelain", "--untracked-files=no")
        ).lines()
        if line.strip()
    ]
    if dirty:
        yield "changes", f"{len(dirty)} uncommitted", "warn"
        for line in dirty:
            yield "", line, ""
    else:
        yield "changes", "none", ""
    try:
        manifest = compat.read(paths)
    except compat.CompatError as error:
        yield "compat", str(error), "warn"
    else:
        if manifest is None:
            yield "compat", "no othala.toml", ""
        elif (error := compat.check_manifest(manifest)) is not None:
            yield "compat", f"{error}; {error.hint}", "warn"
        else:
            yield (
                "compat",
                f"othala {__version__} fits (needs {manifest.cli}, schema {manifest.schema})",
                "good",
            )


def pull(paths: Paths, command: str, options: Options) -> bool:
    """Pull and prune deleted module links together, with the mutation lock held."""
    directory = paths.managed_checkout
    if directory is None:
        raise PathError(
            "repo pull only updates the managed checkout, and this install is not one",
            "update this checkout with git, or install the managed checkout",
        )
    updater = Updater(paths)
    options.log(
        "info", f"fetching {show_path(Path(directory), paths.home)}", scope="repo"
    )
    planned = updater.plan(fetch=not options.dry_run)
    if planned == "up-to-date":
        options.log("info", "the managed checkout is up to date", scope="repo")
        return False
    if planned == "ahead":
        options.log(
            "info",
            "the managed checkout has commits its upstream does not; nothing to pull",
            scope="repo",
        )
        return False
    assert not isinstance(planned, str)
    source, target = planned
    if updater.require_signed():
        updater.verify_signature(target)
        options.log("info", f"{target[:12]} has a good signature", scope="repo")
    updater.check_compat(target)
    if updater.venv_changes(source, target):
        raise PathError(
            "this pull changes the CLI's locked environment, which repo pull does not rebuild",
            "run othala self update, which rebuilds it",
        )
    txn.run(
        paths,
        "repo",
        command,
        [
            {"op": "fast_forward", "checkout": "config", "from": source, "to": target},
            *updater.deleted_links(source, target),
        ],
        dry_run=options.dry_run,
        locked=not options.dry_run,
        report=True,
    )
    return not options.dry_run
