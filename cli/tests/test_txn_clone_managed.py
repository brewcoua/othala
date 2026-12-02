import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from othala.paths import Paths
from othala.txn import engine as txn

URL = "https://example.test/agents.git"


class CloneIntoManagedCheckout(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = root / "home"
        self.checkout = root / "checkout"
        (self.checkout / "agents").mkdir(parents=True)
        (self.home / ".local/share/othala").mkdir(parents=True)
        self.base = replace(
            Paths.from_env({"HOME": str(self.home), "OTHALA_ROOT": str(root / "x")}),
            state=str(root / "state"),
        )
        self.op = {
            "op": "clone_into",
            "url": URL,
            "dest": {"root": "home", "rel": ".local/share/othala/agents"},
        }

    def dry_run(self, paths):
        return txn.run(paths, "pkg", "test", [self.op], dry_run=True)

    def test_a_link_into_the_managed_checkout_is_already_cloned(self):
        (self.home / ".local/share/othala/agents").symlink_to(self.checkout / "agents")
        managed = replace(self.base, managed_checkout=str(self.checkout))

        self.assertEqual(self.dry_run(managed).skipped, 1)

    def test_the_same_link_without_a_managed_checkout_is_refused(self):
        (self.home / ".local/share/othala/agents").symlink_to(self.checkout / "agents")

        with self.assertRaisesRegex(txn.TxnError, "not a directory"):
            self.dry_run(self.base)

    def test_a_link_elsewhere_is_still_refused_with_a_managed_checkout(self):
        other = self.home / "other"
        other.mkdir()
        (self.home / ".local/share/othala/agents").symlink_to(other)
        managed = replace(self.base, managed_checkout=str(self.checkout))

        with self.assertRaisesRegex(txn.TxnError, "not a directory"):
            self.dry_run(managed)

    def test_an_absent_dest_is_still_cloned_with_a_managed_checkout(self):
        managed = replace(self.base, managed_checkout=str(self.checkout))

        self.assertEqual(self.dry_run(managed).skipped, 0)

    def test_update_does_not_pull_a_link_into_the_managed_checkout(self):
        # `othala update` fast-forwards the same dest; the checkout moves it instead.
        (self.home / ".local/share/othala/agents").symlink_to(self.checkout / "agents")
        managed = replace(self.base, managed_checkout=str(self.checkout))
        pull = {"op": "pull_in", "dest": self.op["dest"]}

        self.assertEqual(
            txn.run(managed, "recipe", "test", [pull], dry_run=True).skipped, 1
        )
