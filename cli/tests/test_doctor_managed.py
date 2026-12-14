import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from othala.doctor import report as doctor
from othala.paths import Paths


class ManagedLauncher(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.checkout = root / "data/checkout"
        (self.checkout / "config").mkdir(parents=True)
        (self.checkout / ".git").mkdir()
        (self.checkout / "config/othala.toml").write_text(
            'cli = ">=0.23.0"\nschema = 11\n'
        )
        self.main = self.checkout / "cli/othala/__main__.py"
        self.main.parent.mkdir(parents=True)
        self.main.touch()
        base = Paths.from_env({"HOME": str(root / "home"), "OTHALA_ROOT": "/x"})
        self.paths = replace(
            base,
            root=str(self.checkout / "config"),
            managed_checkout=str(self.checkout),
        )

    def repo(self, paths, exe):
        section = doctor.Section("repo")
        doctor._repo(paths, section, exe)
        return [(f["level"], f["message"]) for f in section.findings]

    def test_running_from_the_managed_checkout_is_ok(self):
        findings = self.repo(self.paths, self.main)

        self.assertEqual([level for level, _ in findings], ["ok", "ok", "ok"])
        self.assertIn("managed checkout", findings[-1][1])

    def test_running_from_elsewhere_without_a_managed_checkout_still_warns(self):
        paths = replace(self.paths, managed_checkout=None)

        findings = self.repo(paths, self.main)

        self.assertEqual(findings[-1][0], "warn")
        self.assertIn("not ~/.local/bin", findings[-1][1].replace(str(paths.home), "~"))

    def test_running_from_another_checkout_still_warns(self):
        other = Path(self.paths.home) / "dev/othala/__main__.py"
        other.parent.mkdir(parents=True)
        other.touch()

        self.assertEqual(self.repo(self.paths, other)[-1][0], "warn")
