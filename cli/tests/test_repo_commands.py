"""Managed checkout workflows, against the recorded output."""

import json
from pathlib import Path

from twin import Side, Twin, git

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
        del self.python.env["NO_COLOR"]
        coloured = self.python.run("--color=always", "repo", "status").out
        self.assertIn(
            "\x1b[1mchanges\x1b[0m   \x1b[33m1 uncommitted\x1b[0m\n", coloured
        )
        rejected = self.python.run("repo", "pull")
        self.assertEqual(rejected.code, 1, rejected.err)
        self.assertIn("only updates the managed checkout", rejected.err)


class ManagedRepo(Twin):
    real_git = True

    def setUp(self):
        super().setUp()
        self.both(self.build)
        del self.python.env["OTHALA_ROOT"]
        # Avoid developer-checkout discovery: the CLI runs from outside a checkout.
        self.python.source = self.python.base / "launcher/othala/paths.py"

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

    def test_pull_repeats_and_rolls_back(self):
        before = self.python.head()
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

        recorded_entry, python_entry = (
            side.journals()[0]["entries"][0] for side in (self.recorded, self.python)
        )
        self.assertEqual(recorded_entry[0], python_entry[0])
        self.assertEqual(recorded_entry[2:], python_entry[2:])
        self.assertEqual(python_entry[3], {"undo": "value", "prev": before})
        self.assertEqual(
            [c for c in self.recorded.calls() if " fetch " in c or " merge " in c],
            [c for c in self.python.calls() if " fetch " in c or " merge " in c],
        )
        side = self.python
        result = side.run("--yes", "txn", "rollback", side.journal_ids()[0])
        self.assertEqual(result.code, 0, result.err)
        self.assertEqual(side.head(), before)
        self.assertEqual((side.repo / "agents/README").read_text(), "before\n")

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

    def test_pull_refuses_a_change_to_the_locked_environment(self):
        side = self.python
        (side.repo / "cli/.venv").mkdir()
        before = side.head()
        side.upstream_commit("add a dependency", {"cli/uv.lock": "changed\n"})
        # The real pull fetches first; the dry run then sees the fetched upstream.
        for flags in ([], ["-n"]):
            result = side.run("repo", "pull", *flags)
            self.assertEqual(result.code, 1, result.err)
            self.assertIn("othala self update", result.err)
        self.assertEqual(side.head(), before)
        self.assertFalse(side.journal_ids())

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
