"""`module add` and `rm` running every install recipe, with stubs for every program and a fake network.

Nothing here reaches the machine: HOME and the XDG directories are temporary,
`PATH` holds only the stubs of tests/stubs.py, and downloads are served from
memory by replacing `othala._net._open`.
"""

import contextlib
import gzip
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import cast
from unittest import mock

import _guard  # noqa: F401  (fails fast on a real HOME or real tools)
import stubs

from othala import _net, cli
from othala import _txn_pkg as txn_pkg
from othala import txn as txn_module
from othala.paths import Paths

RUST_BIN = os.environ.get("OTHALA_RUST_BIN")
TOOLS = Path(__file__).resolve().parents[1]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tar_gz(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for name, body in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(body), 0o755
            archive.addfile(info, io.BytesIO(body))
    return out.getvalue()


def zipped(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    return out.getvalue()


class Machine(unittest.TestCase):
    """A temporary machine: home, checkout, stubs and a fake network."""

    os_id = "arch"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "home"
        self.repo = self.root / "repo"
        self.local = self.home / ".config/othala/local.toml"
        self.local.parent.mkdir(parents=True)
        self.local.write_text("[modules]\nenabled = []\n")
        self.stubs = stubs.install(self.root / "stubs")
        self.env = {
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_STATE_HOME": str(self.home / ".local/state"),
            "XDG_DATA_HOME": str(self.home / ".local/share"),
            "XDG_CACHE_HOME": str(self.home / ".cache"),
            "OTHALA_ROOT": str(self.repo),
            "OTHALA_OS_ID": self.os_id,
            "PATH": str(self.stubs.bin),
            "NO_COLOR": "1",
            "LC_ALL": "C",
            "CI": "1",
        }
        self.urls: dict[str, bytes] = {}
        self.fetched: list[str] = []
        self.etc = self.root / "etc"
        (self.etc / "yum.repos.d").mkdir(parents=True)

    def module(self, name, *, layer="tools", **fields):
        directory = self.repo / "modules" / layer / name
        directory.mkdir(parents=True)
        (directory / "module.json").write_text(
            json.dumps({"label": name.title(), "description": "example", **fields})
        )
        return directory

    def _open(self, url, _timeout):
        self.fetched.append(url)
        if url not in self.urls:
            raise _net.NetError(f"fetching {url}: 404 Not Found")
        return io.BytesIO(self.urls[url])

    def run_cli(self, *args, code=0):
        """`othala <args>` in this process, with the machine's environment and network."""
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, self.env, clear=True),
            mock.patch.object(_net, "_open", self._open),
            mock.patch.object(txn_pkg, "ETC", str(self.etc)),
            contextlib.redirect_stderr(err),
        ):
            got = cli.main(list(args))
        self.assertEqual(got, code, err.getvalue())
        return (
            err.getvalue()
            .replace(str(self.home), "~")
            .replace(str(self.stubs.bin), "<bin>")
        )

    def journals(self):
        paths = Paths.from_env(self.env)
        return txn_module.JournalStore(paths.state, home=paths.home).all()

    def kinds(self, journal):
        return [e["op"]["op"] for e in journal["entries"]]

    def tree(self):
        return sorted(
            str(p.relative_to(self.home))
            for p in self.home.rglob("*")
            if str(p.relative_to(self.home)) != ".local"
            and not str(p.relative_to(self.home)).startswith(".local/state")
        )


class Packages(Machine):
    def test_add_installs_what_is_missing_then_a_second_add_is_a_no_op(self):
        self.module("editor", install=[{"kind": "pkg", "arch": ["vim", "git"]}])
        self.stubs.have("git")
        err = self.run_cli("module", "add", "editor")
        self.assertIn(
            "info: modules: editor\ninfo: installing 1 package(s) from the repositories\n",
            err,
        )
        self.assertIn("ok: install 1 package with pacman: vim\n", err)
        self.assertRegex(
            err,
            r"info: module: 2 ok, 0 skipped, 0 failed \(txn \d{8}-\d{6}-[0-9a-f]{4}\)\n",
        )
        self.assertIn("sudo -- <bin>/pacman -S --needed vim", self.stubs.calls())
        self.assertEqual(
            self.kinds(self.journals()[0]), ["write_file", "package_install"]
        )
        before = len(self.stubs.calls())
        again = self.run_cli("module", "add", "editor")
        self.assertEqual(again, "info: editor is already enabled\n")
        self.assertEqual(len(self.stubs.calls()), before)
        self.run_cli("module", "rm", "editor")
        self.assertIn("enabled = []", self.local.read_text())
        self.assertEqual(self.stubs.installed(), ["git", "vim"])

    def test_the_aur_goes_through_a_helper_and_without_one_stays_missing(self):
        self.module(
            "tool", install=[{"kind": "pkg", "arch": ["a", {"name": "b", "aur": True}]}]
        )
        err = self.run_cli("module", "add", "tool")
        self.assertIn("installing 1 package(s) with paru\n", err)
        self.assertIn("paru -S --needed b", self.stubs.calls())
        self.assertNotIn("sudo -- <bin>/paru", " ".join(self.stubs.calls()))
        self.run_cli("module", "rm", "tool")
        for helper in ("paru", "yay"):
            (self.stubs.bin / helper).unlink()
        self.stubs.state.joinpath("pacman.installed").unlink()
        err = self.run_cli("module", "add", "tool")
        self.assertIn(
            "warn: no AUR helper found; b stay missing (install.sh installs paru)\n",
            err,
        )

    def test_extras_ride_along_and_noconfirm_comes_from_yes(self):
        self.module("tool", install=[{"kind": "pkg", "arch": ["a"]}])
        self.local.write_text('[modules]\nenabled = []\n[packages]\nextra = ["btop"]\n')
        self.run_cli("--yes", "module", "add", "tool")
        self.assertIn("paru -S --needed --noconfirm btop", self.stubs.calls())
        self.assertIn(
            "sudo -- <bin>/pacman -S --needed --noconfirm a", self.stubs.calls()
        )

    @unittest.skipUnless(os.environ.get("OTHALA_OS_ID") is None, "needs a free OS id")
    def test_fedora_asks_rpm_and_installs_with_dnf_never_the_aur(self):
        self.env["OTHALA_OS_ID"] = "fedora"
        self.module(
            "tool", install=[{"kind": "pkg", "arch": ["a"], "fedora": ["vim", "git"]}]
        )
        self.stubs.have("git", manager="rpm")
        err = self.run_cli("module", "add", "tool")
        self.assertIn("installing 1 package(s) with dnf\n", err)
        self.assertIn("sudo -- <bin>/dnf install vim", self.stubs.calls())
        self.assertEqual(self.stubs.installed("rpm"), ["git", "vim"])

    def test_a_missing_package_tool_blocks_everything(self):
        self.module("tool", install=[{"kind": "pkg", "arch": ["a"]}])
        (self.stubs.bin / "sudo").unlink()
        err = self.run_cli("module", "add", "tool", code=1)
        self.assertIn("this needs root, and sudo is not installed", err)
        self.assertEqual(self.local.read_text(), "[modules]\nenabled = []\n")
        self.assertEqual(self.journals()[0]["status"], "rolled-back")


class Recipes(Machine):
    def test_npm_pnpm_and_a_clone_run_between_guards_and_a_repeat_skips_them(self):
        self.module(
            "tools",
            install=[
                {"kind": "npm", "packages": ["pi"], "prefix": "~/.local/share/pi"},
                {
                    "kind": "npm",
                    "manager": "pnpm",
                    "packages": ["web"],
                    "prefix": "~/.local/share/oc",
                },
                {"kind": "git", "url": "https://h/z.git", "dest": "~/.local/share/z"},
            ],
        )
        err = self.run_cli("module", "add", "tools")
        self.assertIn("ok: guard the shell rc files\n", err)
        self.assertIn("ok: install with npm into ~/.local/share/pi: pi\n", err)
        self.assertIn("ok: install with pnpm into ~/.local/share/oc: web\n", err)
        self.assertIn("ok: clone https://h/z.git into ~/.local/share/z\n", err)
        self.assertTrue((self.home / ".local/share/pi/lib/node_modules/pi").is_dir())
        self.assertTrue((self.home / ".local/share/oc/node_modules/web").is_dir())
        self.assertEqual(
            self.kinds(self.journals()[0]),
            [
                "write_file",
                "guard_files",
                "npm_install",
                "npm_install",
                "clone_into",
                "guard_files",
            ],
        )
        self.run_cli("module", "rm", "tools")
        self.local.write_text("[modules]\nenabled = []\n")
        before = len(self.stubs.calls())
        err = self.run_cli("-v", "module", "add", "tools")
        self.assertIn("module: 3 ok, 3 skipped, 0 failed", err)
        self.assertEqual(
            [c for c in self.stubs.calls()[before:] if c.startswith(("npm", "pnpm"))],
            [],
        )
        self.assertEqual(sum("clone" in c for c in self.stubs.calls()), 1)

    def test_a_clone_shared_by_two_modules_is_made_once_and_two_urls_clash(self):
        git = lambda url: [{"kind": "git", "url": url, "dest": "~/z"}]
        self.module("a", install=git("https://h/z.git"))
        self.module("b", requires=["a"], install=git("https://h/z.git"))
        self.run_cli("module", "add", "b")
        self.assertEqual(sum("clone" in c for c in self.stubs.calls()), 1)
        shared = lambda url: [{"kind": "git", "url": url, "dest": "~/y"}]
        self.module("c", install=shared("https://h/other.git"))
        self.module("d", requires=["c"], install=shared("https://h/z.git"))
        err = self.run_cli("module", "add", "d", code=1)
        self.assertIn(
            "~/y is cloned from both https://h/other.git and https://h/z.git", err
        )

    def test_blocked_prechecks_name_every_op_and_change_nothing(self):
        self.module(
            "tools",
            install=[
                {"kind": "npm", "packages": ["pi"]},
                {"kind": "git", "url": "https://h/z.git", "dest": "~/z"},
            ],
        )
        (self.stubs.bin / "npm").unlink()
        (self.home / "z").mkdir()
        (self.home / "z/other").write_text("x")
        err = self.run_cli("module", "add", "tools", code=1)
        self.assertIn(
            "error: install with npm into ~/.local: pi: npm is missing\n", err
        )
        self.assertIn("is not a clone of https://h/z.git\n", err)
        self.assertIn("(and 1 more); nothing was changed\n", err)
        self.assertIn(
            "hint: install it (nodejs-npm on Fedora, npm on Arch) and run again\n", err
        )
        self.assertEqual(self.journals(), [])

    def test_an_installer_that_edits_a_linked_rc_file_is_put_back(self):
        directory = self.module("shell", install=[{"kind": "npm", "packages": ["pi"]}])
        rc = directory / "home/.zshrc"
        rc.parent.mkdir(parents=True)
        rc.write_text("export A=1\n")
        self.stubs.replace(
            "npm",
            f'echo "curl | sh" >> "{self.home}/.zshrc"; mkdir -p "{self.home}/.local/lib/node_modules/pi"\n',
        )
        err = self.run_cli("module", "add", "shell")
        self.assertEqual(rc.read_text(), "export A=1\n")
        self.assertIn("warn: an installer added to ~/.zshrc: curl | sh\n", err)
        self.assertIn("ok: put the shell rc files back (1 restored)\n", err)

    def test_a_failing_install_reverts_everything_it_can_and_says_so(self):
        self.module(
            "tools",
            install=[
                {"kind": "pkg", "arch": ["a"]},
                {"kind": "git", "url": "https://h/z.git", "dest": "~/.local/share/z"},
                {"kind": "npm", "packages": ["pi"]},
            ],
        )
        self.stubs.replace("npm", "echo boom >&2; exit 1\n")
        err = self.run_cli("module", "add", "tools", code=1)
        self.assertIn("error: install with npm into ~/.local: pi: ", err)
        self.assertIn("pi failed with status 1\n", err)
        self.assertIn(
            "warn: install with npm into ~/.local: pi: not undone by othala; use the snapper pre/post pair\n",
            err,
        )
        self.assertIn(
            "info: reverted: clone https://h/z.git into ~/.local/share/z\n", err
        )
        self.assertIn(
            "warn: install 1 package with pacman: a: not undone by othala", err
        )
        self.assertIn("info: module: 4 ok, 0 skipped, 1 failed (txn ", err)
        self.assertIn("error: module failed, changes reverted: install with npm", err)
        self.assertFalse((self.home / ".local/share/z").exists())
        self.assertEqual(self.local.read_text(), "[modules]\nenabled = []\n")
        journal = self.journals()[0]
        self.assertEqual(journal["status"], "rolled-back")
        self.assertEqual(txn_module.counts(journal), (0, 0, 1))

    def test_dry_run_plans_and_installs_nothing(self):
        self.module(
            "tools",
            install=[
                {"kind": "pkg", "arch": ["a"]},
                {"kind": "npm", "packages": ["pi"]},
            ],
        )
        err = self.run_cli("module", "add", "tools", "--dry-run")
        self.assertIn("plan: install 1 package with pacman: a\n", err)
        self.assertIn("plan: install with npm into ~/.local: pi\n", err)
        self.assertIn("info: module: 5 to change, 0 already done (dry run)\n", err)
        self.assertEqual(self.journals(), [])
        self.assertFalse(any("-S" in c for c in self.stubs.calls()))

    def test_a_repo_recipe_needs_approval_and_skips_what_is_configured(self):
        self.env["OTHALA_OS_ID"] = "fedora"
        repo = b"[wolf]\nname=Wolf\nbaseurl=https://repo.test/rpm/\ngpgkey=https://repo.test/key\n"
        self.urls["https://repo.test/w.repo"] = repo
        self.module(
            "wolf", install=[{"kind": "repo", "fedora": "https://repo.test/w.repo"}]
        )
        err = self.run_cli("module", "add", "wolf", code=1)
        self.assertIn("info: wolf: repository file https://repo.test/w.repo\n", err)
        self.assertIn(
            "info:   [wolf] baseurl https://repo.test/rpm, gpgkey https://repo.test/key\n",
            err,
        )
        self.assertIn(
            "error: wolf: the repository https://repo.test/w.repo was not approved\n",
            err,
        )
        self.assertIn("hint: pass --yes to add it\n", err)
        (self.etc / "yum.repos.d/other.repo").write_text(
            "[wolf]\nbaseurl=https://elsewhere\n"
        )
        err = self.run_cli("module", "add", "wolf")
        self.assertIn(
            "repository from https://repo.test/w.repo is already configured (other.repo has [wolf])",
            err,
        )
        self.assertNotIn(
            "add_repo", [k for j in self.journals() for k in self.kinds(j)]
        )

    def test_a_repo_with_yes_runs_dnf_and_is_checked_afterwards(self):
        self.env["OTHALA_OS_ID"] = "fedora"
        self.urls["https://repo.test/w.repo"] = (
            b"[wolf]\nbaseurl=https://repo.test/rpm\n"
        )
        self.module(
            "wolf", install=[{"kind": "repo", "fedora": "https://repo.test/w.repo"}]
        )
        err = self.run_cli("--yes", "module", "add", "wolf", code=1)
        self.assertIn(
            "sudo -- <bin>/dnf config-manager addrepo --from-repofile=https://repo.test/w.repo",
            self.stubs.calls(),
        )
        self.assertIn(
            "no repository from https://repo.test/w.repo is configured after dnf config-manager addrepo",
            err,
        )


class Other(Machine):
    def test_ops_other_commands_wrote_roll_back_with_the_snapper_warning(self):
        entries = [
            {
                "op": op,
                "what": f"did {op['op']}",
                "status": "applied",
                "undo": {"undo": "nothing"},
            }
            for op in (
                {
                    "op": "system_upgrade",
                    "tool": {"tool": "pacman"},
                    "noconfirm": False,
                },
                {
                    "op": "npm_update",
                    "packages": ["pi"],
                    "prefix": None,
                    "manager": "npm",
                },
                {"op": "pull_in", "dest": {"root": "home", "rel": "z"}},
                {
                    "op": "exec",
                    "what": "x",
                    "argv": {"program": "true", "args": []},
                    "visible": False,
                    "tty": False,
                },
            )
        ]
        paths = Paths.from_env(self.env)
        store = txn_module.JournalStore(paths.state, home=paths.home)
        journal = txn_module.new_journal(
            "update",
            "othala update",
            cast("list[txn_module.Entry]", entries),
        )
        store.save(journal, new=True)
        err = self.run_cli("-y", "txn", "rollback", journal["id"])
        for kind in ("system_upgrade", "npm_update", "pull_in"):
            self.assertIn(
                f"warn: did {kind}: not undone by othala; use the snapper pre/post pair\n",
                err,
            )
        self.assertNotIn("did exec", err)
        self.assertEqual(store.load(journal["id"])["status"], "rolled-back")


class Releases(Machine):
    VERSION = "1.2.3"

    def serve(self, asset: str, body: bytes, *, digest=True, repo="o/t"):
        listing = {
            "tag_name": f"v{self.VERSION}",
            "assets": [
                {
                    "name": asset,
                    "browser_download_url": f"https://dl.test/{asset}",
                    **({"digest": f"sha256:{sha(body)}"} if digest else {}),
                }
            ],
        }
        self.urls[f"https://api.github.com/repos/{repo}/releases/latest"] = json.dumps(
            listing
        ).encode()
        self.urls[f"https://dl.test/{asset}"] = body

    def release(self, **fields):
        recipe = {
            "kind": "release",
            "version": {"github": "o/t"},
            "asset": "t-{version}",
            "platforms": {os.uname().machine: "x"},
            "dest": "~/.local/share/t/{version}",
            "links": {"~/.local/bin/t": "{dir}"},
        }
        return self.module("rel", install=[recipe | fields])

    def test_a_plain_binary_is_downloaded_checked_linked_and_rolled_back(self):
        body = b"#!/bin/sh\necho t\n"
        self.serve("t-1.2.3", body)
        self.release()
        err = self.run_cli("module", "add", "rel")
        self.assertIn(
            "info: rel: x 1.2.3 from dl.test, verified by GitHub digest\n", err
        )
        self.assertIn(f"info: rel: t-1.2.3 has sha256 {sha(body)}\n", err)
        self.assertIn(
            f"ok: download rel 1.2.3 to ~/.local/share/t/1.2.3 (sha256 {sha(body)} verified)\n",
            err,
        )
        binary = self.home / ".local/share/t/1.2.3"
        self.assertEqual(binary.read_bytes(), body)
        self.assertEqual(binary.stat().st_mode & 0o777, 0o755)
        self.assertEqual(os.readlink(self.home / ".local/bin/t"), str(binary))
        journal = self.journals()[0]
        self.assertEqual(
            self.kinds(journal),
            ["write_file", "guard_files", "release_fetch", "symlink", "guard_files"],
        )
        self.assertEqual(
            journal["entries"][2]["op"],
            {
                "op": "release_fetch",
                "name": "rel",
                "version": "1.2.3",
                "url": "https://dl.test/t-1.2.3",
                "dest": {"root": "home", "rel": ".local/share/t/1.2.3"},
                "sha256": sha(body),
                "format": None,
                "gunzip": False,
                "needs": [],
            },
        )
        self.assertEqual(
            self.run_cli("module", "add", "rel"), "info: rel is already enabled\n"
        )
        self.run_cli("-y", "txn", "rollback", journal["id"])
        self.assertEqual(
            [
                p
                for p in self.tree()
                if "t" in p.split("/")[-1] and p.endswith(("t", "1.2.3"))
            ],
            [],
        )
        self.assertFalse((self.home / ".local/share/t").exists())

    def test_a_newer_version_replaces_the_one_the_links_pointed_at(self):
        self.serve("t-1.2.3", b"old")
        self.release()
        self.run_cli("module", "add", "rel")
        self.run_cli("module", "rm", "rel")
        self.VERSION = "1.3.0"
        self.serve("t-1.3.0", b"new")
        err = self.run_cli("module", "add", "rel")
        self.assertIn("ok: remove the previous version ~/.local/share/t/1.2.3\n", err)
        self.assertFalse((self.home / ".local/share/t/1.2.3").exists())
        self.assertEqual((self.home / ".local/bin/t").read_bytes(), b"new")
        newest = self.journals()[-1]
        self.assertEqual(self.kinds(newest)[-2:], ["release_prune", "guard_files"])
        self.run_cli("-y", "txn", "rollback", newest["id"])
        self.assertEqual((self.home / ".local/share/t/1.2.3").read_bytes(), b"old")
        self.assertFalse((self.home / ".local/share/t/1.3.0").exists())

    def test_an_archive_unpacks_into_the_version_directory_and_links_into_it(self):
        body = tar_gz({"t/bin/tool": b"x", "t/lib/data": b"d"})
        self.serve("t-1.2.3.tar.gz", body)
        self.release(
            asset="t-{version}.tar.gz", links={"~/.local/bin/tool": "{dir}/t/bin/tool"}
        )
        self.run_cli("module", "add", "rel")
        self.assertEqual((self.home / ".local/bin/tool").read_bytes(), b"x")
        self.assertEqual(
            (self.home / ".local/share/t/1.2.3/t/lib/data").read_bytes(), b"d"
        )
        self.assertEqual(
            list((self.home / ".local/share/t").iterdir()),
            [self.home / ".local/share/t/1.2.3"],
        )

    def test_zip_and_gz_assets(self):
        self.serve("t-1.2.3.zip", zipped({"bin/tool": b"z"}))
        self.release(
            asset="t-{version}.zip", links={"~/.local/bin/tool": "{dir}/bin/tool"}
        )
        self.run_cli("module", "add", "rel")
        self.assertEqual((self.home / ".local/bin/tool").read_bytes(), b"z")
        self.run_cli("module", "rm", "rel")
        gz = gzip.compress(b"binary")
        self.serve("t-1.2.3.gz", gz)
        shutil.rmtree(self.repo / "modules/tools/rel")
        self.release(asset="t-{version}.gz", dest="~/.local/share/g/g-{version}")
        self.local.write_text("[modules]\nenabled = []\n")
        self.run_cli("module", "add", "rel")
        self.assertEqual((self.home / ".local/share/g/g-1.2.3").read_bytes(), b"binary")

    def test_an_archive_that_climbs_out_or_lacks_a_linked_file_is_refused_and_reverted(
        self,
    ):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz") as archive:
            info = tarfile.TarInfo("../escape")
            info.size = 1
            archive.addfile(info, io.BytesIO(b"x"))
        self.serve("t-1.2.3.tar.gz", out.getvalue())
        self.release(
            asset="t-{version}.tar.gz", links={"~/.local/bin/tool": "{dir}/bin/tool"}
        )
        err = self.run_cli("module", "add", "rel", code=1)
        self.assertIn("climbs out with ..", err)
        self.assertFalse((self.home / ".local/share/t").exists())
        self.assertFalse((self.home / ".local/escape").exists())
        self.serve("t-1.2.3.tar.gz", tar_gz({"other": b"x"}))
        err = self.run_cli("module", "add", "rel", code=1)
        self.assertIn("the archive has no bin/tool, which a link points at", err)
        self.assertEqual([p for p in self.tree() if p.startswith(".local/share")], [])

    def test_a_checksum_mismatch_installs_nothing(self):
        self.serve("t-1.2.3", b"real")
        self.urls["https://dl.test/t-1.2.3"] = b"tampered"
        self.release()
        err = self.run_cli("module", "add", "rel", code=1)
        self.assertIn("checksum mismatch", err)
        self.assertEqual(
            self.tree(), [".config", ".config/othala", ".config/othala/local.toml"]
        )

    def test_an_unverifiable_release_needs_an_answer_a_published_digest_does_not(self):
        self.serve("t-1.2.3", b"x", digest=False)
        self.release()
        err = self.run_cli("--yes", "module", "add", "rel")
        self.assertIn(
            "warn: rel: t-1.2.3 is unverified: nothing publishes a checksum for it\n",
            err,
        )
        self.assertEqual((self.home / ".local/share/t/1.2.3").read_bytes(), b"x")

    def test_a_checksum_file_is_read_and_a_missing_one_asks_before_going_on(self):
        body = b"payload"
        self.serve("t-1.2.3", body, digest=False)
        self.release(verify={"checksums": "https://dl.test/SUMS-{version}"})
        self.urls["https://dl.test/SUMS-1.2.3"] = f"{sha(body)}  t-1.2.3\n".encode()
        err = self.run_cli("module", "add", "rel")
        self.assertIn("verified by checksum file\n", err)
        self.run_cli("module", "rm", "rel")
        shutil.rmtree(self.home / ".local/share/t")
        del self.urls["https://dl.test/SUMS-1.2.3"]
        err = self.run_cli("module", "add", "rel", code=1)
        self.assertIn("could not be downloaded", err)
        self.assertIn(
            "needs an answer\nhint: run again in a terminal to answer it\n", err
        )

    def test_a_signed_manifest_is_checked_by_the_pinned_key_only(self):
        fingerprint = "31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE"
        body = b"signed"
        self.serve("t-1.2.3", body, digest=False)
        self.release(
            verify={
                "manifest": {
                    "url": "https://dl.test/m.json",
                    "signature": "https://dl.test/m.sig",
                    "key": "https://dl.test/key.asc",
                    "fingerprint": fingerprint.lower(),
                    "checksum": "platforms.{platform}.checksum",
                }
            }
        )
        self.urls["https://dl.test/m.json"] = json.dumps(
            {"platforms": {"x": {"checksum": sha(body)}}}
        ).encode()
        self.urls["https://dl.test/m.sig"] = b"sig"
        self.urls["https://dl.test/key.asc"] = b"key"
        self.stubs.replace(
            "gpg",
            f"""case "$*" in
  *--import*) echo "[GNUPG:] IMPORT_OK 1 {fingerprint}"; exit 0;;
  *--verify*) echo "[GNUPG:] VALIDSIG {fingerprint} 2026-01-01 1 0 4 0 1 10 00 {fingerprint}"; exit 0;;
esac
exit 1
""",
        )
        err = self.run_cli("module", "add", "rel")
        self.assertIn(f"verified by signed manifest, key {fingerprint}\n", err)
        self.assertEqual((self.home / ".local/share/t/1.2.3").read_bytes(), body)
        self.run_cli("module", "rm", "rel")
        shutil.rmtree(self.home / ".local/share/t")
        self.stubs.replace("gpg", 'echo "[GNUPG:] IMPORT_OK 1 AAAA"; exit 0\n')
        err = self.run_cli("module", "add", "rel", code=1)
        self.assertIn(
            "the manifest is not signed by the pinned key; nothing was installed", err
        )
        self.assertEqual(
            self.stubs.state.joinpath("calls").read_text().count("--verify"), 1
        )

    def test_no_release_for_this_machine_and_a_missing_asset_say_what_exists(self):
        self.serve("other", b"x")
        self.release(platforms={"nonexistent-arch": "x"})
        err = self.run_cli("module", "add", "rel", code=1)
        self.assertIn("error: no release for ", err)
        self.assertIn("hint: this recipe has: nonexistent-arch\n", err)
        shutil.rmtree(self.repo / "modules/tools/rel")
        self.release()
        err = self.run_cli("module", "add", "rel", code=1)
        self.assertIn(
            "error: release v1.2.3 has no asset named t-1.2.3\nhint: it has: other\n",
            err,
        )


@unittest.skipUnless(RUST_BIN, "set OTHALA_RUST_BIN to the built Rust CLI")
class CrossImplementation(Machine):
    """A journal written by one implementation rolls back with the other."""

    def rust(self, *args, code=0):
        result = subprocess.run(
            [RUST_BIN or "", *args],
            cwd=self.root,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr

    def python(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-m", "othala", *args],
            cwd=self.root,
            env=self.env | {"PYTHONPATH": str(TOOLS)},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr

    def recipes(self):
        self.module(
            "tools",
            install=[
                {"kind": "pkg", "arch": ["a"]},
                {"kind": "npm", "packages": ["pi"]},
                {
                    "kind": "npm",
                    "manager": "pnpm",
                    "packages": ["web"],
                    "prefix": "~/.local/share/oc",
                },
                {"kind": "git", "url": "https://h/z.git", "dest": "~/.local/share/z"},
            ],
        )

    def test_python_journal_rolled_back_by_rust_and_back(self):
        self.recipes()
        self.python("module", "add", "tools")
        before = self.tree()
        journal = self.journals()[0]
        self.assertEqual(
            self.kinds(journal),
            [
                "write_file",
                "package_install",
                "guard_files",
                "npm_install",
                "npm_install",
                "clone_into",
                "guard_files",
            ],
        )
        # Rust cannot remove a clone under $HOME (its revert refuses), so it is left for Python.
        entries = journal["entries"]
        entries[5]["status"] = "applied"
        self.assertTrue(before)
        err = self.rust("-y", "txn", "rollback", journal["id"], code=1)
        self.assertIn("refusing to remove the tree", err)
        self.assertEqual(self.local.read_text(), "[modules]\nenabled = []\n")
        self.python("-y", "txn", "rollback", journal["id"])
        self.assertFalse((self.home / ".local/share/z").exists())

    def test_rust_journal_rolled_back_by_python(self):
        self.recipes()
        self.rust("module", "add", "tools")
        self.assertTrue((self.home / ".local/share/z/.git").is_dir())
        self.python("-y", "txn", "rollback", self.journals()[0]["id"])
        self.assertEqual(self.local.read_text(), "[modules]\nenabled = []\n")
        self.assertFalse((self.home / ".local/share/z").exists())
        self.assertEqual(self.journals()[0]["status"], "rolled-back")

    def test_release_journal_rolled_back_by_rust_including_a_pruned_version(self):
        self.serve_two()
        self.run_cli("module", "add", "rel")
        self.run_cli("module", "rm", "rel")
        self.VERSION = "1.3.0"
        self.serve_two()
        self.run_cli("module", "add", "rel")
        latest = self.journals()[-1]
        self.assertIn("release_prune", self.kinds(latest))
        self.rust("-y", "txn", "rollback", latest["id"])
        self.assertEqual((self.home / ".local/share/t/1.2.3").read_bytes(), b"old")
        self.assertFalse((self.home / ".local/share/t/1.3.0").exists())
        self.assertFalse(
            (self.home / ".local/bin/t").exists()
            and (self.home / ".local/bin/t").read_bytes() == b"new"
        )

    VERSION = "1.2.3"

    def serve_two(self):
        body = b"old" if self.VERSION == "1.2.3" else b"new"
        listing = {
            "tag_name": f"v{self.VERSION}",
            "assets": [
                {
                    "name": f"t-{self.VERSION}",
                    "browser_download_url": f"https://dl.test/t-{self.VERSION}",
                    "digest": f"sha256:{sha(body)}",
                }
            ],
        }
        self.urls["https://api.github.com/repos/o/t/releases/latest"] = json.dumps(
            listing
        ).encode()
        self.urls[f"https://dl.test/t-{self.VERSION}"] = body
        recipe = {
            "kind": "release",
            "version": {"github": "o/t"},
            "asset": "t-{version}",
            "platforms": {os.uname().machine: "x"},
            "dest": "~/.local/share/t/{version}",
            "links": {"~/.local/bin/t": "{dir}"},
        }
        directory = self.repo / "modules/tools/rel"
        if not directory.exists():
            self.module("rel", install=[recipe])
        self.local.write_text("[modules]\nenabled = []\n")


if __name__ == "__main__":
    unittest.main()
