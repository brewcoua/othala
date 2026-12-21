"""Hardware probe fixtures, generated files and the recorded command output."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from _twin import (
    BRIDGE,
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

from othala.machine import hardware
from othala.paths import Paths
from othala.txn import fs as _txn_fs
from othala.txn.fs import TxnFs

_MKINITCPIO = "mkinitcpio.conf.d/00-othala-hardware.conf"
_GRUB = "default/grub.hardware"
_ENV = ".config/environment.d/90-othala-hardware.conf"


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

    def _acpi(self, root: Path, name: str, modalias: str, node: str | None) -> Path:
        device = root / "sys/bus/acpi/devices" / name
        device.mkdir(parents=True)
        (device / "modalias").write_text(modalias + "\n")
        if node is None:
            return device
        physical = root / "sys/devices/platform" / node
        physical.mkdir(parents=True)
        (device / "physical_node").symlink_to(physical)
        return physical

    def _gpio(self, root: Path, name: str, module: str, loadable: bool) -> None:
        physical = self._acpi(root, f"{name}:00", f"acpi:{name}:", f"{name}:00")
        (physical / "gpiochip0").mkdir()
        sysmodule = root / "sys/module" / module
        sysmodule.mkdir(parents=True)
        if loadable:
            (sysmodule / "initstate").write_text("live\n")
        driver = root / "sys/bus/platform/drivers" / name
        driver.mkdir(parents=True)
        (driver / "module").symlink_to(sysmodule)
        (physical / "driver").symlink_to(driver)

    def test_i2c_hid_touchpad_takes_its_driver_and_loadable_gpio_driver_early(self):
        side = Side(self, [], Machine())
        root = side.root
        self._gpio(root, "INT34C5", "pinctrl_tigerlake", loadable=True)
        self._gpio(root, "AMDI0030", "pinctrl_amd", loadable=False)
        self._acpi(root, "TPD1:00", "acpi:TPD1:PNP0C50:", None)
        self.assertEqual(hardware.early_touchpad(root), ())
        self._acpi(root, "SYNA329D:00", "acpi:SYNA329D:PNP0C50:", "i2c-SYNA329D:00")
        self.assertEqual(
            hardware.early_touchpad(root), ("pinctrl_tigerlake", "i2c_hid_acpi")
        )
        with patch.dict("os.environ", OTHALA_HARDWARE="intel-cpu,intel-gpu"):
            hw = hardware.detect(root)
        self.assertEqual(
            hw,
            hardware.Hardware(
                "intel", ("intel",), ("pinctrl_tigerlake", "i2c_hid_acpi")
            ),
        )
        self.assertEqual(str(hw), "Intel CPU, Intel GPU")
        self.assertTrue(
            hardware.mkinitcpio_dropin(hw).endswith(
                "MODULES+=(pinctrl_tigerlake i2c_hid_acpi)\n"
            )
        )
        self.assertIn("MODULES+=(i915)\n", hardware.mkinitcpio_dropin(hw))
        self.assertNotIn(
            "pinctrl", hardware.mkinitcpio_dropin(hardware.Hardware("intel"))
        )

    def test_environment_matches_the_recorded_fragments_and_current_dropins(self):
        fragments = Path(__file__).resolve().parent / "fixtures/hardware"
        for name, vendors in (
            ("mesa", ("amd",)),
            ("nvidia", ("nvidia",)),
            ("hybrid", ("amd", "nvidia")),
            ("two_mesa", ("amd", "intel")),
            ("no_gpu", ()),
        ):
            with self.subTest(name=name):
                expected = (fragments / f"environment_{name}.txt").read_text()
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
        recorded = twins.recorded.run("--dry-run", "--yes", "hardware")
        py = twins.python.run("--dry-run", "--yes", "hardware")
        self.assertEqual(
            (recorded.stdout, recorded.stderr, recorded.calls),
            (py.stdout, py.stderr, py.calls),
        )
        self.assertIn("amd-ucode mesa nvidia", py.stderr)
        self.assertEqual(twins.recorded.tree(), twins.python.tree())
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
        recorded = twins.recorded.run("--yes", "hardware", code=1)
        py = twins.python.run("--yes", "hardware", code=1)
        self.assertEqual((recorded.stdout, recorded.calls), (py.stdout, py.calls))
        self.assertIn("not a root-owned 0644 file", py.stderr)
        side = twins.python
        self.assertEqual(side.stubs.installed(), ["mesa"])
        self.assertEqual((side.etc / _GRUB).read_text(), "machine config\n")
        self.assertFalse((side.home / _ENV).exists())
        by_status = [
            {journal["status"]: journal for journal in side.journals()}
            for side in (twins.recorded, twins.python)
        ]
        self.assertEqual(by_status[0], by_status[1])
        self.assertEqual(set(by_status[0]), {"committed", "rolled-back"})
