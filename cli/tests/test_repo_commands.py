"""Managed checkout workflows, with Rust reading and writing the same journals."""

import json
import shutil
from pathlib import Path

from twin import CLI, RUST_BIN, Side, Twin, git

_FILE = "config/modules/tools/example/home/.example"


class RepoStatus(Twin):
    real_git = True
    checkout = True

    def test_status_in_a_config_checkout(self):
        self.same("repo", "status", code=0)
        for side in self.sides:
            (side.repo / "docs").mkdir(exist_ok=True)
            side.local_commit("add tracked file", {"docs/tracked": "old\n"})
            (side.repo / "docs/tracked").write_text("modified\n")
            (side.repo / "docs/untracked").touch()
        result = self.same("repo", "status", code=0)
        self.assertIn(
            "changes   1 uncommitted\n           M docs/tracked\n", result.out
        )
        self.assertIn("0 behind, 1 ahead", result.out)
        rejected = self.python.run("repo", "pull")
        self.assertEqual(rejected.code, 1, rejected.err)
        self.assertIn("only updates the managed checkout", rejected.err)


class ManagedRepo(Twin):
    real_git = True

    def setUp(self):
        super().setUp()
        self.both(self.build)
        del self.python.env["OTHALA_ROOT"]
        # Avoid developer-checkout discovery while launching the source under test.
        launcher = self.python.base / "launcher"
        shutil.copytree(
            CLI / "othala",
            launcher / "othala",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        self.python.env["PYTHONPATH"] = str(launcher)

    def build(self, side: Side) -> None:
        side.repo = side.data / "checkout"
        side.repo.parent.mkdir(parents=True)
        side.env["OTHALA_ROOT"] = str(side.repo)
        side.make_checkout(
            {
                "config/othala.toml": 'cli = ">=0.1.0"\nschema = 8\n',
                "cli/othala/__init__.py": '__version__ = "0.23.0"\n',
                "cli/othala/compat.py": "CONFIG_SCHEMA = 8\n",
                "cli/othala/__main__.py": "",
                "agents/README": "before\n",
                _FILE: "example\n",
            }
        )

    def test_pull_repeats_and_each_implementation_rolls_back_the_other(self):
        before = self.python.head()
        self.assertEqual(self.rust.head(), before)
        for side in self.sides:
            side.upstream_commit(
                "update the agents payload", {"agents/README": "after\n"}
            )
            result = side.run("repo", "pull", "--dry-run")
            self.assertEqual(result.code, 0, result.err)
            self.assertEqual(side.head(), before)
            self.assertFalse(side.journal_ids())
            self.assertFalse(any(" fetch " in call for call in side.calls()))
            result = side.run("repo", "pull")
            self.assertEqual(result.code, 0, result.err)
            self.assertIn("fast-forward", result.err)
            self.assertEqual((side.repo / "agents/README").read_text(), "after\n")
            result = side.run("repo", "pull")
            self.assertEqual(result.code, 0, result.err)
            self.assertIn("checkout is up to date", result.err)
            self.assertEqual(len(side.journal_ids()), 1)

        rust_entry, python_entry = (
            side.journals()[0]["entries"][0] for side in self.sides
        )
        self.assertEqual(rust_entry[0], python_entry[0])
        self.assertEqual(rust_entry[2:], python_entry[2:])
        self.assertEqual(python_entry[3], {"undo": "value", "prev": before})
        self.assertEqual(
            [c for c in self.rust.calls() if " fetch " in c or " merge " in c],
            [c for c in self.python.calls() if " fetch " in c or " merge " in c],
        )
        assert RUST_BIN is not None
        for side, other in ((self.rust, self.python), (self.python, self.rust)):
            # Rust uses OTHALA_ROOT for the same `config` journal discriminator.
            env, launcher = side.env.copy(), side.launcher
            try:
                side.launcher = other.launcher
                if side is self.rust:
                    del side.env["OTHALA_ROOT"]
                    side.env["PYTHONPATH"] = self.python.env["PYTHONPATH"]
                else:
                    side.env["OTHALA_ROOT"] = str(side.repo)
                result = side.run("--yes", "txn", "rollback", side.journal_ids()[0])
                self.assertEqual(result.code, 0, result.err)
                self.assertEqual(side.head(), before)
                self.assertEqual((side.repo / "agents/README").read_text(), "before\n")
            finally:
                side.env, side.launcher = env, launcher

    def test_dirty_refusal_and_rollback_of_a_pruned_link(self):
        side = self.python
        file = side.repo / _FILE
        before = side.head()
        side.upstream_commit("drop an old link target", {_FILE: None})
        (side.home / ".example").symlink_to(file)
        file.write_text("dirty\n")
        bad = side.run("repo", "pull")
        self.assertEqual(bad.code, 1, bad.err)
        self.assertIn("1 uncommitted change", bad.err)
        self.assertFalse(any(" fetch " in call for call in side.calls()))
        file.write_text("example\n")
        git(side.repo, "fetch", "-q")
        dry = side.run("repo", "pull", "-n")
        self.assertEqual(dry.code, 0, dry.err)
        self.assertIn("plan: remove ~/.example", dry.err)
        self.assertTrue((side.home / ".example").is_symlink())
        self.assertEqual(side.head(), before)
        result = side.run("repo", "pull")
        self.assertEqual(result.code, 0, result.err)
        self.assertFalse((side.home / ".example").is_symlink())
        result = side.run("txn", "rollback", side.journal_ids()[0], "-y")
        self.assertEqual(result.code, 0, result.err)
        self.assertEqual(side.head(), before)
        self.assertEqual((side.home / ".example").readlink(), file)

    def test_binary_replacement_journal_is_refused(self):
        side = self.python
        side.upstream_commit("update the agents payload", {"agents/README": "after\n"})
        result = side.run("repo", "pull")
        self.assertEqual(result.code, 0, result.err)
        journal_file = Path(side.state, "txn", side.journal_ids()[0], "journal.json")
        journal = json.loads(journal_file.read_text())
        journal["entries"].insert(
            0,
            {
                "op": {"op": "self_replace"},
                "what": "replace the binary",
                "status": "applied",
            },
        )
        journal_file.write_text(json.dumps(journal))
        before = journal_file.read_bytes()
        for flags in ([], ["-n"]):
            result = side.run("txn", "rollback", journal["id"], "-y", *flags)
            self.assertEqual(result.code, 1, result.err)
            self.assertIn("self_replace changes a standalone Rust binary", result.err)
            self.assertEqual(journal_file.read_bytes(), before)


class FedoraManagedRepo(ManagedRepo):
    os_id = "fedora"
