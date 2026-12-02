"""What installing a module takes: its packages and every other `install` recipe, as transaction ops.

Mirrors Rust's `pkg::plan`, `recipe::plan` and `release::plan` (`src/pkg.rs`,
`src/recipe.rs`, `src/release.rs`): the ops come back in the order the
transaction runs them. `install_ops` is the one entry point.

Planning does only the small, safe work: it asks pacman or rpm what is
installed, fetches a `.repo` file, resolves a release's version and, for a
signed manifest, downloads and checks it. The binary itself is downloaded
when its op runs.
"""

import json
import logging
import os
import platform as host_platform
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..paths import Paths
from ..sysio import archive as _archive
from ..sysio import net as _net
from ..sysio import proc as _proc
from ..txn.fs import Loc, TxnFs
from ..txn.ops import pkg as txn_pkg
from ..ui import prompt as _prompt
from . import catalog as modules
from . import local_toml
from .catalog import Distro, Module, ModuleError, Recipe

_LOG = logging.getLogger(__name__)
Log = Callable[[str, str], None]
Op = dict[str, Any]

REPO_FILE_CAP = 64 * 1024
VERSION_CAP = 256
API_CAP = 4 << 20
MANIFEST_CAP = 1 << 20
KEY_CAP = 64 * 1024
_VERSION_SAFE = frozenset("._+-")
_NAMES = ("version", "tag", "platform")


def _flag(name: str) -> bool:
    value = os.environ.get(name)
    return bool(value) and value != "0" and value.lower() != "false"


def _home(what: str, template: str) -> Loc:
    try:
        return Loc("home", modules.home_rel(what, template))
    except modules._Bad as error:
        raise ModuleError(str(error)) from error


# --- questions --------------------------------------------------------------


def _interactive() -> bool:
    return not _flag("CI") and sys.stdin.isatty() and sys.stderr.isatty()


def _ask(question: str, default: bool) -> bool:
    try:
        return _prompt.confirm(question, default)
    except _prompt.PromptError as error:
        raise ModuleError(str(error)) from None


def confirm(question: str, default: bool, *, yes: bool) -> bool:
    """A yes/no question; `--yes` answers it, and without a terminal the default is taken."""
    if yes:
        return True
    return _ask(question, default) if _interactive() else default


def confirm_unchecked(question: str) -> bool:
    """Going on without a check that was promised: `--yes` does not answer it."""
    if not _interactive():
        raise ModuleError(
            f"{question} needs an answer", "run again in a terminal to answer it"
        )
    return _ask(question, False)


# --- packages ---------------------------------------------------------------


@dataclass
class PackagePlan:
    ops: list[Op] = field(default_factory=list)
    info: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def extras(paths: Paths) -> list[str]:
    """`[packages] extra` in local.toml."""
    document, _ = local_toml.read(paths)
    section = document.unwrap().get("packages")
    listed = section.get("extra") if isinstance(section, dict) else None
    if listed is None:
        return []
    if not isinstance(listed, list) or not all(isinstance(n, str) for n in listed):
        raise ModuleError("[packages] extra must be a list of package names")
    for name in listed:
        try:
            modules.check_package(name)
        except modules._Bad as error:
            raise ModuleError(f"in [packages] extra: {error}") from error
    return listed


def _helper() -> str | None:
    """paru by preference, yay if that is what the machine has; `OTHALA_AUR_HELPER` first.

    A helper that cannot run is not one.
    """
    candidates = (
        [os.environ["OTHALA_AUR_HELPER"]] if os.environ.get("OTHALA_AUR_HELPER") else []
    )
    candidates += [h for h in ("paru", "yay") if h not in candidates]
    for helper in (h for h in candidates if _proc.which(h) is not None):
        try:
            if _proc.run([helper, "--version"]).code == 0:
                return helper
        except _proc.ProcError:
            continue
    return None


def _install(tool: dict[str, str], packages: list[str], noconfirm: bool) -> Op:
    return {
        "op": "package_install",
        "tool": tool,
        "packages": packages,
        "noconfirm": noconfirm,
    }


def package_plan(
    paths: Paths,
    all_modules: Sequence[Module],
    names: Sequence[str],
    machine: Distro,
    noconfirm: bool,
) -> PackagePlan:
    """What the declared packages of `names` (with what they require) still need installing."""
    closure = modules.closure(all_modules, names)
    declared: list[modules.Package] = []
    for name in closure:
        declared.extend(modules.find(all_modules, name).packages(machine))
    plan = PackagePlan()
    if closure:
        plan.info.append(f"modules: {' '.join(closure)}")
    if machine == "arch":
        _plan_pacman(paths, declared, noconfirm, plan)
    else:
        _plan_dnf(paths, declared, noconfirm, plan)
    return plan


def _run(argv: list[str]) -> _proc.Out:
    try:
        return _proc.run(argv)
    except _proc.ProcError as error:
        raise ModuleError(error.chain()) from error


def _plan_pacman(
    paths: Paths, declared: list[modules.Package], noconfirm: bool, plan: PackagePlan
) -> None:
    if _proc.which("pacman") is None:
        raise ModuleError("pacman is missing; it is needed to install packages on Arch")
    have = set(_run(["pacman", "-Qq"]).lines())

    def missing(names: list[str]) -> list[str]:
        return sorted({n for n in names if n not in have})

    repo = missing([p.name for p in declared if not p.aur])
    aur = missing([p.name for p in declared if p.aur])
    extra = missing(extras(paths))
    if repo:
        plan.info.append(f"installing {len(repo)} package(s) from the repositories")
        plan.ops.append(_install({"tool": "pacman"}, repo, noconfirm))
    # An extra goes through the helper when there is one: a helper covers the
    # repositories too, and local.toml does not say where it is from.
    if aur or extra:
        helper = _helper()
        if helper is not None:
            plan.info.append(
                f"installing {len(aur) + len(extra)} package(s) with {helper}"
            )
            plan.ops.append(
                _install({"tool": "helper", "name": helper}, [*aur, *extra], noconfirm)
            )
        else:
            if aur:
                plan.warnings.append(
                    f"no AUR helper found; {' '.join(aur)} stay missing (install.sh installs paru)"
                )
            if extra:
                plan.ops.append(_install({"tool": "pacman"}, extra, noconfirm))
    if not (repo or aur or extra):
        plan.info.append("every declared package is installed")


def _plan_dnf(
    paths: Paths, declared: list[modules.Package], noconfirm: bool, plan: PackagePlan
) -> None:
    if _proc.which("dnf") is None:
        raise ModuleError("dnf is missing; it is needed to install packages on Fedora")
    # An AUR entry has no Fedora meaning: never sent to dnf.
    names = sorted({p.name for p in declared if not p.aur} | set(extras(paths)))
    have: set[str] = set()
    if names:
        out = _run(["rpm", "-q", "--qf", "%{NAME}\\n", *names])
        have = {line for line in out.lines() if line in names}
    missing = [n for n in names if n not in have]
    if missing:
        plan.info.append(f"installing {len(missing)} package(s) with dnf")
        plan.ops.append(_install({"tool": "dnf"}, missing, noconfirm))
    else:
        plan.info.append("every declared package is installed")


# --- recipes ----------------------------------------------------------------


def _loc_wire(loc: Loc | None) -> dict[str, str] | None:
    return None if loc is None else loc.wire()


def _plan_repo(module: str, url: str, log: Log, *, yes: bool) -> Op | None:
    """Show what the repository file would configure and ask; no op when it is already configured."""
    try:
        body = _net.get(url, REPO_FILE_CAP)
    except OSError as error:
        raise ModuleError(f"fetching the repository file {url}: {error}") from error
    sections = txn_pkg.parse_repo(body.decode("utf-8", errors="replace"))
    if not sections:
        raise ModuleError(f"{url} has no repository section")
    if (found := txn_pkg.installed_repo(sections)) is not None:
        log("info", f"{module}: repository from {url} is already configured ({found})")
        return None
    log("info", f"{module}: repository file {url}")
    for section in sections:
        log(
            "info",
            f"  [{section['id']}] baseurl {' '.join(section['baseurls'])}, gpgkey {' '.join(section['gpgkeys'])}",
        )
    ids = ", ".join(s["id"] for s in sections)
    if not confirm(
        f"{module}: add the dnf repository {ids} from {url}?", False, yes=yes
    ):
        raise ModuleError(
            f"{module}: the repository {url} was not approved", "pass --yes to add it"
        )
    return {"op": "add_repo", "url": url, "sections": sections}


def recipe_ops(
    paths: Paths, module: Module, machine: Distro, log: Log, *, yes: bool
) -> list[Op]:
    """The ops of the non-`pkg` recipes of `module` that apply here, in list order."""
    ops: list[Op] = []
    for recipe in (r for r in module.install if r.applies(machine)):
        match recipe.kind:
            case "npm":
                prefix = _home("prefix", recipe.prefix) if recipe.prefix else None
                ops.append(
                    {
                        "op": "npm_install",
                        "packages": list(recipe.packages),
                        "prefix": _loc_wire(prefix),
                        "manager": recipe.manager,
                    }
                )
            case "uv":
                ops.append(
                    {
                        "op": "uv_install",
                        "packages": list(recipe.packages),
                        "python": recipe.python,
                    }
                )
            case "git":
                ops.append(
                    {
                        "op": "clone_into",
                        "url": recipe.url,
                        "dest": _home("dest", recipe.dest).wire(),
                    }
                )
            case "repo":
                if (
                    op := _plan_repo(module.name, recipe.repo_url, log, yes=yes)
                ) is not None:
                    ops.append(op)
            case "release":
                ops.extend(release_ops(paths, module, recipe, log))
    return ops


def install_ops(
    paths: Paths,
    all_modules: Sequence[Module],
    names: Sequence[str],
    machine: Distro,
    log: Log,
    *,
    yes: bool,
) -> list[Op]:
    """What installing `names` (with what they require) takes, in order: every
    module's repository ops, the package batch, then the other recipes in module
    and list order, between a pair of `guard_files` so an installer's append to a
    shell rc file does not land in the config checkout."""
    noconfirm = _flag("OTHALA_NOCONFIRM") or yes
    plan = package_plan(paths, all_modules, names, machine, noconfirm)
    for line in plan.info:
        log("info", line)
    for line in plan.warnings:
        log("warn", line)
    first: list[Op] = []
    rest: list[Op] = []
    # Modules that link into the same clone each name it; it is cloned once.
    clones: dict[str, str] = {}
    for name in modules.closure(all_modules, names):
        for op in recipe_ops(
            paths, modules.find(all_modules, name), machine, log, yes=yes
        ):
            if op["op"] == "clone_into":
                dest = json.dumps(op["dest"])
                if dest in clones and clones[dest] != op["url"]:
                    shown = TxnFs(paths).show(Loc.parse(op["dest"]))
                    raise ModuleError(
                        f"{shown} is cloned from both {clones[dest]} and {op['url']}"
                    )
                if dest in clones:
                    continue
                clones[dest] = op["url"]
            (first if op["op"] == "add_repo" else rest).append(op)
    ops = [*first, *plan.ops]
    if rest:
        ops = [*ops, {"op": "guard_files", "phase": "begin"}, *rest]
        ops.append({"op": "guard_files", "phase": "end"})
    return ops


# --- releases ---------------------------------------------------------------


@dataclass(frozen=True)
class Release:
    """A release recipe with its placeholders filled in for this machine."""

    version: str
    tag: str
    platform: str
    url: str
    asset: str
    digest: str | None
    format: _archive.Format | None
    gunzip: bool
    dest: Loc
    links: tuple[tuple[Loc, str], ...]
    # What `digest` is: sha256, or sha512 from a manifest.
    algorithm: str = "sha256"

    def fill(self, text: str) -> str:
        return _fill(text, self.version, self.tag, self.platform)


def _fill(text: str, version: str, tag: str, platform: str) -> str:
    return (
        text.replace("{version}", version)
        .replace("{tag}", tag)
        .replace("{platform}", platform)
    )


def _is_version(text: str) -> bool:
    return (
        len(text) <= 64
        and text[:1].isascii()
        and text[:1].isalnum()
        and all(c.isascii() and (c.isalnum() or c in _VERSION_SAFE) for c in text)
    )


def _inside(what: str, value: str) -> str:
    """The path inside `dest` that a link value points at: `{dir}` or `{dir}/x`."""
    if not value.startswith("{dir}"):
        raise ModuleError(f"{what} must start with {{dir}}, not {value}")
    rest = value[len("{dir}") :]
    if rest == "":
        return ""
    if not rest.startswith("/"):
        raise ModuleError(f"{what}: {value} must be {{dir}} or {{dir}}/path")
    try:
        modules._check_rel(rest[1:])
    except modules._Bad as error:
        raise ModuleError(f"{what} {value}: {error}") from error
    return rest[1:]


def _asset_digest(item: Mapping[str, Any]) -> str | None:
    digest = item.get("digest")
    if isinstance(digest, str) and digest.startswith("sha256:"):
        hexed = digest[len("sha256:") :]
        if modules._is_hex(hexed, 64):
            return hexed.lower()
    return None


def _github_latest(repo: str) -> tuple[str, list[dict[str, Any]]]:
    """The latest release of `repo`: its tag and assets (name, url, digest)."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        body = _net.get(url, API_CAP)
    except OSError as error:
        raise ModuleError(f"asking GitHub for the latest {repo}: {error}") from error
    try:
        doc = json.loads(body)
    except ValueError as error:
        raise ModuleError(f"{url} did not answer JSON: {error}") from error
    tag = doc.get("tag_name") if isinstance(doc, dict) else None
    if not isinstance(tag, str):
        raise ModuleError(f"{repo} has no latest release")
    assets = []
    for item in doc.get("assets") or []:
        if (
            isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and isinstance(item.get("browser_download_url"), str)
        ):
            assets.append(
                {
                    "name": item["name"],
                    "url": item["browser_download_url"],
                    "digest": _asset_digest(item),
                }
            )
    return tag, assets


def _from_manifest(url: str, assets: list[dict[str, Any]]) -> str:
    """The version in the JSON manifest at `url`; its download and sha512 go to `assets`."""
    try:
        body = _net.get(url, API_CAP)
    except OSError as error:
        raise ModuleError(f"asking {url} for the latest release: {error}") from error
    try:
        doc = json.loads(body)
    except ValueError as error:
        raise ModuleError(f"{url} did not answer JSON: {error}") from error
    fields = {
        k: doc.get(k) if isinstance(doc, dict) else None
        for k in ("version", "url", "sha512")
    }
    if not all(isinstance(v, str) for v in fields.values()):
        raise ModuleError(f"{url} must give a version, a url and a sha512")
    version, download, sha512 = fields["version"], fields["url"], fields["sha512"]
    assert (
        isinstance(version, str)
        and isinstance(download, str)
        and isinstance(sha512, str)
    )
    if not _is_version(version):
        raise ModuleError(
            f'{url} answered the version "{version[:40]}", which is not like 1.2.3'
        )
    if not modules._is_hex(sha512, 128):
        raise ModuleError(f"{url} gives a sha512 that is not 128 hex digits")
    assets.append({"name": "", "url": download, "digest": sha512.lower()})
    return version


def resolve(recipe: Recipe) -> Release:
    """The version to install and where it goes, for this machine."""
    arch = host_platform.machine()
    platforms = dict(recipe.platforms)
    if arch not in platforms:
        raise ModuleError(
            f"no release for {arch}", f"this recipe has: {' '.join(sorted(platforms))}"
        )
    platform = platforms[arch]
    assets: list[dict[str, Any]] = []
    if isinstance(recipe.version, str):
        try:
            body = _net.get(recipe.version, VERSION_CAP)
        except OSError as error:
            raise ModuleError(
                f"asking {recipe.version} for its version: {error}"
            ) from error
        text = body.decode("utf-8", errors="replace").strip()
        if not _is_version(text):
            raise ModuleError(
                f'{recipe.version} answered "{text[:40]}", which is not a version like 1.2.3'
            )
        tag = version = text
    elif "manifest" in recipe.version:
        manifest = _fill(recipe.version["manifest"], "", "", platform)
        tag = version = _from_manifest(manifest, assets)
    else:
        github = recipe.version["github"]
        tag, assets = _github_latest(github)
        version = tag.removeprefix("v")
        if not _is_version(version):
            raise ModuleError(
                f'{github}\'s latest tag "{tag[:40]}" is not a usable version'
            )
    fill = lambda text: _fill(text, version, tag, platform)
    digest = None
    algorithm = "sha256"
    if isinstance(recipe.version, Mapping) and "manifest" in recipe.version:
        url, digest, algorithm = assets[0]["url"], assets[0]["digest"], "sha512"
    elif recipe.url is not None:
        url = fill(recipe.url)
        digest = next((a["digest"] for a in assets if a["url"] == url), None)
    else:
        assert recipe.asset is not None
        name = fill(recipe.asset)
        found = next((a for a in assets if a["name"] == name), None)
        if found is None:
            names = " ".join(a["name"] for a in assets[:12])
            raise ModuleError(
                f"release {tag} has no asset named {name}", f"it has: {names}"
            )
        url, digest = found["url"], found["digest"]
    if txn_host(url) == "":
        raise ModuleError(f"asset: {url} is not an https URL")
    asset = url.split("?")[0].split("#")[0].rsplit("/", 1)[-1]
    fmt = _archive.format_of(asset)
    links = []
    for link, target in recipe.links:
        inner = _inside("link target", fill(target))
        if fmt is None and inner:
            raise ModuleError(
                f"{asset} is a plain file, so a link can only point at {{dir}}, not {target}"
            )
        links.append((_home("link", fill(link)), inner))
    return Release(
        version=version,
        tag=tag,
        platform=platform,
        url=url,
        asset=asset,
        digest=digest,
        format=fmt,
        gunzip=_archive.is_gz(asset),
        dest=_home("dest", fill(recipe.dest)),
        links=tuple(links),
        algorithm=algorithm,
    )


def txn_host(url: str) -> str:
    return (
        url.removeprefix("https://").split("/")[0] if url.startswith("https://") else ""
    )


def _checksum_of(text: str, asset: str) -> str | None:
    """The sha256 for `asset` in `SHA256SUMS`-style text, or the digest of a file that holds just one."""
    lines = [line.split() for line in text.splitlines() if line.split()]
    for words in lines:
        if (
            len(words) == 2
            and modules._is_hex(words[0], 64)
            and words[1].removeprefix("*") == asset
        ):
            return words[0].lower()
    if len(lines) == 1 and len(lines[0]) == 1 and modules._is_hex(lines[0][0], 64):
        return lines[0][0].lower()
    return None


@dataclass(frozen=True)
class Found:
    """The check for a download: `sha256`, or `missing`, why the promised evidence is not there."""

    sha256: str | None = None
    missing: str | None = None


def _verify_checksums(template: str, release: Release) -> Found:
    url = release.fill(template)
    try:
        body = _net.get(url, MANIFEST_CAP).decode("utf-8", errors="replace")
    except OSError as error:
        return Found(missing=f"{url} could not be downloaded ({error})")
    if (found := _checksum_of(body, release.asset)) is not None:
        return Found(found)
    return Found(missing=f"{url} has no sha256 for {release.asset}")


def _verify_manifest(check: Mapping[str, str], release: Release) -> Found:
    """The sha256 the manifest of `release`, signed by the pinned key, gives for the binary."""
    if _proc.which("gpg") is None:
        raise ModuleError(
            "gpg is not installed, and the manifest signature cannot be checked without it",
            "install gnupg",
        )
    failures: list[str] = []

    def get(what: str, url: str, cap: int) -> bytes | None:
        try:
            return _net.get(url, cap)
        except OSError as error:
            failures.append(f"{what} {url} could not be downloaded ({error})")
            return None

    manifest = get("the manifest", release.fill(check["url"]), MANIFEST_CAP)
    signature = get("the manifest signature", release.fill(check["signature"]), KEY_CAP)
    key = get("the signing key", check["key"], KEY_CAP)
    if manifest is None or signature is None or key is None:
        return Found(missing="; ".join(failures))
    try:
        with tempfile.TemporaryDirectory(prefix="othala-gpg-") as directory:
            _check_signature(directory, check["fingerprint"], key, manifest, signature)
    except ModuleError as error:
        raise ModuleError(
            f"the manifest is not signed by the pinned key; nothing was installed: {error}"
        ) from error
    try:
        doc = json.loads(manifest)
    except ValueError as error:
        raise ModuleError(f"the manifest is not JSON: {error}") from error
    path = release.fill(check["checksum"])
    value: Any = doc
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    if not isinstance(value, str):
        return Found(missing=f"the signed manifest has no checksum at {path}")
    if not modules._is_hex(value, 64):
        raise ModuleError(f"the manifest's checksum at {path} is not a sha256: {value}")
    return Found(value.lower())


def _check_signature(
    directory: str, fingerprint: str, key: bytes, data: bytes, signature: bytes
) -> None:
    """Import `key` into a fresh keyring, insist it is `fingerprint`, and check the detached signature."""
    want = fingerprint.upper()
    files = {
        name: os.path.join(directory, name)
        for name in ("key.asc", "manifest", "manifest.sig")
    }
    for name, body in zip(files, (key, data, signature), strict=True):
        with open(files[name], "wb") as handle:
            handle.write(body)
        os.chmod(files[name], 0o600)

    def gpg(*args: str) -> _proc.Out:
        try:
            return _proc.run(
                ["gpg", "--batch", "--no-tty", "--status-fd", "1", *args],
                env={"GNUPGHOME": directory},
            )
        except _proc.ProcError as error:
            raise ModuleError(error.chain()) from error

    def complaint(out: _proc.Out) -> str:
        text = out.stderr.decode(errors="replace")
        return next((line.strip() for line in text.splitlines() if line.strip()), "")

    out = gpg("--import", files["key.asc"])
    if out.code != 0:
        raise ModuleError(f"gpg could not import the key: {complaint(out)}")
    imported = [
        fields[1].upper()
        for line in out.lines()
        if line.startswith("[GNUPG:] IMPORT_OK ")
        and len(fields := line.removeprefix("[GNUPG:] IMPORT_OK ").split()) > 1
    ]
    if not imported or any(f != want for f in imported):
        raise ModuleError(
            f"the key at the pinned URL is {', '.join(imported)}, not {want}"
        )
    out = gpg("--verify", files["manifest.sig"], files["manifest"])
    status = out.lines()
    signed = False
    for line in status:
        if line.startswith("[GNUPG:] VALIDSIG "):
            fields = line.removeprefix("[GNUPG:] VALIDSIG ").split()
            signed = (
                signed
                or bool(fields)
                and (fields[0].upper() == want or fields[-1].upper() == want)
            )
    bad = any(
        line.startswith(f"[GNUPG:] {kind} ")
        for line in status
        for kind in ("BADSIG", "EXPKEYSIG", "REVKEYSIG", "ERRSIG")
    )
    if out.code != 0 or bad or not signed:
        raise ModuleError(
            f"gpg does not accept the signature as made by {want}: {complaint(out)}"
        )


def release_ops(paths: Paths, module: Module, recipe: Recipe, log: Log) -> list[Op]:
    """The ops that install `recipe` for `module`: download to `dest`, point each link at it, and remove the version the links left."""
    release = resolve(recipe)
    name = module.name
    verify = recipe.verify
    if verify is not None:
        method = "signed manifest" if "manifest" in verify else "checksum file"
    elif release.algorithm == "sha512":
        method = "the sha512 in its unsigned manifest, from the same host"
    elif release.digest is not None:
        method = "GitHub digest"
    else:
        method = "nothing"
    key = ""
    if verify is not None and "manifest" in verify:
        key = f", key {verify['manifest']['fingerprint'].upper()}"
    log(
        "info",
        f"{name}: {release.platform} {release.version} from {txn_host(release.url)}, verified by {method}{key}",
    )
    if verify is not None and "manifest" in verify:
        found = _verify_manifest(verify["manifest"], release)
    elif verify is not None:
        found = _verify_checksums(verify["checksums"], release)
    elif release.digest is not None:
        found = Found(release.digest)
    else:
        log(
            "warn",
            f"{name}: {release.asset} is unverified: nothing publishes a checksum for it",
        )
        return _release_ops(paths, name, release, None)
    sha256 = found.sha256
    if sha256 is not None:
        log("info", f"{name}: {release.asset} has {release.algorithm} {sha256}")
    else:
        why = found.missing
        question = f"{name}: {why}. Install {release.version} without that check?"
        if not confirm_unchecked(question):
            raise ModuleError(f"{name}: {why}", "nothing was installed")
        log("warn", f"{name}: installing {release.version} unverified: {why}")
    return _release_ops(paths, name, release, sha256)


def _release_ops(
    paths: Paths, name: str, release: Release, sha256: str | None
) -> list[Op]:
    fs = TxnFs(paths)
    absolute = fs.abs(release.dest)
    needs = sorted({inner for _, inner in release.links if inner})
    ops: list[Op] = [
        {
            "op": "release_fetch",
            "name": name,
            "version": release.version,
            "url": release.url,
            "dest": release.dest.wire(),
            "sha256": sha256,
            **(
                {"algorithm": release.algorithm}
                if release.algorithm != "sha256"
                else {}
            ),
            "format": release.format,
            "gunzip": release.gunzip,
            "needs": needs,
        }
    ]
    for link, inner in release.links:
        ops.append(
            {
                "op": "symlink",
                "link": link.wire(),
                "target": f"{absolute}/{inner}" if inner else absolute,
                "backup": None,
                "replace_link": True,
            }
        )
    ops.extend(
        {"op": "release_prune", "old": old.wire()} for old in _previous(fs, release)
    )
    return ops


def _previous(fs: TxnFs, release: Release) -> list[Loc]:
    """The other versions that the links point into now: siblings of `dest` named like it."""
    parent, name = release.dest.parent(), release.dest.rel.rsplit("/", 1)[-1]
    if parent is None or release.version not in name:
        return []
    prefix, _, suffix = name.partition(release.version)

    def versioned(candidate: str) -> bool:
        if not (candidate.startswith(prefix) and candidate.endswith(suffix)):
            return False
        return candidate[len(prefix) : len(candidate) - len(suffix)][:1].isdigit()

    depth = len(parent.rel.split("/")) if parent.rel else 0
    old: list[Loc] = []
    for link, _ in release.links:
        target = fs.readlink(link)
        at = fs.locate(target) if target and target.startswith("/") else None
        if at is None or at.root != parent.root:
            continue
        parts = at.rel.split("/")
        if (
            parts[:depth] != (parent.rel.split("/") if parent.rel else [])
            or len(parts) <= depth
        ):
            continue
        directory = Loc(parent.root, "/".join(parts[: depth + 1]))
        if (
            directory != release.dest
            and versioned(parts[depth])
            and directory not in old
        ):
            old.append(directory)
    return old


def describe(recipe: Recipe, machine: Distro) -> str:
    """One line on what installing `recipe` takes, as `module show` prints it."""
    match recipe.kind:
        case "pkg":
            manager, packages = (
                ("pacman", recipe.arch) if machine == "arch" else ("dnf", recipe.fedora)
            )
            names = " ".join(p.name + (" (aur)" if p.aur else "") for p in packages)
            return f"pkg ({manager}): {names}"
        case "npm":
            dest = f" into {recipe.prefix}" if recipe.prefix is not None else ""
            return f"{recipe.manager}: {' '.join(recipe.packages)}{dest}"
        case "uv":
            python = f" (python {recipe.python})" if recipe.python else ""
            return f"uv tool: {' '.join(recipe.packages)}{python}"
        case "git":
            return f"git: {recipe.url} into {recipe.dest}"
        case "repo":
            return f"repo: {recipe.repo_url}"
        case _:
            if isinstance(recipe.version, str):
                latest = recipe.version
                origin = recipe.url or latest
            elif "manifest" in recipe.version:
                latest = origin = recipe.version["manifest"]
                return f"release: from {origin}, version from its manifest, verified by the manifest's sha512 (unsigned)"
            else:
                github = recipe.version["github"]
                latest = f"latest release of {github}"
                origin = recipe.url or f"github.com/{github}"
            if recipe.verify is None:
                check = "GitHub digest when published, else unverified"
            elif "manifest" in recipe.verify:
                key = recipe.verify["manifest"]["fingerprint"].upper()
                check = f"signed manifest, key {key}"
            else:
                check = "checksum file"
            return f"release: from {origin}, version from {latest}, verified by {check}"
