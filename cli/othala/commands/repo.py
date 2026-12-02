"""Inspect the config checkout or fast-forward the managed checkout."""

from pathlib import Path

from .. import __version__, compat
from ..paths import PathError, Paths
from ..selfupdate.updater import Updater
from ..txn import engine as txn
from ..txn.fs import show_path
from ..txn.ops.checkout import git, head
from ..txn.ops.pkg import _check, _run
from .txn import Options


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


def status(paths: Paths) -> int:
    directory = Path(paths.managed_checkout or paths.root)
    label = "managed" if paths.managed_checkout else "config"
    print(f"{label:<9} {show_path(directory, paths.home)}")
    if not (directory / ".git").exists():
        print("          not a git checkout; run othala bootstrap")
        return 1

    current = head(directory)
    branch = _run(git(directory, "symbolic-ref", "--quiet", "--short", "HEAD"))
    name = branch.stdout.decode(errors="replace").strip() or "detached"
    print(f"head      {current[:12]} ({name})")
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
        print(
            f"upstream  {target[:12]}: {behind} behind, {ahead} ahead (as of the last fetch)"
        )
    else:
        print("upstream  none")
    dirty = [
        line
        for line in _check(
            git(directory, "status", "--porcelain", "--untracked-files=no")
        ).lines()
        if line.strip()
    ]
    if dirty:
        print(f"changes   {len(dirty)} uncommitted")
        for line in dirty:
            print(f"          {line}")
    else:
        print("changes   none")
    try:
        manifest = compat.read(paths)
    except compat.CompatError as error:
        print(f"compat    {error}")
    else:
        if manifest is None:
            print("compat    no othala.toml")
        elif (error := compat.check_manifest(manifest)) is not None:
            print(f"compat    {error}; {error.hint}")
        else:
            print(
                f"compat    othala {__version__} fits (needs {manifest.cli}, schema {manifest.schema})"
            )
    return 0
