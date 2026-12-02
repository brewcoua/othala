"""Fast-forward the managed checkout."""

from pathlib import Path

from .context import Options
from .paths import PathError, Paths
from .selfupdate.updater import Updater
from .txn import engine as txn
from .txn.fs import show_path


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
