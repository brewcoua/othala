import json
import os
import pty
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from othala import cmd_txn
from othala.paths import Paths
from othala.txn import JournalStore, TxnError, lock, new_journal

CLI = Path(__file__).resolve().parents[1]
RUST_BIN = os.environ.get("OTHALA_RUST_BIN")

WRITE = (
    "from othala.paths import Paths\n"
    "from othala.txn import run\n"
    "ops = [{'op': 'write_file', 'loc': {'root': 'home', 'rel': 'a/new'},"
    " 'content': b'x\\n', 'mode': 0o640},"
    " {'op': 'mkdir', 'loc': {'root': 'home', 'rel': 'dir/sub'}, 'mode': 0o755}]\n"
    "print(run(Paths.from_env(), 'link', 'othala link', ops).id)\n"
)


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

    def cli(self, *args, launcher=None, code=0, stdin=subprocess.DEVNULL):
        result = subprocess.run(
            [*(launcher or [sys.executable, "-m", "othala"]), *args],
            cwd=self.sandbox,
            env=self.env,
            stdin=stdin,
            capture_output=True,
            check=False,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def python_journal(self) -> str:
        done = subprocess.run(
            [sys.executable, "-c", WRITE],
            cwd=self.sandbox,
            env=self.env,
            capture_output=True,
            check=True,
            encoding="utf-8",
        )
        return done.stdout.strip()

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
        time.sleep(1.1)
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
                "op": {"op": "install_system_file"},
                "what": "run x",
                "status": "applied",
                "undo": {"undo": "nothing"},
            }
        )
        path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
        before = path.read_bytes()
        result = self.cli("txn", "rollback", txn_id, code=1)
        self.assertIn(
            "unsupported rollback operation 'install_system_file'", result.stderr
        )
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

        options = cmd_txn.Options(False, False, True, "never", log)
        with cmd_txn.forward_logs(log):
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
                f"import sys; from othala.cli import main; sys.exit(main(['txn', 'rollback', '{txn_id}']))",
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
            "from othala import cli, cmd_txn\nfrom othala.paths import Paths\n"
            "from othala.txn import TxnError\n"
            "log = partial(cli._log, color='never')\n"
            "o = cmd_txn.Options(False, {yes}, {no_input}, 'never', log)\n"
            "try:\n"
            "    with cmd_txn.forward_logs(log):\n"
            "        cmd_txn.recover(Paths.from_env(), o)\n"
            "except TxnError as e:\n"
            "    sys.exit(cli._fail(str(e), e.hint, 'never'))\n"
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

        dry = cmd_txn.Options(True, False, True, "never", log)
        cmd_txn.recover(paths, dry)
        self.assertFalse(lock_path.exists())
        self.assertTrue((self.home / "a/new").exists())
        real = cmd_txn.Options(False, False, False, "never", log)
        with (
            patch.object(cmd_txn, "interactive", return_value=True),
            patch.object(cmd_txn, "_confirm", side_effect=confirm),
            cmd_txn.forward_logs(log),
        ):
            cmd_txn.recover(paths, real)
        self.assertFalse((self.home / "a/new").exists())
        with lock(paths.state, wait=0):
            self.assertEqual(JournalStore(paths.state).pending(), [])


@unittest.skipUnless(RUST_BIN, "set OTHALA_RUST_BIN to the built Rust CLI")
class RustParity(Sandboxed):
    """Both implementations print the same bytes for the same journals."""

    def outcomes(self, base: Path, steps):
        assert RUST_BIN is not None
        work = self.sandbox / "work"
        runs = []
        for launcher in ([RUST_BIN], [sys.executable, "-m", "othala"]):
            shutil.rmtree(work, ignore_errors=True)
            shutil.copytree(base, work, symlinks=True)
            self.env["HOME"] = str(work / "home")
            self.env["OTHALA_ROOT"] = str(work / "repo")
            self.env["TMPDIR"] = self.env["XDG_RUNTIME_DIR"] = str(work / "run")
            results = []
            for args in steps:
                done = subprocess.run(
                    [*launcher, *args],
                    cwd=work,
                    env=self.env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    check=False,
                    encoding="utf-8",
                    timeout=20,
                )
                results.append((done.returncode, done.stdout, done.stderr))
            tree = {
                str(path.relative_to(work)): os.readlink(path)
                if path.is_symlink()
                else path.read_bytes()
                for path in sorted(work.rglob("*"))
                if (path.is_symlink() or path.is_file())
                and path.relative_to(work).parts[0] != "run"
            }
            runs.append((results, tree))
        return runs

    def make_base(self, *, unfinished: bool) -> tuple[Path, str]:
        assert RUST_BIN is not None
        subprocess.run(
            [RUST_BIN, "link"],
            cwd=self.sandbox,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
        )
        (txn_id,) = [path.name for path in self.txns.iterdir()]
        if unfinished:
            self.set_status(txn_id, "in-progress")
        base = self.sandbox / "base"
        shutil.copytree(
            self.sandbox,
            base,
            symlinks=True,
            ignore=shutil.ignore_patterns("base", "work"),
        )
        return base, txn_id

    def assert_same(self, base, steps):
        rust, python = self.outcomes(base, steps)
        for args, expected, got in zip(steps, *(run[0] for run in (rust, python))):
            self.assertEqual(got, expected, args)
        self.assertEqual(python[1], rust[1])

    def test_reads_and_rollbacks_of_a_committed_journal(self):
        base, txn_id = self.make_base(unfinished=False)
        self.assert_same(
            base,
            [
                ["txn", "list"],
                ["txn", "list", "--json"],
                ["txn", "show", txn_id],
                ["txn", "show", txn_id, "--json"],
                ["txn", "show", "nope"],
                ["txn", "show", "20200101-000000-abcd"],
                ["txn", "rollback", txn_id],
                ["-n", "-y", "txn", "rollback", txn_id],
                ["-y", "txn", "rollback", txn_id],
                ["-y", "txn", "rollback", txn_id],
                ["txn", "list"],
                ["heal"],
            ],
        )

    def test_heal_of_an_unfinished_journal(self):
        base, txn_id = self.make_base(unfinished=True)
        self.assert_same(
            base,
            [
                ["txn", "list"],
                ["-n", "heal"],
                ["txn", "rollback", txn_id],
                ["heal"],
                ["heal"],
                ["txn", "show", txn_id, "--json"],
            ],
        )

    def test_reload_is_marked_reverted_without_running_or_reporting_it(self):
        base, txn_id = self.make_base(unfinished=True)
        journal_path = next(base.rglob("journal.json"))
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        journal["entries"].append(
            {
                "op": {"op": "reload", "hook": "makoctl"},
                "what": "reload mako",
                "status": "applying",
                "undo": {"undo": "nothing"},
            }
        )
        journal_path.write_text(
            json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self.assert_same(base, [["heal"], ["txn", "show", txn_id, "--json"]])

    def test_lock_and_journal_format_errors_match_rust(self):
        base, txn_id = self.make_base(unfinished=True)
        lock_path = next(base.rglob("othala.lock"))
        lock_path.unlink()
        lock_path.symlink_to("other.lock")
        journal_path = next(base.rglob("journal.json"))
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        journal["format"] = 2
        journal_path.write_text(json.dumps(journal), encoding="utf-8")
        self.assert_same(base, [["heal"], ["txn", "show", txn_id]])

    def test_rust_reads_what_python_wrote_and_prints_the_same(self):
        assert RUST_BIN is not None
        txn_id = self.python_journal()
        shown = [
            self.cli(*args, launcher=[RUST_BIN]).stdout
            for args in (("txn", "show", txn_id, "--json"), ("txn", "list", "--json"))
        ]
        self.assertEqual(shown[0], self.cli("txn", "show", txn_id, "--json").stdout)
        self.assertEqual(shown[1], self.cli("txn", "list", "--json").stdout)


if __name__ == "__main__":
    unittest.main()
