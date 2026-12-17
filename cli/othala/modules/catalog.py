"""Module manifests: discovery under `modules/<layer>/<name>/`, validation, distro filtering and requirement closure."""

import json
import logging
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from ..paths import Paths
from ..sysio.fsread import kind_of, listdir, show

_LOG = logging.getLogger(__name__)

Layer = Literal["system", "desktop", "tools"]
LAYERS: tuple[Layer, ...] = ("system", "desktop", "tools")
Distro = Literal["arch"]
_DISTROS = ("arch",)
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_HEX = frozenset("0123456789abcdefABCDEF")
_NAMES = ("version", "tag", "platform")
FLATHUB_URL = "https://dl.flathub.org/repo/flathub.flatpakrepo"

# Modules split or renamed in the config repo, with what replaces each; a
# module with no successor was removed.
RENAMED: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("agents", ("claude",)),
    ("agents-common", ("claude",)),
    ("opencode", ()),
    ("hyprland", ("plasma",)),
    ("shell", ()),
    ("pi", ("agents",)),
)


class ModuleError(Exception):
    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


@dataclass(frozen=True)
class PgpKey:
    url: str
    fingerprint: str


@dataclass(frozen=True)
class Package:
    name: str
    aur: bool = False
    pgp_keys: tuple[PgpKey, ...] = ()


@dataclass(frozen=True)
class Recipe:
    """One way a module puts software on the machine.

    `kind` is `pkg`, `npm`, `uv`, `flatpak`, `git` or `release`. Only the fields
    of that kind are set.
    """

    kind: str
    arch: tuple[Package, ...] = ()
    packages: tuple[str, ...] = ()
    prefix: str | None = None
    manager: str = "npm"
    python: str | None = None
    remote: str = ""
    remote_url: str | None = None
    url: str | None = None
    dest: str = ""
    links: tuple[tuple[str, str], ...] = ()
    version: str | Mapping[str, str] = ""
    asset: str | None = None
    platforms: tuple[tuple[str, str], ...] = ()
    verify: Mapping[str, Any] | None = None

    def applies(self, distro: Distro) -> bool:
        if self.kind == "pkg":
            return bool(self.arch)
        return True


@dataclass(frozen=True)
class SystemEnv:
    """A root-owned environment file under `/etc` generated from a module and its active options."""

    file: str
    env: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ModuleOption:
    """One selectable option on a module."""

    name: str
    label: str
    default: bool = False
    install: tuple[Recipe, ...] = ()
    service: str | None = None
    system_env: tuple[tuple[str, str], ...] = ()
    home: str | None = None


@dataclass(frozen=True)
class Module:
    name: str
    layer: Layer
    dir: str
    label: str
    description: str
    requires: tuple[str, ...] = ()
    install: tuple[Recipe, ...] = field(default=())
    service: str | None = None
    system_service: str | None = None
    system_env: SystemEnv | None = None
    options: tuple[ModuleOption, ...] = ()
    overlays: tuple[tuple[str, str], ...] = ()

    @property
    def home(self) -> str:
        """The directory linked into `$HOME`."""
        return os.path.join(self.dir, "home")

    def overlay_home(self, peer: str) -> str | None:
        """The `for/<peer>/home` directory of this module, if it has one."""
        for name, directory in self.overlays:
            if name == peer:
                return directory
        return None

    def option(self, name: str) -> ModuleOption | None:
        for opt in self.options:
            if opt.name == name:
                return opt
        return None

    def active_options(
        self, chosen: Sequence[str] | None = None
    ) -> tuple[ModuleOption, ...]:
        """The enabled options of this module, in manifest order."""
        if not self.options:
            return ()
        if chosen is None:
            return tuple(opt for opt in self.options if opt.default)
        selected = set(chosen)
        return tuple(opt for opt in self.options if opt.name in selected)

    def all_recipes(self, chosen: Sequence[str] | None = None) -> tuple[Recipe, ...]:
        """Base recipes followed by the recipes of active options."""
        extra = [r for opt in self.active_options(chosen) for r in opt.install]
        return (*self.install, *extra) if extra else self.install

    def packages(
        self, distro: Distro, chosen: Sequence[str] | None = None
    ) -> tuple[Package, ...]:
        """The packages of the first `pkg` recipe of the module and of each active option."""
        out: list[Package] = []
        for recipes in (
            self.install,
            *(opt.install for opt in self.active_options(chosen)),
        ):
            for recipe in recipes:
                if recipe.kind == "pkg" and recipe.arch:
                    out.extend(recipe.arch)
                    break
        return tuple(out)

    def user_services(self, chosen: Sequence[str] | None = None) -> tuple[str, ...]:
        """User systemd units declared by the module and its active options."""
        out: list[str] = []
        if self.service is not None:
            out.append(self.service)
        for opt in self.active_options(chosen):
            if opt.service is not None and opt.service not in out:
                out.append(opt.service)
        return tuple(out)

    def render_system_env(self, chosen: Sequence[str] | None = None) -> str | None:
        """Rendered contents of `/etc/<system_env.file>`, or `None` when not declared."""
        if self.system_env is None:
            return None
        merged = dict(self.system_env.env)
        for opt in self.active_options(chosen):
            merged.update(opt.system_env)
        header = (
            f"# Generated by othala system for module {self.name}. "
            "Do not edit: it is rewritten from local.toml."
        )
        lines = [
            header,
            *(f"{key}={merged[key]}" for key in sorted(merged)),
        ]
        return "\n".join(lines) + "\n"

    def runs_here(self, distro: Distro | None) -> bool:
        """Whether the module's layer runs here and a recipe, if any, applies."""
        return (
            distro is not None
            and layer_runs_here(self.layer, distro)
            and (not self.install or any(r.applies(distro) for r in self.install))
        )


def valid_name(name: str) -> bool:
    return _NAME.fullmatch(name) is not None and name.isascii()


def layer_runs_here(layer: Layer, distro: Distro | None) -> bool:
    """All layers run on Arch Linux."""
    return distro == "arch"


def distro(env: Mapping[str, str] = os.environ, etc: str = "/etc") -> Distro | None:
    """The distribution from `$OTHALA_OS_ID`, else `ID` in `/etc/os-release`."""
    ident = env.get("OTHALA_OS_ID") or _os_release_id(etc)
    return ident if ident in _DISTROS else None


def _os_release_id(etc: str) -> str | None:
    try:
        with open(os.path.join(etc, "os-release"), "rb") as file:
            text = file.read(64 * 1024).decode("utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if line.strip().startswith("ID=") and (
            value := line.strip()[3:].strip().strip("\"'")
        ):
            return value
    return None


# Strict reading of module.json. A mismatch raises _Bad; load() adds the file.


class _Bad(Exception):
    pass


class _Obj(dict[str, Any]):
    dups: list[str]


def _pairs(pairs: list[tuple[str, Any]]) -> _Obj:
    out = _Obj()
    out.dups = []
    for key, value in pairs:
        if key in out:
            out.dups.append(key)
        out[key] = value
    return out


def _constant(value: str) -> None:
    raise ValueError(f"{value} is not valid JSON")


def _struct(
    value: object, what: str, required: tuple[str, ...], optional: tuple[str, ...] = ()
) -> _Obj:
    if not isinstance(value, _Obj):
        raise _Bad(f"{what}: expected an object")
    if value.dups:
        raise _Bad(f"{what}: duplicate field `{value.dups[0]}`")
    for key in value:
        if key not in (*required, *optional):
            expected = ", ".join(f"`{k}`" for k in (*required, *optional))
            raise _Bad(f"{what}: unknown field `{key}`, expected one of {expected}")
    for key in required:
        if key not in value:
            raise _Bad(f"{what}: missing field `{key}`")
    return value


def _str(value: object, what: str) -> str:
    if not isinstance(value, str):
        raise _Bad(f"{what}: expected a string")
    return value


def _opt_str(value: object, what: str) -> str | None:
    return None if value is None else _str(value, what)


def _list(value: object, what: str) -> list[Any]:
    if not isinstance(value, list):
        raise _Bad(f"{what}: expected a sequence")
    return value


def _strs(value: object, what: str) -> tuple[str, ...]:
    return tuple(_str(v, what) for v in _list(value, what))


def _names(value: object, what: str) -> tuple[str, ...]:
    out = _strs(value, what)
    for name in out:
        _check_name(name, what)
    return out


def _check_name(name: str, kind: str) -> None:
    if not valid_name(name):
        raise _Bad(
            f"invalid {kind} name {name!r}: use lowercase letters, digits, '-' and '_', starting with a letter or digit"
        )


def _str_map(value: object, what: str) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, dict):
        raise _Bad(f"{what}: expected a map")
    return tuple(sorted((k, _str(v, what)) for k, v in value.items()))


def _parse_pgp_key(value: object) -> PgpKey:
    raw = _struct(value, "pgp key", ("url", "fingerprint"))
    url = _str(raw["url"], "url")
    fingerprint = _str(raw["fingerprint"], "fingerprint")
    _check_https("pgp key url", url)
    if not _is_hex(fingerprint, 40):
        raise _Bad(
            "pgp key fingerprint must be 40 hex digits, the key's full fingerprint"
        )
    return PgpKey(url, fingerprint.upper())


def _package(value: object) -> Package:
    if isinstance(value, str):
        return Package(value)
    if isinstance(value, dict):
        # Untagged in the Rust manifest: other keys beside these are ignored.
        name, aur = value.get("name"), value.get("aur")
        if isinstance(name, str) and isinstance(aur, bool):
            raw_keys = value.get("pgp_keys")
            pgp_keys: tuple[PgpKey, ...] = ()
            if raw_keys is not None:
                pgp_keys = tuple(_parse_pgp_key(k) for k in _list(raw_keys, "pgp_keys"))
                if pgp_keys and not aur:
                    raise _Bad(
                        f"package {name!r}: pgp_keys is only valid for AUR packages"
                    )
            return Package(name, aur, pgp_keys)
    raise _Bad("package: expected a name or {name, aur}")


def _packages(value: object) -> tuple[Package, ...]:
    return tuple(_package(v) for v in _list(value, "package list"))


def check_package(name: str) -> None:
    """Arch Linux package name rules (PKGBUILD)."""
    ok = name != "" and all(
        (c.isascii() and (c.islower() or c.isdigit()))
        or c in "@_+"
        or (i > 0 and c in "-.")
        for i, c in enumerate(name)
    )
    if not ok:
        raise _Bad(f"{name!r} is not a valid package name")


def _check_rel(rel: str) -> None:
    if rel == "":
        return
    if "\0" in rel:
        raise _Bad(f"{rel!r} contains NUL")
    if rel.startswith("/"):
        raise _Bad(f"{rel!r} is absolute; expected a path relative to its root")
    for part in rel.split("/"):
        if part == "":
            raise _Bad(f"{rel!r} has an empty component or a trailing '/'")
        if part in (".", ".."):
            raise _Bad(f"{rel!r} contains '.' or '..'")


def home_rel(what: str, template: str) -> str:
    """The path under `$HOME` a `~/...` template names."""
    if not template.startswith("~/"):
        raise _Bad(f"{what} must be under ~/, not {template}")
    rel = template[2:]
    try:
        _check_rel(rel)
    except _Bad as error:
        raise _Bad(f"{what} {template}: {error}") from error
    return rel


def _host(url: str) -> str:
    return (
        url.removeprefix("https://").split("/")[0] if url.startswith("https://") else ""
    )


def _https(what: str, url: str) -> None:
    if _host(url) == "":
        raise _Bad(f"{what}: {url} is not an https URL")


def _check_https(what: str, url: str) -> None:
    if _host(url) == "" or any(c.isspace() for c in url) or "'" in url:
        raise _Bad(f"{what} must be an https URL, not {url}")


def _check_npm(name: str) -> None:
    def segment(s: str) -> bool:
        return (
            s != ""
            and s[0] not in "-."
            and all(
                c.isascii() and (c.islower() or c.isdigit() or c in "-._") for c in s
            )
        )

    if name.startswith("@"):
        scope, slash, rest = name[1:].partition("/")
        ok = slash == "/" and segment(scope) and segment(rest)
    else:
        ok = segment(name)
    if not ok:
        raise _Bad(f"{name!r} is not an npm package name (no version, lowercase)")


def _placeholders(what: str, text: str, allowed: Sequence[str]) -> None:
    rest = text
    while (found := re.search(r"[{}]", rest)) is not None:
        tail = rest[found.start() :]
        if not tail.startswith("{") or "}" not in tail:
            raise _Bad(f"{what}: unbalanced brace in {text}")
        inner, _, rest = tail[1:].partition("}")
        if inner not in allowed:
            use = ", ".join(f"{{{n}}}" for n in allowed)
            raise _Bad(f"{what}: {{{inner}}} is not a placeholder here; use {use}")


def _fill(text: str) -> str:
    return (
        text.replace("{version}", "0.0.0")
        .replace("{tag}", "v0.0.0")
        .replace("{platform}", "p")
    )


def _is_hex(text: str, length: int) -> bool:
    return len(text) == length and all(c in _HEX for c in text)


def _is_repo(text: str) -> bool:
    owner, slash, repo = text.partition("/")
    return (
        slash == "/"
        and text.count("/") == 1
        and all(
            p != "" and all(c.isascii() and (c.isalnum() or c in "._-") for c in p)
            for p in (owner, repo)
        )
    )


def _parse_pkg(raw: _Obj) -> Recipe:
    arch = _packages(raw.get("arch", []))
    for package in arch:
        check_package(package.name)
    return Recipe("pkg", arch=arch)


def _parse_npm(raw: _Obj) -> Recipe:
    packages = _strs(raw["packages"], "packages")
    prefix = _opt_str(raw.get("prefix"), "prefix")
    manager = raw.get("manager", "npm")
    if manager not in ("npm", "pnpm"):
        raise _Bad(f"manager: unknown variant {manager!r}, expected `npm` or `pnpm`")
    if not packages:
        raise _Bad("npm recipe lists no packages")
    if prefix is not None:
        home_rel("prefix", prefix)
    for package in packages:
        _check_npm(package)
    return Recipe(
        "npm",
        packages=packages,
        prefix=prefix,
        manager=manager,
    )


def _check_uv(name: str) -> None:
    """A PyPI project name (PEP 508), without a version or extras."""
    if not (
        name
        and name[0].isalnum()
        and name[-1].isalnum()
        and all(c.isascii() and (c.isalnum() or c in "-._") for c in name)
    ):
        raise _Bad(f"uv package {name!r} is not a plain PyPI project name")


def _parse_uv(raw: _Obj) -> Recipe:
    packages = _strs(raw["packages"], "packages")
    python = _opt_str(raw.get("python"), "python")
    if not packages:
        raise _Bad("uv recipe lists no packages")
    for package in packages:
        _check_uv(package)
    if python is not None and not (
        python and all(c.isdigit() or c == "." for c in python)
    ):
        raise _Bad(f"python must be a version like 3.14, not {python!r}")
    return Recipe(
        "uv",
        packages=packages,
        python=python,
    )


def _check_flatpak_app(name: str) -> None:
    """A reverse-DNS Flatpak application ID such as app.eduroam.geteduroam."""
    parts = name.split(".")
    ok = len(parts) >= 3 and all(
        p != ""
        and not p.startswith("-")
        and all(c.isascii() and (c.isalnum() or c in "-_") for c in p)
        for p in parts
    )
    if not ok:
        raise _Bad(f"flatpak app {name!r} is not a valid application ID")


def _parse_flatpak(raw: _Obj) -> Recipe:
    packages = _strs(raw["packages"], "packages")
    if not packages:
        raise _Bad("flatpak recipe lists no packages")
    for package in packages:
        _check_flatpak_app(package)
    remote = _opt_str(raw.get("remote"), "remote")
    if remote is None:
        remote = "flathub"
    _check_name(remote, "flatpak remote")
    remote_url = _opt_str(raw.get("remote_url"), "remote_url")
    if remote_url is None:
        if remote == "flathub":
            remote_url = FLATHUB_URL
        else:
            raise _Bad(f"flatpak remote {remote!r} needs a remote_url")
    _check_https("flatpak remote_url", remote_url)
    return Recipe(
        "flatpak",
        packages=packages,
        remote=remote,
        remote_url=remote_url,
    )


def _parse_git(raw: _Obj) -> Recipe:
    url = _str(raw["url"], "url")
    dest = _str(raw["dest"], "dest")
    links = _str_map(raw.get("links", {}), "links")
    _check_https("git url", url)
    home_rel("dest", dest)
    for link, file in links:
        glob = link.endswith("/*")
        if glob != file.endswith("/*"):
            raise _Bad(f"link {link} -> {file}: a glob ends both sides in /*")
        bare_link, bare_file = (link[:-2], file[:-2]) if glob else (link, file)
        if "*" in bare_link or "*" in bare_file:
            raise _Bad(f"link {link} -> {file}: * only as a trailing /* on both sides")
        home_rel("link", bare_link)
        try:
            _check_rel(bare_file)
        except _Bad as error:
            raise _Bad(f"link {link} -> {file}: {error}") from error
    return Recipe("git", url=url, dest=dest, links=links)


def _parse_verify(value: object) -> Mapping[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, _Obj) or len(value) != 1 or value.dups:
        raise _Bad("verify: expected {manifest: {...}} or {checksums: url}")
    ((variant, body),) = value.items()
    if variant == "checksums":
        return {"checksums": _str(body, "checksums")}
    if variant == "manifest":
        fields = ("url", "signature", "key", "fingerprint", "checksum")
        check = _struct(body, "manifest", fields)
        return {"manifest": {k: _str(check[k], k) for k in fields}}
    raise _Bad(
        f"verify: unknown variant `{variant}`, expected `manifest` or `checksums`"
    )


def _parse_version(value: object) -> str | Mapping[str, str]:
    if isinstance(value, str):
        return value
    if isinstance(value, _Obj) and len(value) == 1 and not value.dups:
        (key,) = value
        if key in ("github", "manifest"):
            return {key: _str(value[key], key)}
    raise _Bad(
        "version: expected an https URL, {github: owner/repo} or {manifest: https URL}"
    )


def _parse_release(raw: _Obj) -> Recipe:
    recipe = Recipe(
        "release",
        version=_parse_version(raw["version"]),
        url=_opt_str(raw.get("url"), "url"),
        asset=_opt_str(raw.get("asset"), "asset"),
        platforms=_str_map(raw["platforms"], "platforms"),
        dest=_str(raw["dest"], "dest"),
        links=_str_map(raw["links"], "links"),
        verify=_parse_verify(raw.get("verify")),
    )
    _validate_release(recipe)
    return recipe


def _validate_release(recipe: Recipe) -> None:
    version = recipe.version
    if isinstance(version, str):
        _https("version", version)
    elif "manifest" in version:
        # The manifest names the version, the download and its sha512.
        _https("manifest", version["manifest"])
        _placeholders("manifest", version["manifest"], ("platform",))
        if recipe.url is not None or recipe.asset is not None:
            raise _Bad("a manifest version names the download; drop url and asset")
        if recipe.verify is not None:
            raise _Bad("a manifest version carries its own sha512; drop verify")
    elif not _is_repo(version["github"]):
        raise _Bad(f"github must be owner/repo, not {version['github']}")
    if isinstance(version, Mapping) and "manifest" in version:
        pass  # checked above: neither url nor asset
    elif recipe.url is not None and recipe.asset is None:
        _https("url", recipe.url)
        _placeholders("url", recipe.url, _NAMES)
    elif recipe.url is None and recipe.asset is not None:
        if isinstance(version, str):
            raise _Bad("asset needs a GitHub version; name the file with url")
        _placeholders("asset", recipe.asset, _NAMES)
    else:
        raise _Bad("release needs exactly one of url and asset")
    if not recipe.platforms or any(v == "" for _, v in recipe.platforms):
        raise _Bad("release platforms must map each machine architecture to a name")
    _placeholders("dest", recipe.dest, _NAMES)
    dest = home_rel("dest", _fill(recipe.dest))
    if "{version}" not in recipe.dest.rsplit("/", 1)[-1] or dest == "":
        raise _Bad(
            "dest must end in a name containing {version}, one directory per version"
        )
    if not recipe.links:
        raise _Bad("release links names no link")
    for link, target in recipe.links:
        _placeholders("link", link, _NAMES)
        home_rel("link", _fill(link))
        _placeholders("link target", target, (*_NAMES, "dir"))
        filled = _fill(target)
        rest = filled.removeprefix("{dir}") if filled.startswith("{dir}") else None
        if rest is None:
            raise _Bad(f"link target must start with {{dir}}, not {filled}")
        if rest != "":
            if not rest.startswith("/"):
                raise _Bad(f"link target: {filled} must be {{dir}} or {{dir}}/path")
            try:
                _check_rel(rest[1:])
            except _Bad as error:
                raise _Bad(f"link target {filled}: {error}") from error
    verify = recipe.verify
    if verify is None:
        return
    if "checksums" in verify:
        _https("checksums", verify["checksums"])
        _placeholders("checksums", verify["checksums"], _NAMES)
        return
    check = verify["manifest"]
    _https("manifest url", check["url"])
    _https("manifest signature", check["signature"])
    _https("manifest key", check["key"])
    for what in ("url", "signature", "checksum"):
        _placeholders(f"manifest {what}", check[what], _NAMES)
    if not _is_hex(check["fingerprint"], 40):
        raise _Bad(
            "manifest fingerprint must be 40 hex digits, the key's full fingerprint"
        )
    if check["checksum"] == "":
        raise _Bad("manifest checksum names no path")


_RECIPES = {
    "pkg": (_parse_pkg, (), ("arch",)),
    "npm": (_parse_npm, ("packages",), ("prefix", "manager")),
    "uv": (_parse_uv, ("packages",), ("python",)),
    "flatpak": (_parse_flatpak, ("packages",), ("remote", "remote_url")),
    "git": (_parse_git, ("url", "dest"), ("links",)),
    "release": (
        _parse_release,
        ("version", "platforms", "dest", "links"),
        ("url", "asset", "verify"),
    ),
}


def _recipe(value: object) -> Recipe:
    if not isinstance(value, _Obj):
        raise _Bad("recipe: expected an object")
    kind = value.get("kind")
    if not isinstance(kind, str) or kind not in _RECIPES:
        raise _Bad(
            f"recipe: unknown or missing kind {kind!r}, expected one of {', '.join(_RECIPES)}"
        )
    parse, required, optional = _RECIPES[kind]
    return parse(_struct(value, f"{kind} recipe", ("kind", *required), optional))


def _check_unit(name: str, what: str) -> str:
    if (
        not name
        or name.startswith("-")
        or "\0" in name
        or any(c.isspace() for c in name)
    ):
        raise _Bad(f"{what}: {name!r} is not a valid systemd unit name")
    return name


def _parse_env_map(value: object, what: str) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, dict):
        raise _Bad(f"{what}: expected a map")
    if isinstance(value, _Obj) and value.dups:
        raise _Bad(f"{what}: duplicate key `{value.dups[0]}`")
    items: list[tuple[str, str]] = []
    for key, raw in value.items():
        if not (isinstance(key, str) and key.isascii() and _ENV_NAME.fullmatch(key)):
            raise _Bad(f"{what}: invalid environment variable name {key!r}")
        text = _str(raw, f"{what}.{key}")
        if "\n" in text or "\r" in text or "\0" in text:
            raise _Bad(
                f"{what}.{key}: environment value cannot contain newlines or NUL"
            )
        items.append((key, text))
    return tuple(sorted(items))


def _parse_system_env(value: object) -> SystemEnv | None:
    if value is None:
        return None
    raw = _struct(value, "system_env", ("file",), ("env",))
    rel = _str(raw["file"], "system_env.file")
    if not rel:
        raise _Bad("system_env.file cannot be empty")
    _check_rel(rel)
    env = _parse_env_map(raw.get("env", {}), "system_env.env")
    return SystemEnv(rel, env)


def _parse_options(value: object, *, has_system_env: bool) -> tuple[ModuleOption, ...]:
    if value is None:
        return ()
    if not isinstance(value, _Obj):
        raise _Bad("options: expected an object")
    if value.dups:
        raise _Bad(f"options: duplicate option `{value.dups[0]}`")
    out: list[ModuleOption] = []
    for name, raw in value.items():
        _check_name(name, "option")
        spec = _struct(
            raw,
            f"option {name}",
            ("label",),
            ("default", "install", "service", "system_env"),
        )
        default = spec.get("default", False)
        if not isinstance(default, bool):
            raise _Bad(f"option {name}.default: expected a boolean")
        install = tuple(
            _recipe(r) for r in _list(spec.get("install", []), f"option {name}.install")
        )
        service = _opt_str(spec.get("service"), f"option {name}.service")
        if service is not None:
            _check_unit(service, f"option {name}.service")
        system_env = _parse_env_map(
            spec.get("system_env", {}), f"option {name}.system_env"
        )
        if system_env and not has_system_env:
            raise _Bad(
                f"option {name}: system_env requires a module-level system_env file"
            )
        out.append(
            ModuleOption(
                name=name,
                label=_str(spec["label"], f"option {name}.label"),
                default=default,
                install=install,
                service=service,
                system_env=system_env,
            )
        )
    return tuple(out)


def _manifest(text: str, name: str, layer: Layer, directory: str) -> Module:
    try:
        doc = json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant)
    except ValueError as error:
        raise _Bad(str(error)) from error
    raw = _struct(
        doc,
        "manifest",
        ("label", "description"),
        ("requires", "install", "service", "system_service", "system_env", "options"),
    )
    service = _opt_str(raw.get("service"), "service")
    if service is not None:
        _check_unit(service, "service")
    system_service = _opt_str(raw.get("system_service"), "system_service")
    if system_service is not None:
        _check_unit(system_service, "system_service")
    system_env = _parse_system_env(raw.get("system_env"))
    options = _parse_options(raw.get("options"), has_system_env=system_env is not None)
    return Module(
        name=name,
        layer=layer,
        dir=directory,
        label=_str(raw["label"], "label"),
        description=_str(raw["description"], "description"),
        requires=_names(raw.get("requires", []), "module"),
        install=tuple(_recipe(r) for r in _list(raw.get("install", []), "install")),
        service=service,
        system_service=system_service,
        system_env=system_env,
        options=options,
    )


def _discover_option_homes(paths: Paths, module: Module) -> tuple[ModuleOption, ...]:
    """Find `options/<opt>/home` directories inside `module.dir`."""
    base = os.path.join(module.dir, "options")
    if kind_of(base) != "dir":
        return module.options
    declared = {opt.name for opt in module.options}
    homes: dict[str, str] = {}
    for opt_name in sorted(listdir(base)):
        opt_dir = os.path.join(base, opt_name)
        if kind_of(opt_dir) != "dir":
            continue
        if opt_name not in declared:
            raise ModuleError(
                f"{show(opt_dir, paths.home)}: option {opt_name!r} is not declared in {module.name}'s manifest"
            )
        home = os.path.join(opt_dir, "home")
        if kind_of(home) == "dir":
            homes[opt_name] = home
    if not homes:
        return module.options
    return tuple(
        ModuleOption(
            name=opt.name,
            label=opt.label,
            default=opt.default,
            install=opt.install,
            service=opt.service,
            system_env=opt.system_env,
            home=homes.get(opt.name),
        )
        for opt in module.options
    )


def _discover_overlays(
    paths: Paths, name: str, directory: str
) -> tuple[tuple[str, str], ...]:
    """Find `for/<peer>/home` directories inside `directory`."""
    base = os.path.join(directory, "for")
    if kind_of(base) != "dir":
        return ()
    found: list[tuple[str, str]] = []
    for peer in sorted(listdir(base)):
        peer_dir = os.path.join(base, peer)
        if kind_of(peer_dir) != "dir":
            continue
        if not valid_name(peer):
            raise ModuleError(
                f"{show(peer_dir, paths.home)}: invalid overlay peer name {peer!r}"
            )
        if peer == name:
            raise ModuleError(
                f"{show(peer_dir, paths.home)}: a module cannot have a conditional overlay for itself"
            )
        home = os.path.join(peer_dir, "home")
        if kind_of(home) == "dir":
            found.append((peer, home))
    return tuple(found)


def _load(paths: Paths, name: str, layer: Layer, directory: str) -> Module:
    file = os.path.join(directory, "module.json")
    shown = show(file, paths.home)
    try:
        with open(file, "rb") as handle:
            text = handle.read().decode("utf-8")
    except FileNotFoundError:
        raise ModuleError(f"{shown} is missing") from None
    except UnicodeDecodeError as error:
        raise ModuleError(f"decoding UTF-8 in {shown}: {error.reason}") from error
    try:
        module = _manifest(text, name, layer, directory)
    except _Bad as error:
        raise ModuleError(f"{shown} is not a module manifest: {error}") from error
    overlays = _discover_overlays(paths, name, directory)
    options = _discover_option_homes(paths, module)
    return Module(
        name=module.name,
        layer=module.layer,
        dir=module.dir,
        label=module.label,
        description=module.description,
        requires=module.requires,
        install=module.install,
        service=module.service,
        system_service=module.system_service,
        system_env=module.system_env,
        options=options,
        overlays=overlays,
    )


def load_all(paths: Paths) -> list[Module]:
    """Every module under `<root>/modules`, sorted by name."""
    root = os.path.join(paths.root, "modules")
    out: list[Module] = []
    for layer_name in listdir(root):
        layer_dir = os.path.join(root, layer_name)
        if kind_of(layer_dir) != "dir":
            continue
        if layer_name not in LAYERS:
            raise ModuleError(
                f"{show(layer_dir, paths.home)} is not a module layer",
                f"layers: {' '.join(LAYERS)}",
            )
        layer = layer_name
        for name in listdir(layer_dir):
            module_dir = os.path.join(layer_dir, name)
            if kind_of(os.path.join(module_dir, "module.json")) is None:
                continue
            if not valid_name(name):
                raise ModuleError(
                    f"{show(module_dir, paths.home)}: invalid module name {name!r}: use lowercase "
                    "letters, digits, '-' and '_', starting with a letter or digit"
                )
            if (previous := next((m for m in out if m.name == name), None)) is not None:
                raise ModuleError(
                    f"module {name} is in both {show(previous.dir, paths.home)} "
                    f"and {show(module_dir, paths.home)}"
                )
            out.append(_load(paths, name, layer, module_dir))
    out.sort(key=lambda m: m.name)
    known = {m.name for m in out}
    env_owners: dict[str, str] = {}
    for module in out:
        if module.system_env is not None:
            owner = env_owners.get(module.system_env.file)
            if owner is not None:
                raise ModuleError(
                    f"both {owner} and {module.name} declare system_env /etc/{module.system_env.file}"
                )
            env_owners[module.system_env.file] = module.name
        for peer, overlay_home in module.overlays:
            if peer not in known:
                raise ModuleError(
                    f"{show(overlay_home, paths.home)}: overlay peer {peer!r} is not a known module",
                    f"modules: {' '.join(m.name for m in out)}",
                )
            if peer in module.requires:
                raise ModuleError(
                    f"{show(overlay_home, paths.home)}: {module.name} already requires {peer}; put files in home/ instead"
                )
    return out


def find(modules: Sequence[Module], name: str) -> Module:
    for module in modules:
        if module.name == name:
            return module
    known = " ".join(m.name for m in modules)
    raise ModuleError(f"no module named {name}", f"modules: {known}")


def closure(modules: Sequence[Module], names: Sequence[str]) -> list[str]:
    """`names` and everything they require, each module after its requirements."""
    done: list[str] = []

    def visit(name: str, stack: list[str]) -> None:
        if name in done:
            return
        if name in stack:
            cycle = " -> ".join([*stack[stack.index(name) :], name])
            raise ModuleError(f"modules require each other in a cycle: {cycle}")
        module = find(modules, name)
        stack.append(name)
        for required in module.requires:
            visit(required, stack)
        stack.pop()
        done.append(name)

    for name in names:
        visit(name, [])
    return done


def renamed(modules: Sequence[Module], names: Sequence[str]) -> list[str]:
    """`names` with each renamed module the checkout lacks replaced by its successors that exist."""
    present = {m.name for m in modules}
    out: list[str] = []
    for name in names:
        successors = next(
            (new for old, new in RENAMED if old == name and name not in present), None
        )
        mapped = (
            [name] if successors is None else [s for s in successors if s in present]
        )
        out.extend(m for m in mapped if m not in out)
    return out


def enabled(
    modules: Sequence[Module], machine: Distro | None, listed: Sequence[str] | None
) -> list[str]:
    """The modules this machine uses, with what they require.

    `listed` is `[modules] enabled` of local.toml when it has the list: renamed
    modules are mapped and a name the checkout lacks is skipped with a
    warning. Without it, every module that runs here.
    """
    if listed is None:
        names = [m.name for m in modules if m.runs_here(machine)]
    else:
        present = {m.name for m in modules}
        names = renamed(modules, listed)
        for name in names:
            if name not in present:
                _LOG.warning(
                    "skipping module %s: the checkout has no such module", name
                )
        names = [n for n in names if n in present]
    return closure(modules, names)
