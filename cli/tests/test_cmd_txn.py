import json
import os
import pty
import select
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import inproc

from othala import context
from othala.commands import txn as cmd_txn
from othala.paths import Paths
from othala.txn import engine as txn
from othala.txn.engine import JournalStore, TxnError, lock, new_journal
from othala.ui.caps import PLAIN
from othala.ui.log import forward_logs

CLI = Path(__file__).resolve().parents[1]

OPS = [
    {
        "op": "write_file",
        "loc": {"root": "home", "rel": "a/new"},
        "content": b"x\n",
        "mode": 0o640,
    },
    {"op": "mkdir", "loc": {"root": "home", "rel": "dir/sub"}, "mode": 0o755},
]
# Journal ids carry the second they began in; each journal gets the next one, from here.
EPOCH = 1_767_225_600


@unittest.skipIf(os.getuid() == 0, "txn commands require a non-root user")
class Sandboxed(unittest.TestCase):
    def setUp(self):
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.sandbox = sandbox
        self.home = sandbox / "home"
        self.checkout = sandbox / "repo"
        shutil.copytree(CLI / "tests/fixtures/config", self.checkout)
        local = self.home / ".config/othala/local.toml"
        local.parent.mkdir(parents=True)
        local.write_text(
            '[modules]\nenabled = ["starship", "foot"]\n', encoding="utf-8"
        )
        (sandbox / "run").mkdir()
        self.env = {
            "HOME": str(self.home),
            "OTHALA_ROOT": str(self.checkout),
            "PATH": os.defpath,
            "LC_ALL": "C",
            "NO_COLOR": "1",
            "TMPDIR": str(sandbox / "run"),
            "XDG_RUNTIME_DIR": str(sandbox / "run"),
            "PYTHONPATH": str(CLI),
        }
        self.txns = self.home / ".local/state/othala/txn"

    def cli(self, *args, code=0):
        result = inproc.run(args, env=self.env, cwd=self.sandbox)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def python_journal(self) -> str:
        """A committed `link` transaction of two operations, written by the library."""
        self.ticks = getattr(self, "ticks", 0) + 1
        second = (EPOCH + self.ticks) * 1_000_000_000
        with (
            patch.dict(os.environ, self.env, clear=True),
            patch.object(txn.time, "time_ns", return_value=second),
        ):
            summary = txn.run(Paths.from_env(), "link", "othala link", OPS)
        assert summary.id is not None
        return summary.id

    def set_status(self, txn_id, status):
        path = self.txns / txn_id / "journal.json"
        journal = json.loads(path.read_text(encoding="utf-8"))
        journal["status"] = status
        path.write_text(json.dumps(journal, indent=2, ensure_ascii=False), "utf-8")


class Reads(Sandboxed):
    def test_empty_state_says_so_and_prints_json_as_an_empty_list(self):
        listing = self.cli("txn", "list")
        self.assertEqual(
            (listing.stdout, listing.stderr), ("", "info: no transactions yet\n")
        )
        self.assertEqual(self.cli("txn", "list", "--json").stdout, "[]\n")
        self.assertEqual(self.cli("history", "--json").stdout, "[]\n")
        self.assertEqual(self.cli("heal").stderr, "info: no unfinished transactions\n")
        self.assertFalse((self.home / ".local/state/othala/txn").exists())

    def test_list_and_show_in_text_and_json(self):
        txn_id = self.python_journal()
        self.assertEqual(
            self.cli("txn", "list").stdout,
            f"+ {txn_id}  committed     link     2 change(s)  othala link\n",
        )
        self.assertEqual(self.cli("history").stdout, self.cli("txn", "list").stdout)
        (row,) = json.loads(self.cli("txn", "list", "--json").stdout)
        self.assertEqual(
            (row["id"], row["status"], row["ok"], row["skipped"], row["failed"]),
            (txn_id, "committed", 2, 0, 0),
        )
        lines = self.cli("txn", "show", txn_id).stdout.splitlines()
        self.assertEqual(lines[0], f"{txn_id}  committed  othala link")
        self.assertEqual(lines[2:], ["+ write ~/a/new", "+ create ~/dir/sub/"])
        shown = json.loads(self.cli("txn", "show", txn_id, "--json").stdout)
        self.assertEqual(
            list(shown),
            ["format", "id", "scope", "command", "started", "status", "entries"],
        )

    def test_unknown_and_malformed_ids_fail_with_a_hint(self):
        for given, message in (
            ("nope", '"nope" is not a transaction id'),
            ("20200101-000000-abcd", "no transaction 20200101-000000-abcd"),
        ):
            result = self.cli("txn", "show", given, code=1)
            self.assertEqual(result.stdout, "")
            self.assertEqual(
                result.stderr, f"error: {message}\nhint: run othala txn list\n"
            )

    def test_usage_errors_exit_2(self):
        for args in (["txn"], ["txn", "show"], ["txn", "rollback"], ["txn", "bogus"]):
            self.assertEqual(self.cli(*args, code=2).stdout, "")


class Rollback(Sandboxed):
    def test_committed_needs_confirmation_even_when_dry(self):
        txn_id = self.python_journal()
        for flags in ([], ["-n"], ["--no-input"]):
            result = self.cli(*flags, "txn", "rollback", txn_id, code=1)
            self.assertEqual(
                result.stderr,
                f"error: undo {txn_id} (othala link) needs confirmation\n"
                "hint: pass --yes to confirm without a prompt\n",
            )
        self.assertTrue((self.home / "a/new").exists())

    def test_dry_run_lists_without_changing_or_locking(self):
        txn_id = self.python_journal()
        lock = self.home / ".local/state/othala/othala.lock"
        lock.unlink()
        result = self.cli("-n", "-y", "txn", "rollback", txn_id)
        self.assertEqual(
            result.stderr,
            "plan: revert create ~/dir/sub/\nplan: revert write ~/a/new\n",
        )
        self.assertFalse(lock.exists())
        self.assertTrue((self.home / "a/new").exists())

    def test_yes_rolls_back_then_reports_already_done(self):
        txn_id = self.python_journal()
        result = self.cli("-y", "txn", "rollback", txn_id)
        self.assertEqual(
            result.stderr,
            f"info: rolling back {txn_id} (link: othala link)\n"
            "info: reverted: create ~/dir/sub/\ninfo: reverted: write ~/a/new\n"
            f"info: rolled back {txn_id}\n",
        )
        self.assertFalse((self.home / "a").exists())
        again = self.cli("txn", "rollback", txn_id)
        self.assertEqual(
            again.stderr, f"info: transaction {txn_id} is already rolled back\n"
        )
        self.assertIn("< " + txn_id, self.cli("txn", "list").stdout)

    def test_older_committed_transaction_is_refused(self):
        first = self.python_journal()
        shutil.rmtree(self.home / "a")
        shutil.rmtree(self.home / "dir")
        second = self.python_journal()
        result = self.cli("-y", "txn", "rollback", first, code=1)
        self.assertEqual(
            result.stderr,
            f"error: transaction {first} is not the latest; later changes build on it\n"
            "hint: roll back the newer ones first (othala txn list)\n",
        )
        self.cli("-y", "txn", "rollback", second)

    def test_successful_steps_are_reported_when_rollback_fails(self):
        txn_id = self.python_journal()
        target = self.home / "a/new"
        target.unlink()
        target.mkdir()
        result = self.cli("-y", "txn", "rollback", txn_id, code=1)
        self.assertEqual(
            result.stderr,
            f"info: rolling back {txn_id} (link: othala link)\n"
            "info: reverted: create ~/dir/sub/\n"
            "error: write ~/a/new: revert failed: ~/a/new is now a directory; leaving it\n"
            "error: ~/a/new is now a directory; leaving it\n",
        )
        self.assertTrue(target.is_dir())
        self.assertFalse((self.home / "dir").exists())

    def test_unsupported_operation_refuses_before_any_change(self):
        txn_id = self.python_journal()
        self.set_status(txn_id, "in-progress")
        path = self.txns / txn_id / "journal.json"
        journal = json.loads(path.read_text(encoding="utf-8"))
        journal["entries"].append(
            {
                "op": {"op": "fault"},
                "what": "run x",
                "status": "applied",
                "undo": {"undo": "nothing"},
            }
        )
        path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
        before = path.read_bytes()
        result = self.cli("txn", "rollback", txn_id, code=1)
        self.assertIn("unsupported rollback operation 'fault'", result.stderr)
        self.assertIn("hint: ", result.stderr)
        self.assertTrue((self.home / "a/new").exists())
        self.assertEqual(path.read_bytes(), before)
        failed = self.cli("heal", code=1)
        self.assertIn(f"error: {txn_id}: ", failed.stderr)
        self.assertTrue((self.home / "a/new").exists())


class Heal(Sandboxed):
    def test_heal_rolls_back_unfinished_oldest_first_and_dry_run_only_lists(self):
        first = self.python_journal()
        self.set_status(first, "in-progress")
        dry = self.cli("-n", "heal")
        self.assertEqual(dry.stderr, f"plan: roll back {first} (othala link)\n")
        self.assertTrue((self.home / "a/new").exists())
        self.cli("heal")
        self.assertFalse((self.home / "a").exists())
        self.assertEqual(self.cli("heal").stderr, "info: no unfinished transactions\n")

    def test_quiet_keeps_reverts_but_hides_the_rest(self):
        txn_id = self.python_journal()
        self.set_status(txn_id, "in-progress")
        self.assertEqual(
            self.cli("-q", "heal").stderr,
            "info: reverted: create ~/dir/sub/\ninfo: reverted: write ~/a/new\n",
        )
        self.assertEqual(self.cli("-q", "heal").stderr, "")

    def test_heal_holds_one_lock_for_all_pending_journals(self):
        paths = Paths.from_env(self.env)
        store = JournalStore(paths.state)
        ids = ["20200101-000000-abcd", "20200101-000001-abcd"]
        for txn_id in reversed(ids):
            journal = new_journal("link", "othala link", [])
            journal["id"] = txn_id
            store.save(journal)
        completed = []

        def log(_mark, message, **_kwargs):
            if message.startswith("rolled back "):
                with (
                    self.assertRaisesRegex(TxnError, "another othala"),
                    lock(paths.state, wait=0),
                ):
                    self.fail("heal released the mutation lock between journals")
                completed.append(message.removeprefix("rolled back "))

        options = context.Options(False, False, True, PLAIN, log)
        with forward_logs(log):
            self.assertEqual(cmd_txn.heal(paths, options), 0)
        self.assertEqual(completed, ids)
        with lock(paths.state, wait=0):
            self.assertEqual(store.pending(), [])


class Prompt(Sandboxed):
    def pty_run(self, code, answer):
        """Run `code` on a terminal, answering the first question; return (status, text)."""
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(self.sandbox)
            os.execve(sys.executable, [sys.executable, "-c", code], self.env)
        out = b""
        sent = False
        while select.select([fd], [], [], 15)[0]:
            try:
                data = os.read(fd, 4096)
            except OSError:
                break
            if not data:
                break
            out += data
            if not sent and (b"(Y/n)" in out or b"(y/N)" in out):
                os.write(fd, answer)
                sent = True
        _, status = os.waitpid(pid, 0)
        return os.waitstatus_to_exitcode(status), out.decode().replace("\r\n", "\n")

    def test_rollback_of_committed_asks_on_a_terminal(self):
        txn_id = self.python_journal()
        for answer, code, exists in ((b"n\n", 1, True), (b"y\n", 0, False)):
            status, text = self.pty_run(
                f"import sys; from othala.cli.main import main; sys.exit(main(['txn', 'rollback', '{txn_id}']))",
                answer,
            )
            self.assertEqual(status, code, text)
            self.assertIn(f"? undo {txn_id} (othala link) (y/N)", text)
            self.assertEqual((self.home / "a/new").exists(), exists)

    def test_unfinished_journal_is_offered_and_otherwise_refused(self):
        txn_id = self.python_journal()
        self.set_status(txn_id, "in-progress")
        code = (
            "import sys\nfrom functools import partial\n"
            "from othala import context\nfrom othala.ui import log as log_lines\nfrom othala.ui.caps import PLAIN\n"
            "from othala.paths import Paths\n"
            "from othala.txn.engine import TxnError\n"
            "log = partial(log_lines.log, color='never')\n"
            "o = context.Options(False, {yes}, {no_input}, PLAIN, log)\n"
            "try:\n"
            "    with log_lines.forward_logs(log):\n"
            "        context.recover(Paths.from_env(), o)\n"
            "except TxnError as e:\n"
            "    sys.exit(log_lines.fail(str(e), e.hint, 'never'))\n"
        )
        refused = (
            f"error: transaction {txn_id} did not finish, so its changes may be half made\n"
            f"hint: run othala txn show {txn_id}, then othala txn rollback {txn_id}\n"
        )
        warning = f"warn: transaction {txn_id} (link) did not finish: othala link\n"
        # --yes alone does not answer it; the person at the terminal does.
        for flags, answer, status in (
            ({"yes": False, "no_input": True}, b"", 1),
            ({"yes": True, "no_input": True}, b"", 1),
            ({"yes": False, "no_input": False}, b"n\n", 1),
        ):
            code_run = code.format(**flags)
            result, text = self.pty_run(code_run, answer)
            self.assertEqual(result, status, text)
            self.assertIn(warning, text)
            self.assertIn(refused, text)
            self.assertTrue((self.home / "a/new").exists())
        result, text = self.pty_run(code.format(yes=False, no_input=False), b"\n")
        self.assertEqual(result, 0, text)
        self.assertFalse((self.home / "a").exists())

    def test_recover_holds_the_lock_at_the_prompt_and_dry_run_never_locks(self):
        txn_id = self.python_journal()
        self.set_status(txn_id, "in-progress")
        paths = Paths.from_env(self.env)
        lock_path = Path(paths.state) / "othala.lock"
        lock_path.unlink()

        def log(*_args, **_kwargs):
            pass

        def confirm(_question, _default):
            with (
                self.assertRaisesRegex(TxnError, "another othala"),
                lock(paths.state, wait=0),
            ):
                self.fail("recovery prompted before acquiring the mutation lock")
            return True

        dry = context.Options(True, False, True, PLAIN, log)
        context.recover(paths, dry)
        self.assertFalse(lock_path.exists())
        self.assertTrue((self.home / "a/new").exists())
        real = context.Options(False, False, False, PLAIN, log)
        with (
            patch.object(context, "interactive", return_value=True),
            patch.object(context, "confirm", side_effect=confirm),
            forward_logs(log),
        ):
            context.recover(paths, real)
        self.assertFalse((self.home / "a/new").exists())
        with lock(paths.state, wait=0):
            self.assertEqual(JournalStore(paths.state).pending(), [])


if __name__ == "__main__":
    unittest.main()
