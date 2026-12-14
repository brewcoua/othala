"""Hardware, disk, Wi-Fi, and module discovery for the Arch live-ISO installer.

Uses only the Python standard library so it can run directly under the live
ISO's `/usr/bin/python` with `python3 -I -S`.
"""

import json
import os
import subprocess
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

_SKIP_DISK_PREFIXES = ("loop", "zram", "sr", "fd")
_CPU_VENDORS = {"AuthenticAMD": "amd", "GenuineIntel": "intel"}
_PCI_GPU_VENDORS = {"0x1002": "amd", "0x8086": "intel", "0x10de": "nvidia"}
_LAPTOP_CHASSIS_TYPES = frozenset({8, 9, 10, 11, 14, 30, 31, 32})
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
_HEX_LOWER = frozenset("0123456789abcdef")
_MODULE_LAYERS = ("system", "desktop", "tools")
_LSBLK_COLUMNS = (
    "NAME,PATH,SIZE,MODEL,TRAN,RM,ROTA,TYPE,FSTYPE,LABEL,PARTLABEL,MOUNTPOINT"
)


@dataclass(frozen=True)
class Partition:
    name: str
    path: str
    size: int
    fstype: str
    label: str
    partlabel: str
    mountpoint: str


@dataclass(frozen=True)
class Disk:
    name: str
    path: str
    size: int
    model: str
    tran: str
    rm: bool
    rota: bool
    partitions: tuple[Partition, ...]


@dataclass(frozen=True)
class HardwareProbe:
    cpu: str | None
    gpus: tuple[str, ...]
    chassis: Literal["laptop", "desktop"]


@dataclass(frozen=True)
class WifiCredential:
    ssid: str
    psk: str
    key_mgmt: Literal["wpa-psk", "sae"] = "wpa-psk"


@dataclass(frozen=True)
class ModuleChoice:
    name: str
    layer: str
    label: str
    requires: tuple[str, ...]


def is_live_iso(root: Path = Path("/")) -> bool:
    """Return True when running inside the Arch Linux live ISO environment."""
    return (root / "run/archiso").is_dir()


def is_uefi(root: Path = Path("/")) -> bool:
    """Return True when the system booted in UEFI mode."""
    return (root / "sys/firmware/efi/efivars").is_dir()


def _first_nonempty_line(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def live_boot_disk(
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> str | None:
    """Return the `/dev/<name>` disk backing `/run/archiso/bootmnt`, or None."""
    try:
        mnt = run(
            ["findmnt", "-n", "-o", "SOURCE", "/run/archiso/bootmnt"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if mnt.returncode != 0:
        return None
    source = _first_nonempty_line(mnt.stdout).split("[", 1)[0].strip()
    if not source:
        return None

    try:
        pk = run(
            ["lsblk", "-no", "PKNAME", source],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if pk.returncode != 0:
        return None
    name = _first_nonempty_line(pk.stdout)

    if not name:
        try:
            nm = run(
                ["lsblk", "-no", "NAME", source],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            return None
        if nm.returncode != 0:
            return None
        name = _first_nonempty_line(nm.stdout)

    if not name:
        return None
    return name if name.startswith("/dev/") else f"/dev/{name}"


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")
    return False


def _to_int(value: Any) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped:
            with suppress(ValueError):
                return int(stripped)
    return 0


def _to_str(value: Any) -> str:
    return "" if value is None else str(value)


def _collect_partitions(children: Any, out: list[Partition]) -> None:
    if not isinstance(children, list):
        return
    for entry in children:
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == "part":
            name = _to_str(entry.get("name")).strip()
            path = _to_str(entry.get("path")).strip() or (
                f"/dev/{name}" if name else ""
            )
            out.append(
                Partition(
                    name=name,
                    path=path,
                    size=_to_int(entry.get("size")),
                    fstype=_to_str(entry.get("fstype")).strip(),
                    label=_to_str(entry.get("label")).strip(),
                    partlabel=_to_str(entry.get("partlabel")).strip(),
                    mountpoint=_to_str(entry.get("mountpoint")).strip(),
                )
            )
        _collect_partitions(entry.get("children"), out)


def parse_lsblk(raw_json: str, *, exclude_disk: str | None = None) -> list[Disk]:
    """Parse `lsblk -J -b` output into a list of physical `Disk` records."""
    doc = json.loads(raw_json)
    devices = doc.get("blockdevices", []) if isinstance(doc, dict) else []
    if not isinstance(devices, list):
        return []

    disks: list[Disk] = []
    for entry in devices:
        if not isinstance(entry, dict) or entry.get("type") != "disk":
            continue
        name = _to_str(entry.get("name")).strip()
        if not name or name.startswith(_SKIP_DISK_PREFIXES):
            continue
        path = _to_str(entry.get("path")).strip() or f"/dev/{name}"
        if exclude_disk is not None and path == exclude_disk:
            continue
        parts: list[Partition] = []
        _collect_partitions(entry.get("children"), parts)
        disks.append(
            Disk(
                name=name,
                path=path,
                size=_to_int(entry.get("size")),
                model=_to_str(entry.get("model")).strip(),
                tran=_to_str(entry.get("tran")).strip().lower(),
                rm=_to_bool(entry.get("rm")),
                rota=_to_bool(entry.get("rota")),
                partitions=tuple(parts),
            )
        )
    return disks


def discover_disks(
    *,
    exclude_disk: str | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> list[Disk]:
    """Run `lsblk` and return all discovered installable disks."""
    cmd = ["lsblk", "-J", "-b", "-o", _LSBLK_COLUMNS]
    result = run(cmd, capture_output=True, text=True, check=True)
    if result.returncode != 0:
        raise subprocess.CalledProcessError(
            result.returncode, cmd, result.stdout, result.stderr
        )
    return parse_lsblk(result.stdout, exclude_disk=exclude_disk)


def removable_usb_disks(disks: Sequence[Disk]) -> list[Disk]:
    """Return disks marked removable or connected over USB."""
    return [disk for disk in disks if disk.rm or disk.tran == "usb"]


def _read_text(path: Path, cap: int = 1 << 20) -> str | None:
    with suppress(OSError), path.open("rb") as handle:
        data = handle.read(cap + 1)
        if len(data) <= cap:
            return data.decode("utf-8", "replace")
    return None


def _detect_cpu(root: Path) -> str | None:
    text = _read_text(root / "proc/cpuinfo")
    if text is None:
        return None
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() == "vendor_id":
            return _CPU_VENDORS.get(value.strip())
    return None


def _detect_gpus(root: Path) -> tuple[str, ...]:
    devices_dir = root / "sys/bus/pci/devices"
    entries: list[Path] = []
    with suppress(OSError), os.scandir(devices_dir) as it:
        for entry in it:
            with suppress(OSError):
                if entry.is_dir():
                    entries.append(Path(entry.path))
    gpus: list[str] = []
    for device in sorted(entries):
        klass = (_read_text(device / "class", 64) or "").strip().lower()
        if not klass.startswith("0x03"):
            continue
        vendor_id = (_read_text(device / "vendor", 64) or "").strip().lower()
        vendor = _PCI_GPU_VENDORS.get(vendor_id)
        if vendor is not None:
            gpus.append(vendor)
    return tuple(gpus)


def _detect_chassis(root: Path) -> Literal["laptop", "desktop"]:
    power_dir = root / "sys/class/power_supply"
    with suppress(OSError), os.scandir(power_dir) as it:
        for entry in it:
            if entry.name.startswith("BAT"):
                return "laptop"
    chassis_raw = _read_text(root / "sys/class/dmi/id/chassis_type", 64)
    if chassis_raw is not None:
        with suppress(ValueError):
            if int(chassis_raw.strip()) in _LAPTOP_CHASSIS_TYPES:
                return "laptop"
    return "desktop"


def probe_hardware(root: Path = Path("/")) -> HardwareProbe:
    """Detect CPU vendor, GPU vendors, and laptop/desktop chassis from sysfs/procfs."""
    return HardwareProbe(
        cpu=_detect_cpu(root),
        gpus=_detect_gpus(root),
        chassis=_detect_chassis(root),
    )


def _decode_iwd_ssid(stem: str) -> str | None:
    if stem.startswith("="):
        hex_part = stem[1:]
        if (
            hex_part
            and len(hex_part) % 2 == 0
            and all(ch in _HEX_DIGITS for ch in hex_part)
        ):
            try:
                return bytes.fromhex(hex_part).decode("utf-8")
            except (ValueError, UnicodeDecodeError):
                return None
    return stem


def read_iwd_credentials(iwd_dir: Path = Path("/var/lib/iwd")) -> list[WifiCredential]:
    """Read saved WPA-PSK / WPA3-SAE Wi-Fi credentials from `iwd` `.psk` files."""
    paths: list[Path] = []
    with suppress(OSError), os.scandir(iwd_dir) as it:
        for entry in it:
            if entry.name.endswith(".psk"):
                with suppress(OSError):
                    if entry.is_file():
                        paths.append(Path(entry.path))

    credentials: list[WifiCredential] = []
    for path in sorted(paths, key=lambda p: p.name):
        ssid = _decode_iwd_ssid(path.stem)
        if not ssid:
            continue
        text = _read_text(path, 64 * 1024)
        if text is None:
            continue
        in_security = False
        psk_hex: str | None = None
        passphrase: str | None = None
        for raw_line in text.splitlines():
            line = raw_line.rstrip("\r\n")
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", ";")):
                continue
            if stripped.startswith("[") and stripped.endswith("]"):
                in_security = stripped[1:-1].strip() == "Security"
                continue
            if not in_security:
                continue
            key, sep, value = line.partition("=")
            if not sep:
                continue
            key_name = key.strip()
            if key_name == "PreSharedKey":
                candidate = value.strip().lower()
                if len(candidate) == 64 and all(ch in _HEX_LOWER for ch in candidate):
                    psk_hex = candidate
            elif key_name == "Passphrase" and value:
                passphrase = value
        if psk_hex is not None:
            credentials.append(
                WifiCredential(ssid=ssid, psk=psk_hex, key_mgmt="wpa-psk")
            )
        elif passphrase is not None:
            credentials.append(
                WifiCredential(ssid=ssid, psk=passphrase, key_mgmt="sae")
            )
    return credentials


def discover_modules(config_root: Path) -> list[ModuleChoice]:
    """Discover modules under `<config_root>/modules/<layer>/<name>/module.json`."""
    modules_root = config_root / "modules"
    choices: list[ModuleChoice] = []
    for layer in _MODULE_LAYERS:
        layer_dir = modules_root / layer
        names: list[str] = []
        with suppress(OSError), os.scandir(layer_dir) as it:
            for entry in it:
                with suppress(OSError):
                    if entry.is_dir():
                        names.append(entry.name)
        for name in sorted(names):
            manifest_path = layer_dir / name / "module.json"
            text = _read_text(manifest_path, 256 * 1024)
            if text is None:
                continue
            try:
                doc = json.loads(text)
            except ValueError:
                continue
            if not isinstance(doc, dict):
                continue
            raw_label = doc.get("label")
            label = raw_label if isinstance(raw_label, str) and raw_label else name
            raw_requires = doc.get("requires", [])
            requires = (
                tuple(item for item in raw_requires if isinstance(item, str))
                if isinstance(raw_requires, list)
                else ()
            )
            choices.append(
                ModuleChoice(name=name, layer=layer, label=label, requires=requires)
            )
    return choices


def partition_path(disk_path: str, number: int) -> str:
    """Return the partition device path for `disk_path` and 1-based partition `number`."""
    if disk_path and disk_path[-1].isdigit():
        return f"{disk_path}p{number}"
    return f"{disk_path}{number}"


def format_size(num_bytes: int) -> str:
    """Format a byte count as a human-readable binary unit string."""
    value = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(value) < 1024.0 or unit == "PiB":
            if unit == "B":
                return f"{int(num_bytes)} B"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{num_bytes} B"
