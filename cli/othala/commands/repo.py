"""Print the state of the config checkout: head, upstream, local changes and compat."""

from pathlib import Path

from .. import __version__, compat
from ..paths import PathError, Paths
from ..txn.fs import show_path
from ..txn.ops.checkout import git, head
from ..txn.ops.pkg import _check, _run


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
