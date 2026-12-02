import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import gitfx

from othala import __version__
from othala.paths import Paths
from othala.selfupdate.updater import SelfUpdateError, Updater
from othala.txn import engine as txn

# The repositories every test starts from, built by the first test to run.
_TEMPLATE: list[Path] = []
MANIFEST = 'cli = ">=0.1.0"\nschema = 8\n'


def sh(cwd, *argv, env=None):
    done = subprocess.run(
        argv,
        cwd=cwd,
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, f"{argv}: {done.stderr}"
    return done.stdout.strip()


class Recorder:
    """The git seam: runs git and remembers every argv."""

    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, argv, *, interactive=False):
        self.calls.append(argv)
        return Updater._run(argv, interactive=interactive)

    def fetched(self):
        return any("fetch" in call for call in self.calls)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = {
            "GIT_CONFIG_GLOBAL": str(self.tmp / "gitconfig"),
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
        }
        for key, value in self.env.items():
            self.enterContext(mock.patch.dict(os.environ, {key: value}))
        self.bare = self.tmp / "upstream.git"
        self.work = self.tmp / "work"
        self.home = self.tmp / "home"
        self.checkout = self.tmp / "checkout"
        if _TEMPLATE:
            gitfx.copy(_TEMPLATE[0], self.tmp)
        else:
            sh(self.tmp, "git", "init", "-q", "--bare", "-b", "master", str(self.bare))
            sh(self.tmp, "git", "clone", "-q", str(self.bare), str(self.work))
            self.commit("0.1.0", message="first")
            sh(self.work, "git", "push", "-q", "origin", "master")
            self.home.mkdir()
            sh(self.tmp, "git", "clone", "-q", str(self.bare), str(self.checkout))
            # Every test starts from this: the upstream, a clone that commits to it, and the checkout.
            _TEMPLATE.append(gitfx.template())
            gitfx.copy(self.tmp, _TEMPLATE[0])
        self.paths = replace(
            Paths.from_env(
                {"HOME": str(self.home), "OTHALA_ROOT": str(self.tmp / "x")}
            ),
            root=str(self.checkout / "config"),
            managed_checkout=str(self.checkout),
            state=str(self.tmp / "state"),
        )
        self.git = Recorder()
        self.updater = Updater(self.paths, git=self.git)

    def commit(
        self,
        version,
        *,
        files=None,
        manifest=MANIFEST,
        message="c",
        sign=False,
        remove=(),
    ):
        for rel in remove:
            (self.work / rel).unlink()
        tree = {
            "cli/othala/__init__.py": f'__version__ = "{version}"\n',
            "cli/othala/compat.py": "CONFIG_SCHEMA = 8\n",
            "config/othala.toml": manifest,
            **(files or {}),
        }
        for rel, text in tree.items():
            path = self.work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        sh(self.work, "git", "add", "-A")
        extra = ["-S"] if sign else []
        sh(self.work, "git", "commit", "-q", *extra, "-m", message)
        return sh(self.work, "git", "rev-parse", "HEAD")

    def publish(self, *tags):
        sh(self.work, "git", "push", "-q", "origin", "master")
        for tag in tags:
            sh(self.work, "git", "tag", tag)
        sh(self.work, "git", "push", "-q", "--tags", "origin")

    def head(self):
        return sh(self.checkout, "git", "rev-parse", "HEAD")


class CheckTests(Base):
    def test_json_shape_and_latest_from_upstream_tags(self):
        for tag in ("v0.9.0", "v0.99.0", "v0.10.0", "v1.0.0-rc1", "nightly"):
            sh(self.work, "git", "tag", tag)
        sh(self.work, "git", "push", "-q", "--tags", "origin")
        found = self.updater.check()
        self.assertEqual(list(found.to_json()), ["current", "latest", "tag", "newer"])
        self.assertEqual(
            found.to_json(),
            {
                "current": __version__,
                "latest": "0.99.0",
                "tag": "v0.99.0",
                "newer": True,
            },
        )
        self.assertFalse(self.git.fetched())
        self.assertEqual(sh(self.checkout, "git", "tag"), "")

    def test_latest_equal_to_current_is_not_newer(self):
        sh(self.work, "git", "tag", f"v{__version__}")
        sh(self.work, "git", "push", "-q", "--tags", "origin")
        self.assertFalse(self.updater.check().newer)

    def test_pin_names_the_tag_without_asking_upstream(self):
        found = self.updater.check("0.5.0")
        self.assertEqual(
            (found.latest, found.tag, found.newer), ("0.5.0", "v0.5.0", False)
        )
        self.assertTrue(self.updater.check("v99.0.0").newer)
        with self.assertRaises(SelfUpdateError):
            self.updater.check("not-a-version")

    def test_no_tags_is_an_error(self):
        with self.assertRaisesRegex(SelfUpdateError, "no release tag"):
            self.updater.check()


class RefusalTests(Base):
    def test_unmanaged_install_refuses_everything(self):
        paths = replace(self.paths, managed_checkout=None)
        with self.assertRaisesRegex(SelfUpdateError, "not one"):
            Updater(paths)

    def test_tracked_dirty_tree_refused_before_fetch(self):
        (self.checkout / "config/othala.toml").write_text("changed\n")
        with self.assertRaisesRegex(SelfUpdateError, "1 uncommitted change"):
            self.updater.update()
        self.assertFalse(self.git.fetched())

    def test_untracked_files_are_ignored(self):
        (self.checkout / "scratch").write_text("x")
        self.assertEqual(self.updater.update().kind, "up-to-date")
        self.assertTrue(self.git.fetched())

    def test_equal_is_a_no_op(self):
        before = self.head()
        out = self.updater.update()
        self.assertEqual((out.kind, self.head()), ("up-to-date", before))

    def test_ahead_is_a_no_op(self):
        (self.checkout / "local").write_text("x")
        sh(self.checkout, "git", "add", "local")
        sh(self.checkout, "git", "commit", "-q", "-m", "local")
        before = self.head()
        self.assertEqual(self.updater.update().kind, "ahead")
        self.assertEqual(self.head(), before)

    def test_divergence_is_refused(self):
        self.commit("0.2.0")
        self.publish()
        (self.checkout / "local").write_text("x")
        sh(self.checkout, "git", "add", "local")
        sh(self.checkout, "git", "commit", "-q", "-m", "local")
        before = self.head()
        with self.assertRaisesRegex(SelfUpdateError, "diverged"):
            self.updater.update()
        self.assertEqual(self.head(), before)

    def test_no_upstream_is_refused(self):
        sh(self.checkout, "git", "branch", "--unset-upstream")
        with self.assertRaisesRegex(SelfUpdateError, "tracks no upstream"):
            self.updater.update()


class MoveTests(Base):
    def test_fast_forward(self):
        new = self.commit("0.2.0")
        self.publish()
        out = self.updater.update()
        self.assertEqual((out.kind, out.to_commit, self.head()), ("updated", new, new))

    def test_dry_run_never_fetches_or_moves(self):
        before = self.head()
        self.commit("0.2.0")
        self.publish()
        out = self.updater.update(dry_run=True)
        self.assertEqual((out.kind, self.head()), ("up-to-date", before))
        self.assertFalse(self.git.fetched())

    def test_dry_run_reports_what_the_last_fetch_knows(self):
        new = self.commit("0.2.0")
        self.publish()
        sh(self.checkout, "git", "fetch", "-q")
        before = self.head()
        out = self.updater.update(dry_run=True)
        self.assertEqual(
            (out.kind, out.to_commit, self.head()), ("available", new, before)
        )
        self.assertFalse(self.git.fetched())

    def test_pin_moves_to_the_tag_not_the_upstream_head(self):
        tagged = self.commit("0.2.0")
        self.publish("v0.2.0")
        self.commit("0.3.0")
        self.publish()
        out = self.updater.update(pin="0.2.0")
        self.assertEqual((out.kind, self.head()), ("updated", tagged))

    def test_pin_may_downgrade(self):
        old = self.head()
        sh(self.work, "git", "tag", "v0.1.0")
        self.commit("0.2.0")
        self.publish()
        self.updater.update()
        self.assertNotEqual(self.head(), old)
        out = self.updater.update(pin="0.1.0")
        self.assertEqual((out.kind, self.head()), ("updated", old))

    def test_missing_pin_is_refused(self):
        with self.assertRaisesRegex(SelfUpdateError, "no tag v9.9.9"):
            self.updater.update(pin="9.9.9")

    def test_hooks_do_not_run(self):
        marker = self.tmp / "hook-ran"
        hook = self.checkout / ".git/hooks/post-merge"
        hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
        hook.chmod(0o755)
        self.commit("0.2.0")
        self.publish()
        self.updater.update()
        self.assertFalse(marker.exists())

    def test_incompatible_target_is_refused_before_moving(self):
        self.commit("0.2.0", manifest='cli = ">=5.0.0"\nschema = 8\n')
        self.publish()
        before = self.head()
        with self.assertRaisesRegex(SelfUpdateError, "needs othala >=5.0.0"):
            self.updater.update()
        self.assertEqual(self.head(), before)

    def test_schema_mismatch_with_target_cli_is_refused(self):
        self.commit("0.2.0", manifest='cli = ">=0.1.0"\nschema = 9\n')
        self.publish()
        with self.assertRaisesRegex(SelfUpdateError, "schema 9"):
            self.updater.update()

    def test_broken_manifest_is_refused(self):
        self.commit("0.2.0", manifest="nonsense")
        self.publish()
        with self.assertRaises(SelfUpdateError):
            self.updater.update()

    def test_failed_txn_moves_the_checkout_back(self):
        before = self.head()
        self.commit("0.2.0")
        self.publish()
        error = txn.TxnError("boom", "hint")
        with (
            mock.patch.object(txn, "run", side_effect=error),
            self.assertRaisesRegex(SelfUpdateError, "boom"),
        ):
            self.updater.update()
        self.assertEqual(self.head(), before)


class LinkTests(Base):
    def setUp(self):
        super().setUp()
        self.commit(
            "0.1.0",
            files={
                "config/modules/tools/old/home/.config/old/a.json": "{}",
                "config/modules/tools/old/home/.config/old/b.json": "{}",
                "config/modules/tools/keep/home/.keep": "",
            },
        )
        self.publish()
        sh(self.checkout, "git", "pull", "-q")

    def test_owned_links_to_deleted_files_are_removed(self):
        old = self.home / ".config/old"
        old.mkdir(parents=True)
        mine = self.checkout / "config/modules/tools/old/home/.config/old/a.json"
        (old / "a.json").symlink_to(os.path.relpath(mine, old))
        (old / "b.json").symlink_to("/elsewhere")  # repointed by hand
        self.commit(
            "0.2.0",
            remove=[
                "config/modules/tools/old/home/.config/old/a.json",
                "config/modules/tools/old/home/.config/old/b.json",
            ],
        )
        self.publish()
        self.updater.update()
        self.assertFalse((old / "a.json").is_symlink())
        self.assertTrue((old / "b.json").is_symlink())


class SignatureTests(Base):
    def setUp(self):
        super().setUp()
        key = self.tmp / "key"
        sh(self.tmp, "ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key))
        pub = key.with_suffix(".pub").read_text().split()
        signers = self.tmp / "signers"
        signers.write_text(f"t@example.com {pub[0]} {pub[1]}\n")
        for cwd in (self.work, self.checkout):
            sh(cwd, "git", "config", "gpg.format", "ssh")
            sh(cwd, "git", "config", "gpg.ssh.allowedSignersFile", str(signers))
        sh(self.work, "git", "config", "user.signingkey", str(key))
        self.local = Path(self.paths.local_toml)
        self.local.parent.mkdir(parents=True)

    def require(self, value):
        self.local.write_text(f"[update]\nrequire_signed = {value}\n")

    def test_unsigned_commit_refused_when_required(self):
        self.commit("0.2.0")
        self.publish()
        before = self.head()
        self.require("true")
        with self.assertRaisesRegex(
            SelfUpdateError, "is not signed by a key you trust"
        ):
            self.updater.update()
        self.assertEqual(self.head(), before)

    def test_unsigned_commit_taken_when_not_required(self):
        new = self.commit("0.2.0")
        self.publish()
        self.require("false")
        self.updater.update()
        self.assertEqual(self.head(), new)

    def test_signed_commit_taken_when_required(self):
        new = self.commit("0.2.0", sign=True)
        self.publish()
        self.require("true")
        self.updater.update()
        self.assertEqual(self.head(), new)

    def test_dry_run_verifies_too(self):
        self.commit("0.2.0")
        self.publish()
        sh(self.checkout, "git", "fetch", "-q")
        self.require("true")
        with self.assertRaises(SelfUpdateError):
            self.updater.update(dry_run=True)


if __name__ == "__main__":
    unittest.main()
