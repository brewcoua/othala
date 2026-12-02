import os
import unittest
from unittest import mock

import gitfx

import tests.test_migration as fixtures
from othala import cutover
from othala.cutover import CutoverError
from othala.selfupdate.migration import MigrationError
from othala.txn import engine as txn

# The machine every test starts from, built by the first test to run.
_TEMPLATE: list = []
RUST = b"\x7fELF rust launcher\n"


class CutoverTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.MigrationTests(
            "test_staged_payload_may_move_past_the_import"
        )
        if _TEMPLATE:
            self.fx.start_from = _TEMPLATE[0]
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.paths = self.fx.paths
        self.bin = fixtures.Path(self.paths.home) / ".local/bin"
        if not _TEMPLATE:
            self.bin.mkdir(parents=True)
            (self.bin / "othala").write_bytes(RUST)
            (self.bin / "othala").chmod(0o755)
            (self.bin / "oth").symlink_to("othala")
            self.fx.clone(self.fx.config_seed, fixtures.CONFIG_URL, self.fx.config)
            self.fx.clone(self.fx.agents_seed, fixtures.AGENTS_URL, self.fx.agents)
            # Every test starts from the clones and the launcher, built by the first one.
            _TEMPLATE.append(gitfx.template())
            gitfx.copy(self.fx.root, _TEMPLATE[0])
        # The fixture manifest has no `cli` field; test_incompatible_target covers the check.
        patcher = mock.patch.object(cutover.compat, "require")
        self.require = patcher.start()
        self.addCleanup(patcher.stop)
        self.bridge = self.fx.agents / "plugins/paseo-managed-bridge"
        self.bridge.mkdir()
        (self.bridge / "state.json").write_text("{}\n")

    def run_cutover(self, **kwargs):
        kwargs.setdefault("check", lambda _: None)
        return cutover.cutover(
            self.paths, import_commit=self.fx.import_commit, **kwargs
        )

    def test_links_both_clones_carries_the_bridge_and_swaps_the_launcher(self):
        result = self.run_cutover()

        checkout = self.fx.checkout
        self.assertEqual(self.fx.config.readlink(), checkout / "config")
        self.assertEqual(self.fx.agents.readlink(), checkout / "agents")
        self.assertTrue((self.fx.config.with_suffix(".pre-monorepo") / ".git").is_dir())
        archived = self.fx.agents.with_suffix(".pre-monorepo")
        self.assertTrue((archived / ".git").is_dir())
        self.assertFalse((archived / "plugins/paseo-managed-bridge").exists())
        self.assertEqual(
            (checkout / "agents/plugins/paseo-managed-bridge/state.json").read_text(),
            "{}\n",
        )
        launcher = (self.bin / "othala").read_text()
        self.assertIn(f"exec {checkout}/cli/.venv/bin/python -s -B -m othala", launcher)
        self.assertEqual(os.stat(self.bin / "othala").st_mode & 0o777, 0o755)
        self.assertEqual((self.bin / "oth").readlink().name, "othala")
        self.assertEqual(result.kept, ())
        journal = txn.JournalStore(self.paths.state, home=self.paths.home).load(
            result.txn_id
        )
        self.assertEqual(journal["status"], "committed")
        self.assertEqual(journal["command"], "othala cutover")

    def test_rollback_restores_the_rust_layout(self):
        result = self.run_cutover()

        txn.rollback(self.paths, result.txn_id)

        for legacy in (self.fx.config, self.fx.agents):
            self.assertTrue((legacy / ".git").is_dir(), legacy)
            self.assertFalse(legacy.is_symlink())
        self.assertEqual((self.bridge / "state.json").read_text(), "{}\n")
        self.assertFalse(self.fx.agents.with_suffix(".pre-monorepo").exists())
        self.assertFalse(self.fx.config.with_suffix(".pre-monorepo").exists())
        self.assertFalse(
            (self.fx.checkout / "agents/plugins/paseo-managed-bridge").exists()
        )
        self.assertEqual((self.bin / "othala").read_bytes(), RUST)
        self.assertEqual((self.bin / "oth").readlink().name, "othala")

    def test_rerun_changes_nothing(self):
        self.run_cutover()
        journals = len(txn.JournalStore(self.paths.state, home=self.paths.home).all())

        again = self.run_cutover()

        self.assertIsNone(again.txn_id)
        store = txn.JournalStore(self.paths.state, home=self.paths.home)
        self.assertEqual(len(store.all()), journals)

    def test_customized_clone_keeps_both_clones_and_reports(self):
        (self.fx.config / "othala.toml").write_text("custom\n")

        with self.assertLogs("othala.cutover", "WARNING") as logs:
            result = self.run_cutover()

        self.assertEqual([s.path for s in result.kept], [self.fx.config])
        self.assertIn("kept", logs.output[0])
        self.assertTrue((self.fx.config / ".git").is_dir())
        self.assertEqual((self.fx.config / "othala.toml").read_text(), "custom\n")
        # Linking agents beside a kept config would leave discovery half-moved.
        self.assertTrue((self.fx.agents / ".git").is_dir())
        self.assertTrue((self.bridge / "state.json").exists())
        self.assertFalse(self.fx.agents.with_suffix(".pre-monorepo").exists())
        self.assertIn(b"exec ", (self.bin / "othala").read_bytes())

    def test_failed_launcher_check_rolls_everything_back(self):
        def broken(_):
            raise CutoverError("the new launcher failed")

        with self.assertRaisesRegex(CutoverError, "rolled back"):
            self.run_cutover(check=broken)

        self.assertTrue((self.fx.config / ".git").is_dir())
        self.assertTrue((self.bridge / "state.json").exists())
        self.assertEqual((self.bin / "othala").read_bytes(), RUST)
        statuses = [
            j["status"]
            for j in txn.JournalStore(self.paths.state, home=self.paths.home).all()
        ]
        self.assertEqual(statuses, ["rolled-back"])

    def test_pending_transaction_refuses(self):
        store = txn.JournalStore(self.paths.state, home=self.paths.home)
        store.save(txn.new_journal("rust", "othala update", []), new=True)

        with self.assertRaisesRegex(CutoverError, "did not finish"):
            self.run_cutover()

        self.assertTrue((self.fx.config / ".git").is_dir())
        self.assertEqual((self.bin / "othala").read_bytes(), RUST)

    def test_existing_archive_is_never_overwritten(self):
        self.fx.config.with_suffix(".pre-monorepo").mkdir()

        self.run_cutover()

        self.assertTrue(
            (self.fx.config.with_suffix(".pre-monorepo.1") / ".git").is_dir()
        )

    def test_bash_era_launcher_link_is_replaced_and_restored(self):
        (self.bin / "othala").unlink()
        (self.bin / "othala").symlink_to("old-checkout/bin/othala")

        result = self.run_cutover()
        self.assertIn(b"exec ", (self.bin / "othala").read_bytes())
        txn.rollback(self.paths, result.txn_id)

        self.assertEqual(
            (self.bin / "othala").readlink().as_posix(), "old-checkout/bin/othala"
        )

    def test_fresh_machine_only_installs_the_launcher(self):
        for path in (self.fx.config, self.fx.agents):
            fixtures.subprocess.run(["rm", "-rf", str(path)], check=True)
        (self.bin / "othala").unlink()
        (self.bin / "oth").unlink()

        result = self.run_cutover()

        self.assertFalse(self.fx.config.exists())
        self.assertIn(b"exec ", (self.bin / "othala").read_bytes())
        txn.rollback(self.paths, result.txn_id)
        self.assertFalse((self.bin / "othala").exists())

    def test_dry_run_changes_nothing(self):
        result = self.run_cutover(dry_run=True)

        self.assertIsNone(result.txn_id)
        self.assertTrue((self.fx.config / ".git").is_dir())
        self.assertEqual((self.bin / "othala").read_bytes(), RUST)

    def test_staged_checkout_that_is_not_ours_refuses(self):
        (self.fx.checkout / "config/othala.toml").write_text("changed on disk\n")

        with self.assertRaisesRegex(CutoverError, "differs from HEAD"):
            self.run_cutover()

    def test_incompatible_target_refuses_before_changing_anything(self):
        self.require.side_effect = cutover.compat.CompatError("needs othala 9")

        with self.assertRaisesRegex(CutoverError, "needs othala 9"):
            self.run_cutover()

        self.assertTrue((self.fx.config / ".git").is_dir())
        self.assertEqual((self.bin / "othala").read_bytes(), RUST)

    def test_launcher_check_runs_the_installed_launcher(self):
        calls = []

        def run(paths, *argv):
            calls.append(argv)
            return mock.Mock(returncode=0, stdout="othala 0.23.0\n", stderr="")

        with mock.patch.object(cutover, "_run_launcher", run):
            cutover.check_launcher(self.paths)

        self.assertEqual(calls, [("self", "version"), ("root",)])

    def test_migration_errors_are_cutover_errors(self):
        with (
            mock.patch.object(
                cutover, "plan_migration", side_effect=MigrationError("no")
            ),
            self.assertRaisesRegex(CutoverError, "no"),
        ):
            self.run_cutover()


if __name__ == "__main__":
    unittest.main()
