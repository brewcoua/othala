"""Unit and integration tests for the Arch Linux live-ISO installer."""

from __future__ import annotations

import contextlib
import fcntl
import io
import json
import os
import pty
import re
import select
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

from othala.installer import __main__ as installer_main
from othala.installer import detect, execute, plan, prompt_flow

TESTS_DIR = Path(__file__).resolve().parent
CLI_DIR = TESTS_DIR.parent
REPO_ROOT = CLI_DIR.parent
CONFIG_ROOT = REPO_ROOT / "config"

ENTER, ESC, CTRL_C, BACKSPACE = b"\r", b"\x1b", b"\x03", b"\x7f"


def _sample_whole_luks_plan(**overrides: Any) -> plan.InstallPlan:
    base = plan.InstallPlan(
        disk_mode="whole",
        target_disk="/dev/nvme0n1",
        efi_partition="/dev/nvme0n1p1",
        format_efi=True,
        root_partition="/dev/nvme0n1p2",
        luks=True,
        luks_discard=True,
        filesystem="btrfs",
        swap_size="4G",
        hostname="thurisaz",
        profile="laptop",
        timezone="Europe/Paris",
        locale="en_US.UTF-8",
        keymap="fr",
        username="brewen",
        root_password_mode="same",
        reflector_country=None,
        cpu_vendor="amd",
        modules=None,
        othala_source="https://github.com/brewcoua/othala.git",
        othala_ref="master",
    )
    return replace(base, **overrides)


def _sample_custom_ext4_plan(**overrides: Any) -> plan.InstallPlan:
    base = plan.InstallPlan(
        disk_mode="custom",
        target_disk="/dev/sda",
        efi_partition="/dev/sda1",
        format_efi=False,
        root_partition="/dev/sda4",
        luks=False,
        luks_discard=False,
        filesystem="ext4",
        swap_size=None,
        hostname="archbox",
        profile="desktop",
        timezone="UTC",
        locale="en_US.UTF-8",
        keymap="us",
        username="alice",
        root_password_mode="locked",
        reflector_country=None,
        cpu_vendor="intel",
        modules=("base", "starship", "plasma"),
        othala_source=str(REPO_ROOT),
        othala_ref="master",
    )
    return replace(base, **overrides)


def _switches(pid: int) -> int:
    try:
        with open(f"/proc/{pid}/status", encoding="utf-8") as status:
            for line in status:
                if line.startswith("voluntary_ctxt_switches"):
                    return int(line.split()[1])
    except OSError:
        pass
    return -1


def _waiting_for_a_key(pid: int, since: int) -> bool:
    try:
        with open(f"/proc/{pid}/wchan", encoding="utf-8") as wchan:
            return wchan.read() == "wait_woken" and _switches(pid) > since
    except OSError:
        return False


def _run_prompt_in_pty(code: str, keys: list[bytes]) -> tuple[int, bytes]:
    """Run a Python snippet driving `othala.ui.prompt` inside a pseudo-terminal."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": str(CLI_DIR),
        "NO_COLOR": "1",
        "TERM": "xterm-256color",
    }
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
    process = subprocess.Popen(
        [sys.executable, "-B", "-c", code],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env=env,
        cwd=CLI_DIR,
        close_fds=True,
    )
    os.close(slave)
    out = b""

    def drain() -> bool:
        nonlocal out
        while select.select([master], [], [], 0)[0]:
            try:
                chunk = os.read(master, 4096)
            except OSError:
                return False
            if not chunk:
                return False
            out += chunk
        return True

    def settle(since: int) -> None:
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            before = len(out)
            if select.select([master], [], [], 0.005)[0] and not drain():
                return
            if process.poll() is not None:
                drain()
                return
            if len(out) == before and _waiting_for_a_key(process.pid, since):
                drain()
                return

    try:
        settle(-1)
        for key in keys:
            since = _switches(process.pid)
            os.write(master, key)
            settle(since)
        try:
            process.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise AssertionError(f"prompt process hung: {out!r}") from None
        drain()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        os.close(master)
    return process.returncode, out


class StdlibIsolationTests(unittest.TestCase):
    def test_installer_and_prompt_import_under_isolated_stdlib_only_python(
        self,
    ) -> None:
        script = (
            "import sys\n"
            f"sys.path.insert(0, {str(CLI_DIR)!r})\n"
            "import othala.installer\n"
            "import othala.installer.detect\n"
            "import othala.installer.plan\n"
            "import othala.installer.prompt_flow\n"
            "import othala.installer.execute\n"
            "import othala.installer.__main__\n"
            "import othala.ui.prompt\n"
            "forbidden = {'click', 'jinja2', 'tomlkit'} & set(sys.modules)\n"
            "assert not forbidden, f'unexpected third-party imports: {forbidden}'\n"
            "print('STDLIB_OK')\n"
        )
        proc = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", script],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        self.assertEqual(proc.stdout.strip(), "STDLIB_OK")


class DetectTests(unittest.TestCase):
    def test_is_live_iso_and_is_uefi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(detect.is_live_iso(root))
            self.assertFalse(detect.is_uefi(root))

            (root / "run/archiso").mkdir(parents=True)
            (root / "sys/firmware/efi/efivars").mkdir(parents=True)
            self.assertTrue(detect.is_live_iso(root))
            self.assertTrue(detect.is_uefi(root))

    def test_live_boot_disk_variants(self) -> None:
        cases = [
            (
                "btrfs_subvol_suffix",
                "/dev/sdb1[/@archiso]\n",
                "sdb\n",
                None,
                "/dev/sdb",
            ),
            ("nvme_partition", "/dev/nvme0n1p1\n", "nvme0n1\n", None, "/dev/nvme0n1"),
            ("sata_partition", "/dev/sda1\n", "sda\n", None, "/dev/sda"),
            ("whole_disk_fallback", "/dev/sdc\n", "\n", "sdc\n", "/dev/sdc"),
        ]
        for label, findmnt_out, pkname_out, name_out, expected in cases:
            with self.subTest(label=label):
                calls: list[list[str]] = []

                def fake_run(
                    argv: list[str],
                    *,
                    _calls: list[list[str]] = calls,
                    _findmnt: str = findmnt_out,
                    _pkname: str = pkname_out,
                    _name: str | None = name_out,
                    **_kwargs: Any,
                ) -> subprocess.CompletedProcess[str]:
                    _calls.append(list(argv))
                    if argv[0] == "findmnt":
                        return subprocess.CompletedProcess(argv, 0, _findmnt, "")
                    if argv[:3] == ["lsblk", "-no", "PKNAME"]:
                        return subprocess.CompletedProcess(argv, 0, _pkname, "")
                    if argv[:3] == ["lsblk", "-no", "NAME"]:
                        return subprocess.CompletedProcess(argv, 0, _name or "", "")
                    raise AssertionError(f"unexpected command: {argv}")

                self.assertEqual(detect.live_boot_disk(run=fake_run), expected)
                # Ensure `[subvol]` suffix was stripped before calling lsblk.
                self.assertNotIn("[", calls[1][-1])

    def test_live_boot_disk_missing_mount_or_oserror(self) -> None:
        def missing_run(
            argv: list[str], **_kwargs: Any
        ) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(argv, 1, "", "not found")

        self.assertIsNone(detect.live_boot_disk(run=missing_run))

        def oserror_run(
            argv: list[str], **_kwargs: Any
        ) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("findmnt missing")

        self.assertIsNone(detect.live_boot_disk(run=oserror_run))

    def test_parse_lsblk_filtering_coercion_and_children(self) -> None:
        raw = json.dumps(
            {
                "blockdevices": [
                    {
                        "name": "loop0",
                        "path": "/dev/loop0",
                        "size": 100,
                        "type": "disk",
                    },
                    {
                        "name": "zram0",
                        "path": "/dev/zram0",
                        "size": 100,
                        "type": "disk",
                    },
                    {
                        "name": "sr0",
                        "path": "/dev/sr0",
                        "size": 100,
                        "type": "disk",
                    },
                    {
                        "name": "sdb",
                        "path": "/dev/sdb",
                        "size": 16_000_000_000,
                        "model": "Live USB",
                        "tran": "usb",
                        "rm": True,
                        "rota": False,
                        "type": "disk",
                    },
                    {
                        "name": "nvme0n1",
                        "path": "/dev/nvme0n1",
                        "size": "512110190592",
                        "model": "Samsung 980",
                        "tran": "NVME",
                        "rm": 0,
                        "rota": "0",
                        "type": "disk",
                        "children": [
                            {
                                "name": "nvme0n1p1",
                                "path": "/dev/nvme0n1p1",
                                "size": 1073741824,
                                "type": "part",
                                "fstype": "vfat",
                                "label": "EFI",
                                "partlabel": "EFI System",
                                "mountpoint": "/boot",
                            },
                            {
                                "name": "nvme0n1p2",
                                "size": 511000000000,
                                "type": "part",
                                "fstype": "crypto_LUKS",
                                "label": None,
                                "partlabel": "Linux",
                                "mountpoint": None,
                                "children": [
                                    {
                                        "name": "cryptroot",
                                        "type": "crypt",
                                        "size": 510900000000,
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "name": "sda",
                        "path": "/dev/sda",
                        "size": 2_000_000_000_000,
                        "model": "WD Red",
                        "tran": "sata",
                        "rm": "false",
                        "rota": "yes",
                        "type": "disk",
                    },
                    {
                        "name": "sdc",
                        "path": "/dev/sdc",
                        "size": 32_000_000_000,
                        "model": "Backup Stick",
                        "tran": "usb",
                        "rm": "true",
                        "rota": 1,
                        "type": "disk",
                    },
                    {
                        "name": "sdd",
                        "path": "/dev/sdd",
                        "size": 64_000_000_000,
                        "model": "Card",
                        "tran": "mmc",
                        "rm": "1",
                        "rota": False,
                        "type": "disk",
                    },
                ]
            }
        )
        disks = detect.parse_lsblk(raw, exclude_disk="/dev/sdb")
        self.assertEqual([d.name for d in disks], ["nvme0n1", "sda", "sdc", "sdd"])

        nvme, sda, sdc, sdd = disks
        self.assertEqual(nvme.size, 512110190592)
        self.assertEqual(nvme.tran, "nvme")
        self.assertFalse(nvme.rm)
        self.assertFalse(nvme.rota)
        self.assertEqual(len(nvme.partitions), 2)
        self.assertEqual(nvme.partitions[0].path, "/dev/nvme0n1p1")
        self.assertEqual(nvme.partitions[0].fstype, "vfat")
        self.assertEqual(nvme.partitions[1].path, "/dev/nvme0n1p2")
        self.assertEqual(nvme.partitions[1].label, "")

        self.assertFalse(sda.rm)
        self.assertTrue(sda.rota)

        self.assertTrue(sdc.rm)
        self.assertTrue(sdc.rota)

        self.assertTrue(sdd.rm)
        self.assertFalse(sdd.rota)

        usbs = detect.removable_usb_disks(disks)
        self.assertEqual([d.name for d in usbs], ["sdc", "sdd"])

    def test_removable_usb_disks_by_tran_even_when_rm_false(self) -> None:
        usb_non_rm = detect.Disk(
            name="sde",
            path="/dev/sde",
            size=100,
            model="USB SSD",
            tran="usb",
            rm=False,
            rota=False,
            partitions=(),
        )
        internal = detect.Disk(
            name="nvme0n1",
            path="/dev/nvme0n1",
            size=100,
            model="NVMe",
            tran="nvme",
            rm=False,
            rota=False,
            partitions=(),
        )
        self.assertEqual(
            detect.removable_usb_disks([internal, usb_non_rm]), [usb_non_rm]
        )

    def test_partition_path(self) -> None:
        self.assertEqual(detect.partition_path("/dev/nvme0n1", 1), "/dev/nvme0n1p1")
        self.assertEqual(detect.partition_path("/dev/nvme0n1", 2), "/dev/nvme0n1p2")
        self.assertEqual(detect.partition_path("/dev/mmcblk0", 1), "/dev/mmcblk0p1")
        self.assertEqual(detect.partition_path("/dev/loop0", 3), "/dev/loop0p3")
        self.assertEqual(detect.partition_path("/dev/sda", 1), "/dev/sda1")
        self.assertEqual(detect.partition_path("/dev/vda", 2), "/dev/vda2")

    def test_format_size(self) -> None:
        self.assertEqual(detect.format_size(0), "0 B")
        self.assertEqual(detect.format_size(512), "512 B")
        self.assertEqual(detect.format_size(1024), "1.0 KiB")
        self.assertEqual(detect.format_size(1024**2), "1.0 MiB")
        self.assertEqual(detect.format_size(512 * 1024**3), "512.0 GiB")
        self.assertEqual(detect.format_size(2 * 1024**4), "2.0 TiB")

    def test_probe_hardware_cpu_gpu_and_chassis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Empty sysfs/procfs -> unknown CPU, no GPUs, desktop
            self.assertEqual(
                detect.probe_hardware(root),
                detect.HardwareProbe(cpu=None, gpus=(), chassis="desktop"),
            )

            # AMD CPU + Intel/NVIDIA GPUs + non-GPU PCI device + BAT0 -> laptop
            (root / "proc").mkdir(parents=True)
            (root / "proc/cpuinfo").write_text(
                "processor\t: 0\nvendor_id\t: AuthenticAMD\n", encoding="utf-8"
            )
            pci = root / "sys/bus/pci/devices"
            for addr, klass, vendor in (
                ("0000:00:02.0", "0x030000\n", "0x8086\n"),
                ("0000:01:00.0", "0x030200\n", "0x10de\n"),
                ("0000:02:00.0", "0x020000\n", "0x8086\n"),  # NIC, ignored
            ):
                dev = pci / addr
                dev.mkdir(parents=True)
                (dev / "class").write_text(klass, encoding="utf-8")
                (dev / "vendor").write_text(vendor, encoding="utf-8")
            (root / "sys/class/power_supply/BAT0").mkdir(parents=True)

            probe = detect.probe_hardware(root)
            self.assertEqual(probe.cpu, "amd")
            self.assertEqual(probe.gpus, ("intel", "nvidia"))
            self.assertEqual(probe.chassis, "laptop")

        # Intel CPU + AMD GPU + chassis_type=10 (no BAT0) -> laptop
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "proc").mkdir(parents=True)
            (root / "proc/cpuinfo").write_text(
                "vendor_id : GenuineIntel\n", encoding="utf-8"
            )
            dev = root / "sys/bus/pci/devices/0000:03:00.0"
            dev.mkdir(parents=True)
            (dev / "class").write_text("0x030000\n", encoding="utf-8")
            (dev / "vendor").write_text("0x1002\n", encoding="utf-8")
            dmi = root / "sys/class/dmi/id"
            dmi.mkdir(parents=True)
            (dmi / "chassis_type").write_text("10\n", encoding="utf-8")

            probe = detect.probe_hardware(root)
            self.assertEqual(probe.cpu, "intel")
            self.assertEqual(probe.gpus, ("amd",))
            self.assertEqual(probe.chassis, "laptop")

            # Desktop chassis_type=3
            (dmi / "chassis_type").write_text("3\n", encoding="utf-8")
            self.assertEqual(detect.probe_hardware(root).chassis, "desktop")

    def test_read_iwd_credentials_plain_hex_and_errors(self) -> None:
        psk_a = "A" * 64
        psk_b = "0123456789abcdef" * 4
        with tempfile.TemporaryDirectory() as tmp:
            iwd = Path(tmp) / "iwd"
            # Missing directory -> empty list
            self.assertEqual(detect.read_iwd_credentials(iwd), [])
            iwd.mkdir()

            # Plain SSID
            (iwd / "HomeNet.psk").write_text(
                f"# comment\n[Settings]\nAutoConnect=true\n[Security]\nPreSharedKey={psk_a}\n",
                encoding="utf-8",
            )
            # Hex-encoded SSID ("My Wi-Fi 5G")
            ssid_hex = b"My Wi-Fi 5G".hex()
            (iwd / f"={ssid_hex}.psk").write_text(
                f"[Security]\nPreSharedKey = {psk_b}\n",
                encoding="utf-8",
            )
            # WPA3-SAE network (Passphrase only, preserves exact spaces)
            (iwd / "SaeOnly.psk").write_text(
                "[Security]\nPassphrase=my wpa3 pass \n",
                encoding="utf-8",
            )
            # WPA2/WPA3 transition (both present -> prefers PreSharedKey as wpa-psk)
            (iwd / "Transition.psk").write_text(
                f"[Security]\nPassphrase=clearpass\nPreSharedKey={psk_b}\n",
                encoding="utf-8",
            )
            # Invalid files that must be skipped
            (iwd / "ShortKey.psk").write_text(
                "[Security]\nPreSharedKey=deadbeef\n", encoding="utf-8"
            )
            (iwd / "EmptyPass.psk").write_text(
                "[Security]\nPassphrase=\n", encoding="utf-8"
            )
            (iwd / "WrongSection.psk").write_text(
                f"[Settings]\nPreSharedKey={psk_b}\nPassphrase=secret\n",
                encoding="utf-8",
            )
            (iwd / "=fffe.psk").write_text(
                f"[Security]\nPreSharedKey={psk_b}\n", encoding="utf-8"
            )
            (iwd / "ignored.txt").write_text(
                f"[Security]\nPreSharedKey={psk_b}\n", encoding="utf-8"
            )

            unreadable = iwd / "Locked.psk"
            unreadable.write_text(
                f"[Security]\nPreSharedKey={psk_b}\n", encoding="utf-8"
            )
            if os.geteuid() != 0:
                unreadable.chmod(0o000)
            try:
                creds = detect.read_iwd_credentials(iwd)
            finally:
                if os.geteuid() != 0:
                    unreadable.chmod(0o600)

            by_ssid = {c.ssid: c for c in creds}
            self.assertEqual(
                by_ssid["HomeNet"],
                detect.WifiCredential(
                    ssid="HomeNet", psk=psk_a.lower(), key_mgmt="wpa-psk"
                ),
            )
            self.assertEqual(
                by_ssid["My Wi-Fi 5G"],
                detect.WifiCredential(
                    ssid="My Wi-Fi 5G", psk=psk_b, key_mgmt="wpa-psk"
                ),
            )
            self.assertEqual(
                by_ssid["SaeOnly"],
                detect.WifiCredential(
                    ssid="SaeOnly", psk="my wpa3 pass ", key_mgmt="sae"
                ),
            )
            self.assertEqual(
                by_ssid["Transition"],
                detect.WifiCredential(ssid="Transition", psk=psk_b, key_mgmt="wpa-psk"),
            )
            self.assertNotIn("ShortKey", by_ssid)
            self.assertNotIn("EmptyPass", by_ssid)
            self.assertNotIn("WrongSection", by_ssid)
            if os.geteuid() != 0:
                self.assertNotIn("Locked", by_ssid)

    def test_discover_modules_against_real_config_directory(self) -> None:
        choices = detect.discover_modules(CONFIG_ROOT)
        self.assertGreater(len(choices), 5)
        names = {m.name for m in choices}
        self.assertTrue({"base", "snapper", "plasma", "starship"} <= names)

        # Layers appear in strict system -> desktop -> tools order.
        layer_order = {"system": 0, "desktop": 1, "tools": 2}
        indices = [layer_order[m.layer] for m in choices]
        self.assertEqual(indices, sorted(indices))
        for choice in choices:
            self.assertTrue(choice.label)
            self.assertIsInstance(choice.requires, tuple)


class PlanTests(unittest.TestCase):
    def test_pacstrap_packages_matrix(self) -> None:
        for fs in ("btrfs", "ext4"):
            for luks in (True, False):
                for cpu in ("amd", "intel", None):
                    for profile in ("laptop", "desktop"):
                        with self.subTest(fs=fs, luks=luks, cpu=cpu, profile=profile):
                            p = _sample_whole_luks_plan(
                                filesystem=fs,
                                luks=luks,
                                cpu_vendor=cpu,
                                profile=profile,
                            )
                            pkgs = plan.pacstrap_packages(p)
                            for req in (
                                "base",
                                "linux-lts",
                                "linux",
                                "linux-firmware",
                                "grub",
                                "efibootmgr",
                                "sudo",
                                "networkmanager",
                                "git",
                                "base-devel",
                                "uv",
                            ):
                                self.assertIn(req, pkgs)
                            self.assertEqual("amd-ucode" in pkgs, cpu == "amd")
                            self.assertEqual("intel-ucode" in pkgs, cpu == "intel")
                            self.assertEqual("cryptsetup" in pkgs, luks)
                            self.assertEqual("btrfs-progs" in pkgs, fs == "btrfs")
                            self.assertEqual("snapper" in pkgs, fs == "btrfs")
                            # GPU drivers belong to Phase 2 (`system/hardware`), not pacstrap.
                            for gpu_pkg in (
                                "nvidia",
                                "nvidia-dkms",
                                "mesa",
                                "vulkan-radeon",
                            ):
                                self.assertNotIn(gpu_pkg, pkgs)

    def test_mkinitcpio_hooks_and_patching(self) -> None:
        luks_hooks = plan.render_mkinitcpio_hooks(_sample_whole_luks_plan(luks=True))
        plain_hooks = plan.render_mkinitcpio_hooks(_sample_whole_luks_plan(luks=False))
        self.assertIn("sd-encrypt", luks_hooks)
        self.assertIn("systemd", luks_hooks)
        self.assertIn("sd-vconsole", luks_hooks)
        self.assertNotIn("sd-encrypt", plain_hooks)

        original = (
            "# HOOKS=(base udev autodetect)\n"
            "MODULES=()\n"
            "HOOKS=(base udev autodetect filesystems fsck)\n"
            "# trailing comment\n"
        )
        patched = plan.patch_mkinitcpio_conf(
            original, _sample_whole_luks_plan(luks=True)
        )
        self.assertIn("# HOOKS=(base udev autodetect)\n", patched)
        self.assertIn(luks_hooks + "\n", patched)
        self.assertNotIn("HOOKS=(base udev autodetect filesystems fsck)", patched)

        # Appends when no uncommented HOOKS=(...) line exists.
        appended = plan.patch_mkinitcpio_conf(
            "MODULES=()\n", _sample_whole_luks_plan(luks=False)
        )
        self.assertTrue(appended.endswith(plain_hooks + "\n"))

    def test_crypttab_and_small_renderers(self) -> None:
        p_discard = _sample_whole_luks_plan(
            luks=True, luks_discard=True, luks_name="cryptroot"
        )
        p_nodiscard = _sample_whole_luks_plan(
            luks=True, luks_discard=False, luks_name="vault"
        )

        ct_on = plan.render_crypttab("1111-2222", p_discard)
        ct_off = plan.render_crypttab("1111-2222", p_nodiscard)
        self.assertIn(
            "cryptroot  UUID=1111-2222  none  x-initrd.attach,discard\n", ct_on
        )
        self.assertIn("vault  UUID=1111-2222  none  x-initrd.attach\n", ct_off)
        self.assertNotIn("discard", ct_off)

        self.assertEqual(
            plan.render_snapshots_fstab_line("UUID=abcd"),
            "UUID=abcd  /.snapshots  btrfs  rw,noatime,compress=zstd,subvol=@snapshots  0 0\n",
        )
        hosts = plan.render_hosts("thurisaz")
        self.assertIn("127.0.0.1  localhost\n", hosts)
        self.assertIn("::1        localhost\n", hosts)
        self.assertIn("127.0.1.1  thurisaz.localdomain thurisaz\n", hosts)
        self.assertEqual(plan.render_locale_conf("en_US.UTF-8"), "LANG=en_US.UTF-8\n")
        self.assertEqual(plan.render_vconsole_conf("fr"), "KEYMAP=fr\n")
        self.assertEqual(plan.render_sudoers_wheel(), "%wheel ALL=(ALL:ALL) ALL\n")

    def test_patch_grub_default(self) -> None:
        expected_line = 'GRUB_TOP_LEVEL="/boot/vmlinuz-linux-lts"'

        # Replaces commented GRUB_TOP_LEVEL
        commented = 'GRUB_DEFAULT=0\n#GRUB_TOP_LEVEL="/boot/vmlinuz-linux"\n'
        out1 = plan.patch_grub_default(commented)
        self.assertIn(expected_line + "\n", out1)
        self.assertNotIn("#GRUB_TOP_LEVEL", out1)
        self.assertNotIn("GRUB_ENABLE_CRYPTODISK", out1)

        # Replaces existing uncommented GRUB_TOP_LEVEL
        uncommented = 'GRUB_DEFAULT=0\nGRUB_TOP_LEVEL="/boot/vmlinuz-linux"\n'
        out_uncommented = plan.patch_grub_default(uncommented)
        self.assertEqual(out_uncommented, f"GRUB_DEFAULT=0\n{expected_line}\n")
        self.assertNotIn("GRUB_ENABLE_CRYPTODISK", out_uncommented)

        # Inserts after GRUB_DEFAULT when GRUB_TOP_LEVEL absent
        no_top = "GRUB_DEFAULT=0\nGRUB_TIMEOUT=5\n"
        out2 = plan.patch_grub_default(no_top)
        self.assertEqual(out2, f"GRUB_DEFAULT=0\n{expected_line}\nGRUB_TIMEOUT=5\n")
        self.assertNotIn("GRUB_ENABLE_CRYPTODISK", out2)

        # Appends when neither present
        out3 = plan.patch_grub_default("GRUB_TIMEOUT=5\n")
        self.assertEqual(out3, f"GRUB_TIMEOUT=5\n{expected_line}\n")
        self.assertNotIn("GRUB_ENABLE_CRYPTODISK", out3)

    def test_nmconnection_render_and_filename(self) -> None:
        cred = detect.WifiCredential(ssid="Cafe Wifi / 5G", psk="a" * 64)
        self.assertEqual(
            plan.nmconnection_filename(cred.ssid), "Cafe-Wifi-5G.nmconnection"
        )
        self.assertEqual(plan.nmconnection_filename("!!!"), "wifi.nmconnection")

        body = plan.render_nmconnection(cred, "00000000-0000-0000-0000-000000000001")
        self.assertIn("id=Cafe Wifi / 5G\n", body)
        self.assertIn("uuid=00000000-0000-0000-0000-000000000001\n", body)
        self.assertIn("ssid=Cafe Wifi / 5G\n", body)
        self.assertIn(f"psk={'a' * 64}\n", body)
        self.assertIn("key-mgmt=wpa-psk\n", body)

        sae_cred = detect.WifiCredential(
            ssid="Home WPA3", psk="wpa3-passphrase", key_mgmt="sae"
        )
        sae_body = plan.render_nmconnection(
            sae_cred, "00000000-0000-0000-0000-000000000002"
        )
        self.assertIn("key-mgmt=sae\n", sae_body)
        self.assertIn("psk=wpa3-passphrase\n", sae_body)

    def test_render_local_toml_all_module_cases(self) -> None:
        # modules=None -> omit [modules]
        toml_all = plan.render_local_toml(_sample_whole_luks_plan(modules=None))
        self.assertIn('hostname = "thurisaz"\n', toml_all)
        self.assertIn('profile = "laptop"\n', toml_all)
        self.assertNotIn("[modules]", toml_all)

        # subset including snapper -> omit [modules]
        toml_with_snapper = plan.render_local_toml(
            _sample_whole_luks_plan(modules=("starship", "snapper"))
        )
        self.assertNotIn("[modules]", toml_with_snapper)

        # ext4 / subset without snapper -> seed empty enabled list
        toml_ext4 = plan.render_local_toml(
            _sample_custom_ext4_plan(modules=("base", "starship"))
        )
        self.assertIn("[modules]\nenabled = []\n", toml_ext4)

        # empty modules tuple -> seed empty enabled list
        toml_empty = plan.render_local_toml(_sample_whole_luks_plan(modules=()))
        self.assertIn("[modules]\nenabled = []\n", toml_empty)

    def test_render_resume_json(self) -> None:
        doc_luks = json.loads(plan.render_resume_json(_sample_whole_luks_plan()))
        self.assertEqual(doc_luks["username"], "brewen")
        self.assertIsNone(doc_luks["modules"])
        self.assertTrue(doc_luks["luks"])
        self.assertEqual(doc_luks["luks_header_backup"], "/root/cryptroot-header.img")

        doc_plain = json.loads(plan.render_resume_json(_sample_custom_ext4_plan()))
        self.assertEqual(doc_plain["modules"], ["base", "starship", "plasma"])
        self.assertFalse(doc_plain["luks"])
        self.assertIsNone(doc_plain["luks_header_backup"])

    def test_render_resume_script_variants_and_shellcheck(self) -> None:
        scripts: list[tuple[str, str]] = []

        # 1. GitHub URL + LUKS + all modules (None)
        gh_luks = plan.render_resume_script(
            _sample_whole_luks_plan(
                othala_source="https://github.com/brewcoua/othala.git",
                othala_ref="master",
                modules=None,
                luks=True,
            )
        )
        scripts.append(("gh_luks_all", gh_luks))
        self.assertIn(
            "https://raw.githubusercontent.com/brewcoua/othala/master/install.sh",
            gh_luks,
        )
        self.assertIn('"$HOME/.local/bin/othala" setup --yes || return 1', gh_luks)
        self.assertIn("cryptroot-header.img", gh_luks)

        # 2. Local repo source + unencrypted + non-empty modules
        local_plain = plan.render_resume_script(
            _sample_custom_ext4_plan(
                othala_source="/srv/othala",
                othala_ref="dev",
                modules=("base", "starship"),
                luks=False,
            )
        )
        scripts.append(("local_plain_subset", local_plain))
        self.assertNotIn("curl ", local_plain)
        self.assertIn("sh '/srv/othala/install.sh' || return 1", local_plain)
        self.assertIn("--modules 'base,starship'", local_plain)
        self.assertNotIn("cryptroot-header.img", local_plain)

        # 3. Empty modules tuple ()
        empty_mods = plan.render_resume_script(
            _sample_whole_luks_plan(modules=(), luks=False)
        )
        scripts.append(("empty_modules", empty_mods))
        self.assertIn('"$HOME/.local/bin/othala" setup --yes || return 1', empty_mods)
        self.assertNotIn("--modules", empty_mods)

        # 4. Non-GitHub HTTPS URL (GitLab raw path)
        gitlab_script = plan.render_resume_script(
            _sample_whole_luks_plan(
                othala_source="https://gitlab.com/org/othala.git",
                othala_ref="v1.0",
            )
        )
        scripts.append(("gitlab_url", gitlab_script))
        self.assertIn(
            "https://gitlab.com/org/othala/-/raw/v1.0/install.sh", gitlab_script
        )

        # Resume login banner
        issue = plan.render_resume_issue(_sample_whole_luks_plan(username="brewen"))
        self.assertIn("brewen", issue)
        self.assertIn("tty1", issue)

        shellcheck = shutil.which("shellcheck")
        for label, script in scripts:
            with self.subTest(variant=label):
                # Never calls `exit` in executable lines; uses `return`.
                non_comment_lines = [
                    line
                    for line in script.splitlines()
                    if not line.lstrip().startswith("#")
                ]
                code_body = "\n".join(non_comment_lines)
                self.assertIsNone(
                    re.search(r"\bexit\b", code_body),
                    f"resume script must not call exit:\n{code_body}",
                )
                self.assertIn("return 0", code_body)
                self.assertIn("return 1", code_body)

                if shellcheck is not None:
                    proc = subprocess.run(
                        [shellcheck, "-s", "sh", "-"],
                        input=script,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(
                        proc.returncode,
                        0,
                        msg=f"shellcheck failed for {label}:\n{proc.stdout}{proc.stderr}",
                    )

    def test_validate_plan_valid_and_invalid_cases(self) -> None:
        self.assertEqual(plan.validate_plan(_sample_whole_luks_plan()), [])
        self.assertEqual(plan.validate_plan(_sample_custom_ext4_plan()), [])

        invalid_cases: list[tuple[str, dict[str, Any], str]] = [
            (
                "missing_target_disk",
                {"disk_mode": "whole", "target_disk": ""},
                "target_disk",
            ),
            ("missing_efi", {"efi_partition": ""}, "efi_partition"),
            ("missing_root", {"root_partition": ""}, "root_partition"),
            (
                "same_efi_and_root",
                {"efi_partition": "/dev/sda1", "root_partition": "/dev/sda1"},
                "must be different",
            ),
            ("bad_hostname_hyphen", {"hostname": "-bad"}, "hostname"),
            ("bad_hostname_space", {"hostname": "bad host"}, "hostname"),
            ("username_root", {"username": "root"}, "username"),
            ("username_upper", {"username": "Alice"}, "username"),
            ("bad_luks_name", {"luks_name": "crypt/root"}, "luks_name"),
            ("zero_swap", {"swap_size": "0G"}, "swap_size"),
            ("bad_swap_unit", {"swap_size": "4K"}, "swap_size"),
            ("empty_keymap", {"keymap": " "}, "keymap"),
            ("space_timezone", {"timezone": "Europe / Paris"}, "timezone"),
            ("space_locale", {"locale": "en_US UTF-8"}, "locale"),
            (
                "http_source",
                {"othala_source": "http://example.com/repo"},
                "othala_source",
            ),
            ("rel_source", {"othala_source": "relative/path"}, "othala_source"),
            ("dash_ref", {"othala_ref": "--evil"}, "othala_ref"),
            ("abs_timezone", {"timezone": "/etc/passwd"}, "timezone"),
            ("dotdot_timezone", {"timezone": "../../etc/passwd"}, "timezone"),
            (
                "ext4_all_modules",
                {"filesystem": "ext4", "modules": None},
                "snapper module requires btrfs",
            ),
            (
                "ext4_with_snapper",
                {"filesystem": "ext4", "modules": ("base", "snapper")},
                "snapper module requires btrfs",
            ),
        ]
        for label, patch_fields, expected_substr in invalid_cases:
            with self.subTest(case=label):
                errs = plan.validate_plan(_sample_whole_luks_plan(**patch_fields))
                self.assertTrue(
                    any(expected_substr in e for e in errs),
                    f"expected {expected_substr!r} in {errs}",
                )


class ResumeOrderAndEditTests(unittest.TestCase):
    def test_resume_script_applies_system_after_setup(self) -> None:
        script = plan.render_resume_script(_sample_whole_luks_plan())
        bootstrap_steps = ["base", "helper", "checkout", "hardware"]
        positions = [
            script.index(f"bootstrap --yes --only {step} ") for step in bootstrap_steps
        ]
        setup_at = script.index("setup --yes")
        system_at = script.index("bootstrap --yes --only system ")
        grub_at = script.index("grub-mkconfig")
        self.assertEqual(positions, sorted(positions))
        self.assertLess(positions[-1], setup_at)
        self.assertLess(setup_at, system_at)
        self.assertLess(system_at, grub_at)
        self.assertNotIn("bootstrap --yes ||", script)
        self.assertIn("sudo rm -rf /var/lib/othala/source", script)

    def test_edit_handles_control_keys_without_inserting_letters(self) -> None:
        from othala.ui import prompt

        self.assertEqual(prompt._edit("ctrl-u", "abc def", 7), ("", 0))
        self.assertEqual(prompt._edit("ctrl-u", "abc def", 4), ("def", 0))
        self.assertEqual(prompt._edit("ctrl-k", "abc def", 3), ("abc", 3))
        self.assertEqual(prompt._edit("ctrl-w", "abc def", 7), ("abc ", 4))
        self.assertEqual(prompt._edit("ctrl-h", "abc", 3), ("ab", 2))
        self.assertEqual(prompt._edit("ctrl-a", "abc", 3), ("abc", 0))
        self.assertEqual(prompt._edit("ctrl-e", "abc", 0), ("abc", 3))
        for key in ("ctrl-b", "ctrl-f", "ctrl-t", "ctrl-x"):
            self.assertIsNone(prompt._edit(key, "abc", 1), key)

    def test_nmconnection_entries_disambiguate_slug_collisions(self) -> None:
        creds = (
            detect.WifiCredential(ssid="Home Wi-Fi", psk="a" * 64),
            detect.WifiCredential(ssid="Home.Wi-Fi", psk="b" * 64),
        )
        entries = execute._nmconnection_entries(creds)
        names = [name for _, _, name in entries]
        self.assertEqual(names[0], "Home-Wi-Fi.nmconnection")
        self.assertNotEqual(names[0], names[1])
        self.assertTrue(names[1].startswith("Home-Wi-Fi-"))

    def test_usb_header_backup_never_overwrites(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp)
            p = _sample_whole_luks_plan()
            first = execute._usb_header_backup_path(mount, p)
            self.assertEqual(first.name, "thurisaz-cryptroot-header.img")
            first.write_bytes(b"old")
            second = execute._usb_header_backup_path(mount, p)
            self.assertNotEqual(first, second)
            self.assertTrue(second.name.startswith("thurisaz-cryptroot-header-"))


class PromptPtyTests(unittest.TestCase):
    def test_text_default_edit_validation_and_escape_cancel(self) -> None:
        # Enter takes default
        code = (
            "from othala.ui import prompt\n"
            "print('RESULT=' + prompt.text('Host', 'thurisaz'))\n"
        )
        rc, out = _run_prompt_in_pty(code, [ENTER])
        self.assertEqual(rc, 0, out)
        self.assertIn(b"RESULT=thurisaz", out)

        # Validator rejects invalid, then backspace + valid input succeeds
        val_code = (
            "from othala.ui import prompt\n"
            "v = prompt.text('Host', validator=lambda s: None if s == 'ok' else 'Bad host')\n"
            "print('RESULT=' + v)\n"
        )
        rc, out = _run_prompt_in_pty(
            val_code, [b"n", b"o", ENTER, BACKSPACE, BACKSPACE, b"o", b"k", ENTER]
        )
        self.assertEqual(rc, 0, out)
        self.assertIn(b"# Bad host", out)
        self.assertIn(b"RESULT=ok", out)

        # Esc cancels by raising PromptError
        cancel_code = (
            "from othala.ui import prompt\n"
            "try:\n"
            "    prompt.text('Host', 'thurisaz')\n"
            "except prompt.PromptError as exc:\n"
            "    print('CANCELED=' + str(exc))\n"
        )
        rc, out = _run_prompt_in_pty(cancel_code, [ESC])
        self.assertEqual(rc, 0, out)
        self.assertIn(b"<canceled>", out)
        self.assertIn(b"CANCELED=Operation was canceled by the user", out)

    def test_password_masking_empty_reject_mismatch_retry_and_cancel(self) -> None:
        secret = "Sup3rS3cret!"
        wrong = "WrongPass!"

        # Empty rejected, mismatch retried, matching succeeds, plaintext never echoed.
        code = (
            "import hashlib\n"
            "from othala.ui import prompt\n"
            "pw = prompt.password('Passphrase', confirm_question='Confirm passphrase')\n"
            "print('SHA=' + hashlib.sha256(pw.encode()).hexdigest())\n"
        )
        keys = [
            ENTER,  # rejected: empty
            *[bytes([b]) for b in secret.encode()],
            ENTER,
            *[bytes([b]) for b in wrong.encode()],
            ENTER,  # mismatch -> retry
            *[bytes([b]) for b in secret.encode()],
            ENTER,
            *[bytes([b]) for b in secret.encode()],
            ENTER,
        ]
        rc, out = _run_prompt_in_pty(code, keys)
        self.assertEqual(rc, 0, out)
        self.assertIn(b"Value cannot be empty", out)
        self.assertIn(b"Passwords did not match, try again", out)
        self.assertIn(b"*" * len(secret), out)
        self.assertIn(b"********", out)
        self.assertNotIn(secret.encode(), out)
        self.assertNotIn(wrong.encode(), out)

        import hashlib

        expected_sha = hashlib.sha256(secret.encode()).hexdigest().encode()
        self.assertIn(b"SHA=" + expected_sha, out)

        # Esc cancels password prompt
        cancel_code = (
            "from othala.ui import prompt\n"
            "try:\n"
            "    prompt.password('Passphrase')\n"
            "except prompt.PromptError as exc:\n"
            "    print('CANCELED=' + str(exc))\n"
        )
        rc, out = _run_prompt_in_pty(cancel_code, [ESC])
        self.assertEqual(rc, 0, out)
        self.assertIn(b"<canceled>", out)
        self.assertIn(b"CANCELED=Operation was canceled by the user", out)


class PromptFlowTests(unittest.TestCase):
    def test_load_answers_whole_disk_btrfs_luks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            answers_path = Path(tmp) / "answers.json"
            answers_path.write_text(
                json.dumps(
                    {
                        "disk_mode": "whole",
                        "target_disk": "/dev/nvme0n1",
                        "luks": True,
                        "luks_passphrase": "luks-secret-value",
                        "luks_discard": True,
                        "filesystem": "btrfs",
                        "swap_size": "8G",
                        "hostname": "thurisaz",
                        "profile": "laptop",
                        "timezone": "Europe/Paris",
                        "locale": "en_US.UTF-8",
                        "keymap": "fr",
                        "username": "brewen",
                        "user_password": "user-secret-value",
                        "root_password_mode": "separate",
                        "root_password": "root-secret-value",
                        "wifi": [
                            {"ssid": "Studio", "psk": "b" * 64},
                            {
                                "ssid": "LabWPA3",
                                "psk": "sae-secret",
                                "key_mgmt": "sae",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            hw = detect.HardwareProbe(cpu="amd", gpus=("amd",), chassis="laptop")
            loaded_plan, secrets = prompt_flow.load_answers(
                answers_path,
                othala_source="https://github.com/brewcoua/othala.git",
                othala_ref="master",
                hw=hw,
            )

        self.assertEqual(loaded_plan.efi_partition, "/dev/nvme0n1p1")
        self.assertEqual(loaded_plan.root_partition, "/dev/nvme0n1p2")
        self.assertTrue(loaded_plan.format_efi)
        self.assertTrue(loaded_plan.luks)
        self.assertEqual(loaded_plan.filesystem, "btrfs")
        self.assertEqual(loaded_plan.cpu_vendor, "amd")
        self.assertIsNone(loaded_plan.modules)
        self.assertEqual(len(loaded_plan.wifi), 2)
        self.assertEqual(
            loaded_plan.wifi[0],
            detect.WifiCredential(ssid="Studio", psk="b" * 64, key_mgmt="wpa-psk"),
        )
        self.assertEqual(
            loaded_plan.wifi[1],
            detect.WifiCredential(ssid="LabWPA3", psk="sae-secret", key_mgmt="sae"),
        )
        self.assertEqual(secrets.luks_passphrase, "luks-secret-value")
        self.assertEqual(secrets.user_password, "user-secret-value")
        self.assertEqual(secrets.root_password, "root-secret-value")

    def test_load_answers_custom_dual_boot_ext4(self) -> None:
        all_modules = [
            detect.ModuleChoice("base", "system", "Base", ()),
            detect.ModuleChoice("snapper", "system", "Snapshots", ()),
            detect.ModuleChoice("plasma", "desktop", "Plasma", ()),
            detect.ModuleChoice("starship", "tools", "Starship", ()),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            answers_path = Path(tmp) / "custom.json"
            answers_path.write_text(
                json.dumps(
                    {
                        "disk_mode": "custom",
                        "target_disk": "/dev/sda",
                        "efi_partition": "/dev/sda1",
                        "format_efi": False,
                        "root_partition": "/dev/sda5",
                        "luks": False,
                        "filesystem": "ext4",
                        "swap_size": None,
                        "hostname": "dualboot",
                        "profile": "desktop",
                        "username": "alice",
                        "user_password": "alice-password",
                        "root_password_mode": "locked",
                    }
                ),
                encoding="utf-8",
            )
            loaded_plan, secrets = prompt_flow.load_answers(
                answers_path,
                othala_source=str(REPO_ROOT),
                othala_ref="master",
                all_modules=all_modules,
            )

        self.assertEqual(loaded_plan.disk_mode, "custom")
        self.assertFalse(loaded_plan.format_efi)
        self.assertFalse(loaded_plan.luks)
        self.assertEqual(loaded_plan.filesystem, "ext4")
        self.assertIsNone(loaded_plan.swap_size)
        self.assertEqual(loaded_plan.modules, ("base", "plasma", "starship"))
        self.assertNotIn("snapper", loaded_plan.modules or ())
        self.assertEqual(secrets.user_password, "alice-password")
        self.assertIsNone(secrets.luks_passphrase)

    def test_load_answers_rejects_invalid_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("[]", encoding="utf-8")
            with self.assertRaises(TypeError):
                prompt_flow.load_answers(
                    path, othala_source=str(REPO_ROOT), othala_ref="master"
                )

            for field, bad_value in (
                ("disk_mode", "raid"),
                ("filesystem", "xfs"),
                ("profile", "server"),
                ("root_password_mode", "magic"),
                ("wifi", [{"ssid": "Bad", "psk": "secret", "key_mgmt": "wep"}]),
            ):
                with self.subTest(field=field, bad_value=bad_value):
                    path.write_text(json.dumps({field: bad_value}), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        prompt_flow.load_answers(
                            path, othala_source=str(REPO_ROOT), othala_ref="master"
                        )

    def test_format_summary_never_contains_secrets(self) -> None:
        psk_hex = "9f" * 32
        p = _sample_whole_luks_plan(
            wifi=(detect.WifiCredential(ssid="OfficeNet", psk=psk_hex),),
            luks_header_backup_usb="/dev/sdc1",
        )
        summary = prompt_flow.format_summary(p)
        self.assertIn("WIPE ENTIRE DISK /dev/nvme0n1", summary)
        self.assertIn("LUKS2 (cryptroot)", summary)
        self.assertIn("OfficeNet", summary)
        self.assertIn("/dev/sdc1", summary)
        self.assertNotIn(psk_hex, summary)


class ExecuteAndCliTests(unittest.TestCase):
    def _write_answers_file(self, directory: Path, payload: dict[str, Any]) -> Path:
        path = directory / "answers.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_cli_dry_run_with_answers_exits_zero_and_leaks_no_secrets(self) -> None:
        luks_secret = "LUKS_CANARY_SECRET_9911"
        user_secret = "USER_CANARY_SECRET_8822"
        root_secret = "ROOT_CANARY_SECRET_7733"
        wifi_psk = "de" * 32

        with tempfile.TemporaryDirectory() as tmp:
            answers = self._write_answers_file(
                Path(tmp),
                {
                    "disk_mode": "whole",
                    "target_disk": "/dev/nvme0n1",
                    "luks": True,
                    "luks_passphrase": luks_secret,
                    "filesystem": "btrfs",
                    "hostname": "dryhost",
                    "profile": "laptop",
                    "username": "brewen",
                    "user_password": user_secret,
                    "root_password_mode": "separate",
                    "root_password": root_secret,
                    "wifi": [{"ssid": "DryWifi", "psk": wifi_psk}],
                },
            )
            env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "PYTHONPATH": str(CLI_DIR),
            }
            proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "othala.installer",
                    "--dry-run",
                    "--answers",
                    str(answers),
                    "--source",
                    str(REPO_ROOT),
                    "--ref",
                    "master",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        self.assertIn("Planned steps (dry run;", proc.stderr)
        self.assertIn("pacstrap packages:", proc.stderr)
        self.assertIn("DryWifi", proc.stderr)
        combined = proc.stdout + proc.stderr
        for secret in (luks_secret, user_secret, root_secret, wifi_psk):
            self.assertNotIn(secret, combined)

    def test_cli_preflight_refuses_non_iso_non_root_and_non_uefi(self) -> None:
        # Non-ISO refusal
        stderr = io.StringIO()
        with (
            patch.object(installer_main, "is_live_iso", return_value=False),
            contextlib.redirect_stderr(stderr),
        ):
            rc = installer_main.main([])
        self.assertEqual(rc, 1)
        self.assertIn("/run/archiso", stderr.getvalue())

        # Non-root refusal inside ISO
        stderr = io.StringIO()
        with (
            patch.object(installer_main, "is_live_iso", return_value=True),
            patch.object(os, "geteuid", return_value=1000),
            contextlib.redirect_stderr(stderr),
        ):
            rc = installer_main.main([])
        self.assertEqual(rc, 1)
        self.assertIn("root", stderr.getvalue())

        # Non-UEFI refusal
        stderr = io.StringIO()
        with (
            patch.object(installer_main, "is_live_iso", return_value=True),
            patch.object(os, "geteuid", return_value=0),
            patch.object(installer_main, "is_uefi", return_value=False),
            contextlib.redirect_stderr(stderr),
        ):
            rc = installer_main.main([])
        self.assertEqual(rc, 1)
        self.assertIn("UEFI", stderr.getvalue())

    def test_execute_whole_disk_btrfs_luks_sequence_files_and_secret_hygiene(
        self,
    ) -> None:
        luks_secret = "LUKS_SECRET_CANARY_42"
        user_secret = "USER_SECRET_CANARY_43"
        root_secret = "ROOT_SECRET_CANARY_44"
        wifi_psk = "ab" * 32

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target_root = base / "mnt"
            log_path = base / "install.log"
            temp_header = base / "tmp-header.img"
            temp_usb = base / "tmp-usb"

            p = _sample_whole_luks_plan(
                root_password_mode="separate",
                reflector_country="France",
                luks_header_backup_usb="/dev/sdc1",
                wifi=(detect.WifiCredential(ssid="Home 5G", psk=wifi_psk),),
            )
            secrets = prompt_flow.Secrets(
                luks_passphrase=luks_secret,
                user_password=user_secret,
                root_password=root_secret,
            )

            recorded: list[tuple[list[str], str | None]] = []

            def fake_runner(
                argv: list[str],
                *,
                input: str | None = None,
                text: bool = True,
                capture_output: bool = False,
                check: bool = False,
            ) -> subprocess.CompletedProcess[str]:
                recorded.append((list(argv), input))
                if argv[:2] == ["cryptsetup", "luksHeaderBackup"]:
                    Path(argv[-1]).write_bytes(b"LUKS_HEADER_BYTES")
                elif argv[0] == "pacstrap":
                    # Simulate baseline files installed by pacstrap.
                    (target_root / "etc/default").mkdir(parents=True, exist_ok=True)
                    (target_root / "etc/locale.gen").write_text(
                        "#en_US.UTF-8 UTF-8\n#fr_FR.UTF-8 UTF-8\n", encoding="utf-8"
                    )
                    (target_root / "etc/mkinitcpio.conf").write_text(
                        "MODULES=()\nHOOKS=(base udev autodetect filesystems fsck)\n",
                        encoding="utf-8",
                    )
                    (target_root / "etc/default/grub").write_text(
                        "GRUB_DEFAULT=0\nGRUB_TIMEOUT=5\n", encoding="utf-8"
                    )
                elif argv[:2] == ["genfstab", "-U"]:
                    return subprocess.CompletedProcess(
                        argv,
                        0,
                        "UUID=root-fs-uuid  /  btrfs  rw,noatime,subvol=/@  0 0\n"
                        "UUID=efi-uuid  /boot  vfat  rw  0 2\n",
                        "",
                    )
                elif argv[:4] == ["blkid", "-s", "UUID", "-o"]:
                    return subprocess.CompletedProcess(
                        argv, 0, "luks-part-uuid-1234\n", ""
                    )
                return subprocess.CompletedProcess(argv, 0, "", "")

            stderr = io.StringIO()
            with (
                patch.object(execute, "_TEMP_HEADER_BACKUP", temp_header),
                patch.object(execute, "_TEMP_USB_MOUNT", temp_usb),
                contextlib.redirect_stderr(stderr),
            ):
                execute.execute_plan(
                    p,
                    secrets,
                    log_path=log_path,
                    runner=fake_runner,
                    target_root=target_root,
                )

            argvs = [argv for argv, _ in recorded]

            # Verify key ordered command milestones.
            def idx_of(predicate: Any) -> int:
                for i, argv in enumerate(argvs):
                    if predicate(argv):
                        return i
                raise AssertionError("expected command not found in sequence")

            i_reflector = idx_of(lambda a: a[0] == "reflector")
            i_zap = idx_of(lambda a: a[:2] == ["sgdisk", "--zap-all"])
            i_mkfs_fat = idx_of(lambda a: a[:2] == ["mkfs.fat", "-F32"])
            i_luks_fmt = idx_of(lambda a: a[:2] == ["cryptsetup", "luksFormat"])
            i_luks_hdr = idx_of(lambda a: a[:2] == ["cryptsetup", "luksHeaderBackup"])
            i_luks_open = idx_of(lambda a: a[:2] == ["cryptsetup", "open"])
            i_mkfs_btrfs = idx_of(lambda a: a[0] == "mkfs.btrfs")
            i_subvol = idx_of(lambda a: a[:3] == ["btrfs", "subvolume", "create"])
            i_pacstrap = idx_of(lambda a: a[0] == "pacstrap")
            i_mkswap = idx_of(lambda a: a[0] == "mkswap")
            i_swapon = idx_of(lambda a: a[0] == "swapon")
            i_genfstab = idx_of(lambda a: a[0] == "genfstab")
            i_useradd = idx_of(
                lambda a: a[:3] == ["arch-chroot", str(target_root), "useradd"]
            )
            i_mkinitcpio = idx_of(
                lambda a: a[:3] == ["arch-chroot", str(target_root), "mkinitcpio"]
            )
            i_grub_inst = idx_of(
                lambda a: a[:3] == ["arch-chroot", str(target_root), "grub-install"]
            )
            i_grub_cfg = idx_of(
                lambda a: a[:3] == ["arch-chroot", str(target_root), "grub-mkconfig"]
            )
            i_snapper = idx_of(
                lambda a: a[:3] == ["arch-chroot", str(target_root), "snapper"]
            )
            i_swapoff = idx_of(lambda a: a[0] == "swapoff")
            i_umount_r = idx_of(lambda a: a[:2] == ["umount", "-R"])
            i_luks_close = idx_of(lambda a: a[:2] == ["cryptsetup", "close"])

            order = [
                i_reflector,
                i_zap,
                i_mkfs_fat,
                i_luks_fmt,
                i_luks_hdr,
                i_luks_open,
                i_mkfs_btrfs,
                i_subvol,
                i_pacstrap,
                i_mkswap,
                i_swapon,
                i_genfstab,
                i_useradd,
                i_mkinitcpio,
                i_grub_inst,
                i_grub_cfg,
                i_snapper,
                i_swapoff,
                i_umount_r,
                i_luks_close,
            ]
            self.assertEqual(order, sorted(order))

            # All 6 btrfs subvolumes created.
            subvol_cmds = [
                a for a in argvs if a[:3] == ["btrfs", "subvolume", "create"]
            ]
            self.assertEqual(len(subvol_cmds), 6)

            # Verify stdin piping for secrets.
            self.assertEqual(recorded[i_luks_fmt][1], luks_secret)
            self.assertEqual(recorded[i_luks_open][1], luks_secret)
            chpasswd_inputs = [
                stdin
                for argv, stdin in recorded
                if argv[:3] == ["arch-chroot", str(target_root), "chpasswd"]
            ]
            self.assertEqual(
                chpasswd_inputs,
                [f"brewen:{user_secret}\n", f"root:{root_secret}\n"],
            )

            # Verify generated files and permissions.
            self.assertTrue((target_root / "etc/localtime").is_symlink())
            self.assertEqual(
                os.readlink(target_root / "etc/localtime"),
                "/usr/share/zoneinfo/Europe/Paris",
            )
            self.assertIn(
                "en_US.UTF-8 UTF-8\n",
                (target_root / "etc/locale.gen").read_text(encoding="utf-8"),
            )
            self.assertIn(
                "/.snapshots  btrfs",
                (target_root / "etc/fstab").read_text(encoding="utf-8"),
            )
            self.assertIn(
                "UUID=luks-part-uuid-1234",
                (target_root / "etc/crypttab").read_text(encoding="utf-8"),
            )
            self.assertEqual(
                stat.S_IMODE((target_root / "etc/sudoers.d/10-wheel").stat().st_mode),
                0o440,
            )
            self.assertEqual(
                stat.S_IMODE(
                    (target_root / "root/cryptroot-header.img").stat().st_mode
                ),
                0o600,
            )
            self.assertEqual(
                (temp_usb / "thurisaz-cryptroot-header.img").read_bytes(),
                b"LUKS_HEADER_BYTES",
            )
            self.assertFalse(temp_header.exists())
            nm_file = (
                target_root
                / "etc/NetworkManager/system-connections/Home-5G.nmconnection"
            )
            self.assertEqual(stat.S_IMODE(nm_file.stat().st_mode), 0o600)
            self.assertIn(f"psk={wifi_psk}\n", nm_file.read_text(encoding="utf-8"))
            self.assertTrue(
                (target_root / "etc/profile.d/99-othala-resume.sh").is_file()
            )
            self.assertTrue(
                (target_root / "etc/issue.d/99-othala-resume.issue").is_file()
            )
            self.assertTrue(
                (target_root / "var/lib/othala/install-resume.json").is_file()
            )
            self.assertTrue(
                (target_root / "home/brewen/.config/othala/local.toml").is_file()
            )
            installed_log = target_root / "var/log/othala-install.log"
            self.assertEqual(stat.S_IMODE(installed_log.stat().st_mode), 0o600)

            # Secret hygiene: NO secret in any command argv, log file, or stderr.
            all_secrets = (luks_secret, user_secret, root_secret, wifi_psk)
            for argv in argvs:
                joined = " ".join(argv)
                for secret in all_secrets:
                    self.assertNotIn(secret, joined, f"secret leaked in argv: {argv}")

            log_text = log_path.read_text(encoding="utf-8")
            installed_log_text = installed_log.read_text(encoding="utf-8")
            stderr_text = stderr.getvalue()
            for blob_name, blob in (
                ("log_path", log_text),
                ("installed_log", installed_log_text),
                ("stderr", stderr_text),
            ):
                for secret in all_secrets:
                    self.assertNotIn(secret, blob, f"secret leaked in {blob_name}")

            # Password secrets must not appear in ANY file under target_root;
            # Wi-Fi PSK may appear ONLY in the .nmconnection file.
            for path in target_root.rglob("*"):
                if not path.is_file() or path.is_symlink():
                    continue
                content = path.read_bytes()
                for secret in (luks_secret, user_secret, root_secret):
                    self.assertNotIn(
                        secret.encode(), content, f"secret leaked in {path}"
                    )
                if path != nm_file:
                    self.assertNotIn(
                        wifi_psk.encode(), content, f"wifi PSK leaked in {path}"
                    )

    def test_execute_custom_dual_boot_ext4_skips_partition_efi_luks_and_btrfs(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target_root = base / "mnt"
            log_path = base / "install.log"

            p = _sample_custom_ext4_plan()
            secrets = prompt_flow.Secrets(
                luks_passphrase=None,
                user_password="alice-password",
                root_password=None,
            )
            recorded: list[tuple[list[str], str | None]] = []

            def fake_runner(
                argv: list[str],
                *,
                input: str | None = None,
                text: bool = True,
                capture_output: bool = False,
                check: bool = False,
            ) -> subprocess.CompletedProcess[str]:
                recorded.append((list(argv), input))
                if argv[:2] == ["genfstab", "-U"]:
                    return subprocess.CompletedProcess(
                        argv, 0, "UUID=ext4-uuid  /  ext4  rw,relatime  0 1\n", ""
                    )
                return subprocess.CompletedProcess(argv, 0, "", "")

            with contextlib.redirect_stderr(io.StringIO()):
                execute.execute_plan(
                    p,
                    secrets,
                    log_path=log_path,
                    runner=fake_runner,
                    target_root=target_root,
                )

            argvs = [argv for argv, _ in recorded]
            binaries = {argv[0] for argv in argvs}
            for forbidden in (
                "sgdisk",
                "partprobe",
                "udevadm",
                "mkfs.fat",
                "cryptsetup",
                "mkfs.btrfs",
                "btrfs",
                "mkswap",
                "swapon",
                "swapoff",
            ):
                self.assertNotIn(forbidden, binaries)
            self.assertFalse(
                any(len(a) >= 3 and a[2] == "snapper" for a in argvs),
                "snapper must not run on ext4",
            )

            self.assertIn(["mkfs.ext4", "-F", "-L", "arch", "/dev/sda4"], argvs)
            self.assertIn(["mount", "/dev/sda4", str(target_root)], argvs)
            self.assertIn(
                ["mount", "--mkdir", "/dev/sda1", str(target_root / "boot")], argvs
            )
            self.assertIn(
                ["arch-chroot", str(target_root), "passwd", "-l", "root"], argvs
            )
            self.assertIn(["umount", "-R", str(target_root)], argvs)

            self.assertFalse((target_root / "etc/crypttab").exists())
            local_toml = (
                target_root / "home/alice/.config/othala/local.toml"
            ).read_text(encoding="utf-8")
            self.assertIn("[modules]\nenabled = []\n", local_toml)

    def test_execute_teardown_runs_on_mid_install_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target_root = base / "mnt"
            log_path = base / "install.log"
            temp_header = base / "tmp-header.img"

            p = _sample_whole_luks_plan()
            secrets = prompt_flow.Secrets(
                luks_passphrase="pass",
                user_password="userpass",
                root_password=None,
            )
            calls: list[list[str]] = []

            def failing_runner(
                argv: list[str],
                *,
                input: str | None = None,
                text: bool = True,
                capture_output: bool = False,
                check: bool = False,
            ) -> subprocess.CompletedProcess[str]:
                calls.append(list(argv))
                if argv[:2] == ["cryptsetup", "luksHeaderBackup"]:
                    Path(argv[-1]).write_bytes(b"HDR")
                elif argv[:2] == ["genfstab", "-U"]:
                    return subprocess.CompletedProcess(
                        argv, 0, "UUID=r  /  btrfs  rw  0 0\n", ""
                    )
                elif argv[:4] == ["blkid", "-s", "UUID", "-o"]:
                    return subprocess.CompletedProcess(argv, 0, "uuid-1\n", "")
                elif argv[:3] == ["arch-chroot", str(target_root), "mkinitcpio"]:
                    return subprocess.CompletedProcess(argv, 1, "", "mkinitcpio boom")
                return subprocess.CompletedProcess(argv, 0, "", "")

            with (
                patch.object(execute, "_TEMP_HEADER_BACKUP", temp_header),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(execute.InstallError),
            ):
                execute.execute_plan(
                    p,
                    secrets,
                    log_path=log_path,
                    runner=failing_runner,
                    target_root=target_root,
                )

            # Teardown must have run in reverse order: swapoff -> umount -R -> cryptsetup close.
            self.assertEqual(
                calls[-3:],
                [
                    ["swapoff", str(target_root / "swap/swapfile")],
                    ["umount", "-R", str(target_root)],
                    ["cryptsetup", "close", "cryptroot"],
                ],
            )

    def test_execute_teardown_runs_on_runner_oserror(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target_root = base / "mnt"
            log_path = base / "install.log"
            temp_header = base / "tmp-header.img"

            p = _sample_whole_luks_plan()
            secrets = prompt_flow.Secrets(
                luks_passphrase="pass",
                user_password="userpass",
                root_password=None,
            )
            calls: list[list[str]] = []

            def oserror_runner(
                argv: list[str],
                *,
                input: str | None = None,
                text: bool = True,
                capture_output: bool = False,
                check: bool = False,
            ) -> subprocess.CompletedProcess[str]:
                calls.append(list(argv))
                if argv[:2] == ["cryptsetup", "luksHeaderBackup"]:
                    Path(argv[-1]).write_bytes(b"HDR")
                elif argv[0] == "pacstrap":
                    raise FileNotFoundError("pacstrap missing")
                return subprocess.CompletedProcess(argv, 0, "", "")

            with (
                patch.object(execute, "_TEMP_HEADER_BACKUP", temp_header),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(execute.InstallError),
            ):
                execute.execute_plan(
                    p,
                    secrets,
                    log_path=log_path,
                    runner=oserror_runner,
                    target_root=target_root,
                )

            self.assertEqual(
                calls[-2:],
                [
                    ["umount", "-R", str(target_root)],
                    ["cryptsetup", "close", "cryptroot"],
                ],
            )

    def test_execute_fails_loudly_when_final_unmount_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target_root = base / "mnt"

            def runner(
                argv: list[str], **_kwargs: Any
            ) -> subprocess.CompletedProcess[str]:
                if argv[:2] == ["genfstab", "-U"]:
                    return subprocess.CompletedProcess(
                        argv, 0, "UUID=x  /  ext4  rw  0 1\n", ""
                    )
                if argv[:2] == ["umount", "-R"]:
                    return subprocess.CompletedProcess(argv, 32, "", "target is busy")
                return subprocess.CompletedProcess(argv, 0, "", "")

            stderr = io.StringIO()
            with (
                contextlib.redirect_stderr(stderr),
                self.assertRaises(execute.InstallError) as caught,
            ):
                execute.execute_plan(
                    _sample_custom_ext4_plan(
                        othala_source="https://github.com/brewcoua/othala.git"
                    ),
                    prompt_flow.Secrets(None, "alice-password", None),
                    log_path=base / "install.log",
                    runner=runner,
                    target_root=target_root,
                )
            self.assertIn("clean unmount failed", str(caught.exception))
            self.assertIn("exited with 32", stderr.getvalue())

    def test_execute_stages_local_source_into_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target_root = base / "mnt"
            recorded: list[list[str]] = []

            def runner(
                argv: list[str], **_kwargs: Any
            ) -> subprocess.CompletedProcess[str]:
                recorded.append(list(argv))
                if argv[:2] == ["genfstab", "-U"]:
                    return subprocess.CompletedProcess(
                        argv, 0, "UUID=x  /  ext4  rw  0 1\n", ""
                    )
                return subprocess.CompletedProcess(argv, 0, "", "")

            with contextlib.redirect_stderr(io.StringIO()):
                execute.execute_plan(
                    _sample_custom_ext4_plan(othala_source="/run/media/othala"),
                    prompt_flow.Secrets(None, "alice-password", None),
                    log_path=base / "install.log",
                    runner=runner,
                    target_root=target_root,
                )
            self.assertIn(
                [
                    "git",
                    "clone",
                    "--quiet",
                    "--",
                    "/run/media/othala",
                    str(target_root / "var/lib/othala/source"),
                ],
                recorded,
            )
            script = (target_root / "etc/profile.d/99-othala-resume.sh").read_text(
                encoding="utf-8"
            )
            self.assertIn("sh '/var/lib/othala/source/install.sh'", script)
            self.assertNotIn("/run/media/othala", script)

    def test_execute_rejects_missing_secrets_before_running_commands(self) -> None:
        def fail_if_called(
            argv: list[str], **_kwargs: Any
        ) -> subprocess.CompletedProcess[str]:
            raise AssertionError(f"runner should not be called: {argv}")

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "install.log"
            with self.assertRaises(execute.InstallError):
                execute.execute_plan(
                    _sample_whole_luks_plan(luks=True),
                    prompt_flow.Secrets(None, "userpass", None),
                    log_path=log_path,
                    runner=fail_if_called,
                )
            with self.assertRaises(execute.InstallError):
                execute.execute_plan(
                    _sample_whole_luks_plan(luks=False),
                    prompt_flow.Secrets(None, "", None),
                    log_path=log_path,
                    runner=fail_if_called,
                )
            with self.assertRaises(execute.InstallError):
                execute.execute_plan(
                    _sample_whole_luks_plan(luks=False, root_password_mode="separate"),
                    prompt_flow.Secrets(None, "userpass", None),
                    log_path=log_path,
                    runner=fail_if_called,
                )


class InstallShDispatchTests(unittest.TestCase):
    def _run_install_sh(
        self, env_extra: dict[str, str], *args: str
    ) -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", "/tmp"),
            "NO_COLOR": "1",
            **env_extra,
        }
        return subprocess.run(
            ["sh", str(REPO_ROOT / "install.sh"), *args],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            start_new_session=True,
            check=False,
        )

    def test_iso_dry_run_dispatches_to_installer_and_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            answers = Path(tmp) / "answers.json"
            answers.write_text(
                json.dumps(
                    {
                        "disk_mode": "whole",
                        "target_disk": "/dev/nvme0n1",
                        "luks": True,
                        "luks_passphrase": "secret",
                        "filesystem": "btrfs",
                        "hostname": "thurisaz",
                        "profile": "laptop",
                        "username": "brewen",
                        "user_password": "secret",
                    }
                ),
                encoding="utf-8",
            )
            proc = self._run_install_sh(
                {
                    "OTHALA_MODE": "iso",
                    "OTHALA_SOURCE": str(REPO_ROOT),
                    "OTHALA_REF": "master",
                },
                "--dry-run",
                "--answers",
                str(answers),
            )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        self.assertIn("Install plan summary:", proc.stderr)
        self.assertIn("Planned steps (dry run;", proc.stderr)

    @unittest.skipIf(
        Path("/run/archiso").is_dir(), "running on an actual Arch live ISO"
    )
    def test_iso_without_dry_run_refuses_on_non_iso_host(self) -> None:
        proc = self._run_install_sh(
            {
                "OTHALA_MODE": "iso",
                "OTHALA_SOURCE": str(REPO_ROOT),
                "OTHALA_REF": "master",
            }
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("/run/archiso", proc.stderr)

    def test_bogus_mode_refuses(self) -> None:
        proc = self._run_install_sh(
            {
                "OTHALA_MODE": "bogus",
                "OTHALA_SOURCE": str(REPO_ROOT),
                "OTHALA_REF": "master",
            }
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("OTHALA_MODE", proc.stderr)

    @unittest.skipIf(os.geteuid() == 0, "tool mode refuses root before checking OS")
    def test_non_arch_os_refuses_in_tool_mode(self) -> None:
        proc = self._run_install_sh(
            {
                "OTHALA_OS_ID": "debian",
                "OTHALA_MODE": "tool",
                "OTHALA_SOURCE": str(REPO_ROOT),
                "OTHALA_REF": "master",
            }
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("debian", proc.stderr)


if __name__ == "__main__":
    unittest.main()
