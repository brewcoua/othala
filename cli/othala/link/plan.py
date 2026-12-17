"""The native linker: what `stow --no-folding` did, as a plan of changes.

A module's `home/` is a package that mirrors `$HOME`. Every file and symlink
in it gets a symlink at the same place under `$HOME`, and every directory a
real directory (no folding). Links are relative, computed as stow wrote them,
so a tree stow linked is already in the state this plans.

Stow's default ignore list applies and nothing else. A module's `git` recipes
add the files their `links` name, planned like a file of `home/`; the clone
then counts as a checkout, so such a link is ours. A `"~/dir/*": "sub/*"`
link stands for one link per child directory of `sub`, and a link it made
whose directory has left the clone goes.

This only plans. `Plan.ops()` returns the operation specs `txn.run` takes
(`symlink` and `remove`), so a command applies a plan with
`txn.run(paths, "link", command, plan.ops())`.
"""

import logging
import os
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any

from ..modules.catalog import Distro, Module, find
from ..paths import Paths
from ..sysio import fsread as _fsread
from ..sysio.fsread import show

_LOG = logging.getLogger(__name__)

Spec = dict[str, Any]
_VCS = frozenset(
    {
        "RCS",
        "CVS",
        ".cvsignore",
        ".svn",
        "_darcs",
        ".hg",
        ".git",
        ".gitignore",
        ".gitmodules",
    }
)


class LinkError(Exception):
    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


def _wire(root: str, rel: str) -> dict[str, str]:
    return {"root": root, "rel": rel}


def normalize(path: str) -> str:
    """`path` without `.` and with each `..` taking off the component before it, without asking the filesystem."""
    out: list[str] = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if out:
                out.pop()
            else:
                out.append("..")
        else:
            out.append(part)
    return ("/" if path.startswith("/") else "") + "/".join(out)


def _inside(path: str, prefix: str) -> bool:
    return PurePosixPath(path).is_relative_to(prefix)


def relative(start: str, to: str) -> str:
    """The shortest relative path from the directory `start` to `to`, both absolute and normalised."""
    f = PurePosixPath(start).parts
    t = PurePosixPath(to).parts
    common = 0
    for a, b in zip(f, t, strict=False):
        if a != b:
            break
        common += 1
    return "/".join([".."] * (len(f) - common) + list(t[common:]))


def stow_target(home: str, rel: str, source: str) -> str:
    """The link stow writes at `rel` under `home` for the file at `source`.

    Up to `home`, then down from `home` to `source`. Not the shortest path
    (`~/.local/bin/x` gets `../../.local/...`, not `../share/...`), but the one
    stow wrote, so its links are in place.
    """
    down = relative(home, source)
    return "/".join([".."] * rel.count("/") + ([down] if down else []))


def resolve(link: str, contents: str) -> str:
    """Where a link at `link` (absolute) with `contents` points, lexically."""
    return normalize(os.path.join(os.path.dirname(link), contents))


def ignored(rel: str) -> bool:
    """Whether stow's default ignore list covers `rel`, a path inside a package.

    An ignored directory hides everything under it.
    """
    top = rel.split("/")[0]
    if top.startswith(("README", "LICENSE")) or top == "COPYING":
        return True
    return any(
        seg in _VCS
        or (len(seg) > 2 and seg.endswith(",v"))
        or (len(seg) > 2 and seg.startswith(".#"))
        or (len(seg) > 1 and seg.endswith("~"))
        or (len(seg) > 1 and seg.startswith("#") and seg.endswith("#"))
        for seg in rel.split("/")
    )


def _parent(rel: str) -> str:
    return rel.rpartition("/")[0]


@dataclass(frozen=True)
class Tree:
    """What a package holds, relative to the package (and so to `$HOME`)."""

    files: tuple[str, ...] = ()
    # Directories, the package's top ("") included.
    dirs: tuple[str, ...] = ()


@dataclass(frozen=True)
class StowDir:
    """The packages of the modules to link: each one's `home/`, active overlays, and clones' `links`."""

    paths: Paths
    # Per package, its `home/`; only those that have one.
    homes: dict[str, str]
    # Per package, the `links` of its applying `git` recipes: a path under
    # `$HOME` and the file in the clone, absolute.
    cloned: dict[str, list[tuple[str, str]]]
    # The `dest` of each of those recipes, absolute.
    clones: list[str]
    # Per package, its glob links: the directory under `$HOME` and the clone
    # directory whose children it links, absolute. Their children are in `cloned`.
    globs: dict[str, list[tuple[str, str]]]
    # Per package, active conditional overlay `for/<peer>/home` directories.
    overlays: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def modules(
        cls,
        paths: Paths,
        all_modules: Sequence[Module],
        names: Iterable[str],
        distro: Distro | None,
        *,
        active: Container[str] | None = None,
        all_overlays: bool = False,
        peer_overlays_for: str | None = None,
        options: Mapping[str, Sequence[str]] | None = None,
        all_options: bool = False,
    ) -> "StowDir":
        """The `home/`, active `options/<opt>/home`, and active `for/<peer>/home` overlays of each of `names`, as packages named after their module.

        An unknown name is an error. On a distribution othala does not know,
        only a `git` recipe for every distribution counts.
        """
        selected = list(names)
        peers: Container[str] = set(selected) if active is None else active
        homes: dict[str, str] = {}
        cloned: dict[str, list[tuple[str, str]]] = {}
        clones: list[str] = []
        globs: dict[str, list[tuple[str, str]]] = {}
        overlays: dict[str, list[str]] = {}
        for name in selected:
            module = find(all_modules, name)
            chosen = None if options is None else options.get(name)
            if _fsread.kind_of(module.home) == "dir":
                homes[name] = module.home
            active_opts = (
                module.options if all_options else module.active_options(chosen)
            )
            for opt in active_opts:
                if opt.home is not None and _fsread.kind_of(opt.home) == "dir":
                    overlays.setdefault(name, []).append(opt.home)
            for peer, overlay_home in module.overlays:
                if (all_overlays or peer in peers) and _fsread.kind_of(
                    overlay_home
                ) == "dir":
                    overlays.setdefault(name, []).append(overlay_home)
            recipes = (
                (*module.install, *(r for opt in module.options for r in opt.install))
                if all_options
                else module.all_recipes(chosen)
            )
            for recipe in recipes:
                if recipe.kind != "git" or not recipe.links:
                    continue
                if distro is not None and not recipe.applies(distro):
                    continue
                dest = os.path.join(paths.home, _home_rel(recipe.dest))
                for link, file in recipe.links:
                    if not link.endswith("/*"):
                        entry = (_home_rel(link), os.path.join(dest, file))
                        cloned.setdefault(name, []).append(entry)
                        continue
                    home_dir = _home_rel(link[:-2])
                    clone_dir = os.path.join(dest, file[:-2])
                    globs.setdefault(name, []).append((home_dir, clone_dir))
                    for child in _fsread.listdir(clone_dir):
                        source = os.path.join(clone_dir, child)
                        if child.startswith(".") or _fsread.kind_of(source) != "dir":
                            continue
                        entry = (f"{home_dir}/{child}", source)
                        cloned.setdefault(name, []).append(entry)
                clones.append(dest)
        if peer_overlays_for is not None:
            for other in all_modules:
                if other.name in selected or other.name not in peers:
                    continue
                overlay_home = other.overlay_home(peer_overlays_for)
                if overlay_home is not None and _fsread.kind_of(overlay_home) == "dir":
                    overlays.setdefault(other.name, []).append(overlay_home)
        return cls(paths, homes, cloned, clones, globs, overlays)

    def roots(self, pkg: str) -> list[str]:
        """Every directory root (`home/` and active overlays) that `pkg` links from."""
        out = [self.homes[pkg]] if pkg in self.homes else []
        out.extend(self.overlays.get(pkg, ()))
        return out

    def packages(self) -> list[str]:
        """Every package, sorted."""
        return sorted({*self.homes, *self.overlays, *self.cloned, *self.globs})

    def _walk_root(self, top: str) -> tuple[list[str], list[str]]:
        shown = show(top, self.paths.home)
        if _fsread.lstat(os.path.join(top, ".stow-local-ignore")) is not None:
            raise LinkError(
                f"{shown}: .stow-local-ignore is not supported; stow's default ignore list applies"
            )
        files: list[str] = []
        dirs = [""]
        for rel, kind in _fsread.walk(top):
            if ignored(rel):
                continue
            match kind:
                case "dir":
                    dirs.append(rel)
                case "file" | "symlink":
                    files.append(rel)
                case _:
                    raise LinkError(
                        f"{show(os.path.join(top, rel), self.paths.home)} is a special file; "
                        "a package holds files, links and directories"
                    )
        return files, dirs

    def tree(self, pkg: str) -> Tree:
        """What `pkg` holds, less what stow ignores; empty for a module whose links all come from a clone."""
        roots = self.roots(pkg)
        if not roots:
            return Tree()
        files: list[str] = []
        seen_files: set[str] = set()
        dirs: dict[str, None] = {}
        for top in roots:
            root_files, root_dirs = self._walk_root(top)
            for rel in root_files:
                if rel in seen_files:
                    raise LinkError(
                        f"~/{rel} appears in multiple directories of module {pkg}"
                    )
                seen_files.add(rel)
                files.append(rel)
            for directory in root_dirs:
                dirs[directory] = None
        return Tree(tuple(files), tuple(dirs))

    def sources(self, pkg: str, tree: Tree) -> list[tuple[str, str]]:
        """Each link of `pkg` as a path under `$HOME` and the absolute file it is for."""
        roots = self.roots(pkg)
        if len(roots) == 1:
            out = [(rel, os.path.join(roots[0], rel)) for rel in tree.files]
        elif roots:
            by_rel: dict[str, str] = {}
            for top in roots:
                root_files, _ = self._walk_root(top)
                for rel in root_files:
                    by_rel[rel] = os.path.join(top, rel)
            out = [(rel, by_rel[rel]) for rel in tree.files]
        else:
            out = []
        out.extend(self.cloned.get(pkg, ()))
        return out


def _home_rel(template: str) -> str:
    """The path under `$HOME` of a `~/...` path that manifest loading already validated."""
    return template.removeprefix("~/")


@dataclass(frozen=True)
class Change:
    """One path under `$HOME` and what the plan does to it.

    `kind`:
    - `in-place`: already linked; `target` is the link as it is, which may be spelled differently from how this would write it.
    - `create`: nothing there yet.
    - `relink`: a link into the checkout, pointing somewhere else (`was`).
    - `conflict`: something that is not ours, moved to `backup`, then linked.
    - `stale`: a link into the stow directory whose file is gone; `prune` removes the directories that leaves empty, up to it.
    - `replace`: a directory holding only stale links, which go first, then the link; it is backed up only if still there.
    - `unlink`: a link of the package, removed by `unlink`.

    `link` and `prune` are paths under `$HOME`, `backup` one under the state directory.
    """

    kind: str
    link: str
    target: str = ""
    was: str = ""
    backup: str | None = None
    prune: str | None = None

    def op(self) -> Spec:
        """The operation spec for `txn.run`."""
        home = _wire("home", self.link)
        if self.kind in ("stale", "unlink"):
            stop = None if self.prune is None else _wire("home", self.prune)
            return {"op": "remove", "loc": home, "prune_up_to": stop}
        return {
            "op": "symlink",
            "link": home,
            "target": self.target,
            "backup": None if self.backup is None else _wire("state", self.backup),
            "replace_link": self.kind == "relink",
        }


@dataclass
class Plan:
    changes: list[Change] = field(default_factory=list)

    def conflicts(self, paths: Paths, *, dry_run: bool) -> list[str]:
        """What will be backed up, said before it is, as the bash pre-pass did."""
        verb = "would back it up" if dry_run else "backing it up"
        return [
            f"conflict: {show(os.path.join(paths.home, c.link), paths.home)} exists "
            f"and is not ours, {verb} to {show(os.path.join(paths.state, c.backup), paths.home)}"
            for c in self.changes
            if c.kind == "conflict" and c.backup is not None
        ]

    def pending(self) -> list[Change]:
        """Everything but what is already in place."""
        return [c for c in self.changes if c.kind != "in-place"]

    def ops(self) -> list[Spec]:
        """The specs, removals first as stow unlinked before it linked.

        What is in place stays as an op that prechecks as done, so a summary
        counts it.
        """
        removal = [c for c in self.changes if c.kind in ("stale", "unlink")]
        rest = [c for c in self.changes if c.kind not in ("stale", "unlink")]
        return [c.op() for c in (*removal, *rest)]


class _Frame:
    """Absolute, normalised paths the planners compare links against."""

    def __init__(self, paths: Paths, stow: StowDir):
        self.paths = paths
        self.home = normalize(paths.home)
        # What a link must point into to be a stow link: the modules directory.
        self.stow = normalize(os.path.join(paths.root, "modules"))
        # The config checkout, and the clones of the `git` recipes.
        self.roots = [normalize(paths.root), *map(normalize, stow.clones)]
        self._locatable = [
            normalize(p)
            for p in (
                paths.home,
                paths.root,
                paths.state,
                paths.cache,
                paths.config,
                paths.data,
                "/etc",
            )
        ]

    def ours(self, to: str) -> bool:
        return any(_inside(to, root) for root in self.roots)

    def abs(self, rel: str) -> str:
        return normalize(os.path.join(self.paths.home, rel)) if rel else self.home

    def points_at(self, rel: str) -> tuple[str, str] | None:
        """The contents of the link at `rel` and where it points, if it is a symlink."""
        path = self.abs(rel)
        meta = _fsread.lstat(path)
        if meta is None or _fsread.kind(meta) != "symlink":
            return None
        contents = os.readlink(path)
        return contents, resolve(path, contents)

    def dangling(self, to: str) -> bool:
        """Whether `to` names nothing: the file a link was for has gone."""
        if not any(_inside(to, root) for root in self._locatable):
            return False
        return _fsread.lstat(to) is None

    def sweep(
        self,
        directory: str,
        top: bool,
        checkout: str,
        stop: str,
        skip: Callable[[str], bool],
    ) -> tuple[list[Change], bool]:
        """The links into `checkout` below `directory` whose file is gone, each pruning up to `stop`, and whether nothing else is there.

        `skip` names paths other plans own. Below the `top` directory, one
        holding a file or another link is not ours: its subdirectories are
        left unread, so a large foreign tree costs one listing.
        """
        stale: list[Change] = []
        subdirs: list[str] = []
        gone, foreign = True, False
        base = self.abs(directory)
        for name in _fsread.listdir(base):
            link = f"{directory}/{name}" if directory else name
            if skip(link):
                gone = False
                continue
            kind = _fsread.kind_of(os.path.join(base, name))
            if kind == "dir":
                subdirs.append(link)
            elif kind == "symlink":
                at = self.points_at(link)
                if at is not None and _inside(at[1], checkout) and self.dangling(at[1]):
                    stale.append(Change("stale", link, was=at[0], prune=stop))
                else:
                    foreign = True
            else:
                foreign = True
        if foreign and not top:
            return stale, False
        for sub in subdirs:
            more, everything = self.sweep(sub, False, checkout, stop, skip)
            stale.extend(more)
            gone = gone and everything
        return stale, gone and not foreign

    def check_parents(self, link: str, seen: set[str]) -> None:
        """Refuse to link below a symlinked directory.

        The link would land somewhere else, and a relative target would be
        wrong there. Stow refused too.
        """
        current = _parent(link)
        while current and current not in seen:
            seen.add(current)
            at = self.points_at(current)
            if at is not None:
                shown = show(self.abs(current), self.paths.home)
                if self.ours(at[1]):
                    raise LinkError(
                        f"{shown} is a link into the checkout (a folded stow directory)",
                        f"remove the link (rm {shown}) and run othala link again",
                    )
                raise LinkError(
                    f"{shown} is a link to {at[0]}; othala does not link inside a linked directory",
                    f"make {shown} a real directory, then run othala link again",
                )
            current = _parent(current)

    def glob_stale(
        self, stow: StowDir, pkg: str, owned: Container[str]
    ) -> list[Change]:
        """The links of `pkg`'s globs whose clone directory is gone; only the direct children of each glob's directory are read."""
        stale: list[Change] = []
        for home_dir, clone_dir in stow.globs.get(pkg, ()):
            # Without the clone every link would look dangling.
            if _fsread.kind_of(clone_dir) != "dir":
                continue
            inside = normalize(clone_dir)
            for name in _fsread.listdir(self.abs(home_dir)):
                rel = f"{home_dir}/{name}"
                at = None if rel in owned else self.points_at(rel)
                if at is not None and _inside(at[1], inside) and self.dangling(at[1]):
                    stale.append(Change("stale", rel, was=at[0]))
        return stale


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def link(paths: Paths, stow: StowDir, pkgs: Sequence[str], stamp: str) -> Plan:
    """Link `pkgs`, backing up what is in the way under `state/backup/<stamp>/`."""
    f = _Frame(paths, stow)
    owner: dict[str, str] = {}
    seen: set[str] = set()
    plan = Plan()
    dirs: set[str] = set()

    for pkg in pkgs:
        tree = stow.tree(pkg)
        dirs.update(tree.dirs)
        for _, clone_dir in stow.globs.get(pkg, ()):
            if _fsread.lstat(clone_dir) is None:
                _LOG.warning(
                    "%s is not there; run othala sync pkg %s, then othala link",
                    show(clone_dir, paths.home),
                    pkg,
                )
        for rel, src in stow.sources(pkg, tree):
            if rel in owner:
                raise LinkError(
                    f"~/{rel} is in two stow packages: {owner[rel]} and {pkg}"
                )
            owner[rel] = pkg
            # Only a clone's file can be missing: the recipe has not run.
            if _fsread.lstat(src) is None:
                _LOG.warning(
                    "%s is not there; run othala sync pkg %s, then othala link",
                    show(src, paths.home),
                    pkg,
                )
                continue
            f.check_parents(rel, seen)
            source = normalize(src)
            target = stow_target(f.home, rel, source)
            backup = f"backup/{stamp}/{rel}"
            kind = _fsread.kind_of(f.abs(rel))
            if kind is None:
                change = Change("create", rel, target)
            elif kind == "symlink":
                was, to = f.points_at(rel) or ("", "")
                if to == source:
                    change = Change("in-place", rel, was)
                elif f.ours(to):
                    change = Change("relink", rel, target, was)
                else:
                    change = Change("conflict", rel, target, backup=backup)
            elif kind == "dir":
                stale, replaceable = f.sweep(
                    rel, False, f.stow, _parent(rel), lambda _: False
                )
                if replaceable:
                    plan.changes.extend(stale)
                    change = Change("replace", rel, target, backup=backup)
                else:
                    change = Change("conflict", rel, target, backup=backup)
            else:
                change = Change("conflict", rel, target, backup=backup)
            plan.changes.append(change)

    # Links left behind by files that left the package: stow cleaned up
    # dangling links into its directory in every directory it walked. A
    # subdirectory no package has any more is swept too, and the directories
    # it leaves empty go.
    def skip(rel: str) -> bool:
        return rel in owner or rel in dirs

    for directory in sorted(dirs):
        if _fsread.kind_of(f.abs(directory)) != "dir":
            continue
        stale, _ = f.sweep(directory, True, f.stow, directory, skip)
        plan.changes.extend(stale)
    for pkg in pkgs:
        plan.changes.extend(f.glob_stale(stow, pkg, owner))
    return plan


def unlink(paths: Paths, stow: StowDir, pkgs: Sequence[str]) -> Plan:
    """Remove the links of `pkgs`; what is not a link of theirs is left alone, and so are the directories."""
    f = _Frame(paths, stow)
    plan = Plan()
    for pkg in pkgs:
        tree = stow.tree(pkg)
        files: set[str] = set()
        for rel, src in stow.sources(pkg, tree):
            at = f.points_at(rel)
            if at is not None:
                if at[1] == normalize(src):
                    plan.changes.append(Change("unlink", rel, was=at[0]))
                else:
                    _LOG.debug(
                        "%s is not a link of %s; leaving it",
                        show(f.abs(rel), paths.home),
                        pkg,
                    )
            files.add(rel)
        plan.changes.extend(f.glob_stale(stow, pkg, files))
        if not tree.dirs:
            continue
        pkg_roots = [normalize(r) for r in stow.roots(pkg)]
        for directory in tree.dirs:
            if _fsread.kind_of(f.abs(directory)) != "dir":
                continue
            for name in _fsread.listdir(f.abs(directory)):
                rel = f"{directory}/{name}" if directory else name
                if rel in files:
                    continue
                at = f.points_at(rel)
                if (
                    at is not None
                    and any(_inside(at[1], r) for r in pkg_roots)
                    and f.dangling(at[1])
                ):
                    plan.changes.append(Change("stale", rel, was=at[0]))
    return plan
