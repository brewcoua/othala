"""Hardware probe fixtures, generated files and Rust command parity."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from _twin import (
    BRIDGE,
    CLI,
    DISPLAY_3D,
    PCI_AMD,
    PCI_INTEL,
    PCI_NVIDIA,
    VGA,
    Machine,
    Side,
    Twins,
    needs_twin,
)

from othala import _txn_fs, hardware
from othala._txn_fs import TxnFs
from othala.paths import Paths

_MKINITCPIO = "mkinitcpio.conf.d/00-othala-hardware.conf"
_GRUB = "default/grub.hardware"
_ENV = ".config/environment.d/90-othala-hardware.conf"
_RUN = "hardware.run(paths, command, options)"


class HardwareFixtures(unittest.TestCase):
    def test_probe_uses_cpuinfo_and_pci_class_in_slot_order(self):
        pci = [
            ("0000:01:00.0", DISPLAY_3D, PCI_NVIDIA),
            ("0000:00:04.0", BRIDGE, PCI_INTEL),
            ("0000:00:02.0", VGA, PCI_AMD),
            ("0000:08:00.0", VGA, "0x1234"),
        ]
        side = Side(self, [], Machine(pci=pci))
        proc = side.root / "proc"
        proc.mkdir()
        (side.root / "cpuinfo").rename(proc / "cpuinfo")
        sysfs = side.root / "sys/bus/pci"
        sysfs.mkdir(parents=True)
        (side.root / "pci").rename(sysfs / "devices")
        with patch.dict("os.environ", side.env, clear=True):
            self.assertEqual(
                hardware.detect(side.root), hardware.Hardware("amd", ("amd", "nvidia"))
            )
            with patch.dict("os.environ", OTHALA_HARDWARE="intel-cpu"):
                self.assertEqual(hardware.detect(side.root), hardware.Hardware("intel"))

    def test_environment_matches_rust_snapshots_and_current_dropins(self):
        snapshots = CLI / "src/cmd/snapshots"
        for name, vendors in (
            ("mesa", ("amd",)),
            ("nvidia", ("nvidia",)),
            ("hybrid", ("amd", "nvidia")),
            ("two_mesa", ("amd", "intel")),
            ("no_gpu", ()),
        ):
            with self.subTest(name=name):
                snapshot = (
                    snapshots / f"othala__cmd__hardware__tests__environment_{name}.snap"
                )
                expected = snapshot.read_text().split("---\n", 2)[2]
                hw = hardware.Hardware("amd", vendors)
                self.assertEqual(hardware.environment_fragment(hw), expected)
        side = Side(self, [], Machine())
        hw = hardware.Hardware("amd", ("nvidia",))
        side.put(f"etc/{_GRUB}", hardware.grub_dropin(hw))
        with (
            patch.dict("os.environ", side.env, clear=True),
            patch.object(_txn_fs, "ETC", str(side.etc)),
        ):
            self.assertEqual(
                hardware.dropin_states(TxnFs(Paths.from_env()), hw),
                [(_MKINITCPIO, False), (_GRUB, True)],
            )


@needs_twin
class HardwareParity(unittest.TestCase):
    def test_arch_dry_run_scans_hybrid_and_plans_rebuilds_without_writes_to_etc(self):
        groups = {
            "cpu": {"amd": {"pacman": ["amd-ucode"]}},
            "gpu": {"amd": {"pacman": ["mesa"]}, "nvidia": {"pacman": ["nvidia"]}},
        }
        twins = Twins(
            self,
            Machine(
                pci=[
                    ("0000:00:02.0", VGA, PCI_AMD),
                    ("0000:01:00.0", DISPLAY_3D, PCI_NVIDIA),
                ],
                files={
                    f"repo/{hardware.HARDWARE_SETS}": json.dumps(groups),
                    "etc/mkinitcpio.conf.d/local.conf": "existing\n",
                },
            ),
        )
        rust = twins.rust.run("--dry-run", "--yes", "hardware")
        py = twins.python.platform("hardware", _RUN, "--dry-run", "--yes", "hardware")
        self.assertEqual(
            (rust.stdout, rust.stderr, rust.calls), (py.stdout, py.stderr, py.calls)
        )
        self.assertIn("amd-ucode mesa nvidia", py.stderr)
        self.assertEqual(twins.rust.tree(), twins.python.tree())
        self.assertEqual(twins.python.journals(), [])
        self.assertFalse((twins.python.home / _ENV).exists())
        self.assertTrue(
            Path(twins.python.home, ".cache/othala/hardware", _MKINITCPIO).is_file()
        )

    def test_arch_stub_installs_packages_then_rolls_back_a_failed_dropin(self):
        groups = {"gpu": {"amd": {"pacman": ["mesa", "mesa"]}}}
        twins = Twins(
            self,
            Machine(
                files={
                    f"repo/{hardware.HARDWARE_SETS}": json.dumps(groups),
                    f"etc/{_GRUB}": "machine config\n",
                },
            ),
        )
        rust = twins.rust.run("--yes", "hardware", code=1)
        py = twins.python.platform("hardware", _RUN, "--yes", "hardware", code=1)
        self.assertEqual((rust.stdout, rust.calls), (py.stdout, py.calls))
        self.assertIn("not a root-owned 0644 file", py.stderr)
        by_status = []
        for side in twins.sides:
            self.assertEqual(side.stubs.installed(), ["mesa"])
            self.assertEqual((side.etc / _GRUB).read_text(), "machine config\n")
            self.assertFalse((side.home / _ENV).exists())
            by_status.append({journal["status"]: journal for journal in side.journals()})
        self.assertEqual(by_status[0], by_status[1])
        self.assertEqual(set(by_status[0]), {"committed", "rolled-back"})

    def test_fedora_with_current_grub_commits_fragment_and_rolls_it_back(self):
        hw = hardware.Hardware("intel", ())
        twins = Twins(
            self,
            Machine(
                os_id="fedora",
                cpu="GenuineIntel",
                pci=[],
                files={
                    f"repo/{hardware.HARDWARE_SETS}": "{}",
                    f"etc/{_GRUB}": hardware.grub_dropin(hw),
                },
            ),
        )
        for side in twins.sides:
            (side.stubs.bin / "pacman").unlink()
        rust = twins.rust.run("hardware")
        py = twins.python.platform("hardware", _RUN, "hardware")
        self.assertEqual(
            (rust.stdout, rust.stderr, rust.calls), (py.stdout, py.stderr, py.calls)
        )
        self.assertEqual(twins.rust.journals(), twins.python.journals())
        self.assertEqual(twins.rust.tree(), twins.python.tree())
        self.assertEqual(
            (twins.python.home / _ENV).read_text(), hardware.environment_fragment(hw)
        )
        for side in twins.sides:
            (ident,) = side.txn_ids()
            side.run("--yes", "txn", "rollback", ident)
            self.assertFalse((side.home / _ENV).exists())
        self.assertEqual(twins.rust.journals(), twins.python.journals())
