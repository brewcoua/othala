"""Interactive Q&A flow and JSON answer loader for the Arch installer."""

import json
import re
import socket
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..ui import prompt
from .detect import (
    Disk,
    HardwareProbe,
    ModuleChoice,
    Partition,
    WifiCredential,
    discover_disks,
    discover_modules,
    format_size,
    live_boot_disk,
    partition_path,
    probe_hardware,
    read_iwd_credentials,
    removable_usb_disks,
)
from .plan import InstallPlan, validate_plan

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_HOSTNAME_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$", re.ASCII)
_USERNAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$", re.ASCII)
_SWAP_RE = re.compile(r"^[1-9]\d*[MGT]$", re.ASCII)
_NETWORK_RE = re.compile(r"^\s*(?:>\s+)?(.+?)\s{2,}(psk|open|8021x|wep)\s+\S+")


@dataclass(frozen=True)
class Secrets:
    luks_passphrase: str | None
    user_password: str
    root_password: str | None


def _warn(message: str) -> None:
    sys.stderr.write(f"warning: {message}\n")
    sys.stderr.flush()


def _info(message: str) -> None:
    sys.stderr.write(f"{message}\n")
    sys.stderr.flush()


def _non_empty(value: str) -> str | None:
    return None if value.strip() else "Value cannot be empty"


def _no_whitespace(value: str) -> str | None:
    if not value.strip() or any(ch.isspace() for ch in value):
        return "Value must be non-empty and contain no whitespace"
    return None


def _validate_hostname(value: str) -> str | None:
    if not _HOSTNAME_RE.match(value):
        return "Hostname must use letters, digits, or internal hyphens (max 63 chars)"
    return None


def _validate_username(value: str) -> str | None:
    if value == "root":
        return "Username cannot be 'root'"
    if not _USERNAME_RE.match(value):
        return "Username must start with a lowercase letter or '_' and use [a-z0-9_-]"
    return None


_MIN_ESP_BYTES = 512 * 1024 * 1024
_ZONEINFO_DIR = Path("/usr/share/zoneinfo")


def _validate_timezone(value: str) -> str | None:
    if problem := _no_whitespace(value):
        return problem
    if value.startswith("/") or ".." in value.split("/"):
        return "Timezone must be a relative zoneinfo path (e.g. Europe/Paris)"
    if _ZONEINFO_DIR.is_dir() and not (_ZONEINFO_DIR / value).is_file():
        return f"Timezone not found in {_ZONEINFO_DIR}: {value}"
    return None


def _validate_swap_size(value: str) -> str | None:
    if not _SWAP_RE.match(value):
        return "Use a positive size with M, G, or T suffix (e.g. 4G, 8G, 512M)"
    return None


def _format_disk(disk: Disk) -> str:
    model = disk.model or "unknown"
    tran = disk.tran or "disk"
    return f"{disk.path}  {format_size(disk.size)}  {model} [{tran}]"


def _format_partition(part: Partition, disk: Disk) -> str:
    fstype = part.fstype or "unknown"
    label = part.partlabel or part.label
    extra = f"  {label}" if label else ""
    disk_hint = disk.model or disk.path
    return f"{part.path}  {format_size(part.size)}  [{fstype}]{extra} ({disk_hint})"


def _format_hardware(hw: HardwareProbe) -> str:
    gpus = ", ".join(hw.gpus) if hw.gpus else "none"
    return f"Detected hardware: chassis={hw.chassis}, cpu={hw.cpu or 'unknown'}, gpus={gpus}"


def _destructive_target(plan: InstallPlan) -> str:
    return plan.target_disk if plan.disk_mode == "whole" else plan.root_partition


def load_answers(
    path: Path,
    *,
    othala_source: str,
    othala_ref: str,
    hw: HardwareProbe | None = None,
    all_modules: Sequence[ModuleChoice] = (),
) -> tuple[InstallPlan, Secrets]:
    """Load an install plan and secrets from a JSON answers file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"Expected a JSON object in {path}")

    raw_disk_mode = data.get("disk_mode", "whole")
    if raw_disk_mode not in ("whole", "custom"):
        raise ValueError(f"Invalid disk_mode: {raw_disk_mode!r}")
    disk_mode: Literal["whole", "custom"] = raw_disk_mode
    target_disk = str(data.get("target_disk", ""))

    efi_partition = data.get("efi_partition")
    if not efi_partition and disk_mode == "whole" and target_disk:
        efi_partition = partition_path(target_disk, 1)
    efi_partition = str(efi_partition or "")

    format_efi = bool(data.get("format_efi", disk_mode == "whole"))

    root_partition = data.get("root_partition")
    if not root_partition and disk_mode == "whole" and target_disk:
        root_partition = partition_path(target_disk, 2)
    root_partition = str(root_partition or "")

    luks_default = hw.chassis == "laptop" if hw is not None else False
    luks = bool(data.get("luks", luks_default))
    luks_passphrase = data.get("luks_passphrase")
    if luks_passphrase is not None:
        luks_passphrase = str(luks_passphrase)
    luks_discard = bool(data.get("luks_discard", True))
    luks_name = str(data.get("luks_name", "cryptroot"))
    luks_header_backup_usb = data.get("luks_header_backup_usb", None)
    if luks_header_backup_usb is not None:
        luks_header_backup_usb = str(luks_header_backup_usb) or None

    raw_fs = data.get("filesystem", "btrfs")
    if raw_fs not in ("btrfs", "ext4"):
        raise ValueError(f"Invalid filesystem: {raw_fs!r}")
    filesystem: Literal["btrfs", "ext4"] = raw_fs
    raw_swap = data.get("swap_size", "4G")
    swap_size = str(raw_swap) if raw_swap else None

    raw_profile = data.get("profile", hw.chassis if hw is not None else "laptop")
    if raw_profile not in ("laptop", "desktop"):
        raise ValueError(f"Invalid profile: {raw_profile!r}")
    profile: Literal["laptop", "desktop"] = raw_profile
    hostname_default = "thurisaz" if profile == "laptop" else "arch"
    hostname = str(data.get("hostname", hostname_default))
    timezone = str(data.get("timezone", "Europe/Paris"))
    locale = str(data.get("locale", "en_US.UTF-8"))
    keymap = str(data.get("keymap", "fr"))
    username = str(data.get("username", "brewen"))
    user_password = str(data.get("user_password", ""))
    raw_root_mode = data.get("root_password_mode", "same")
    if raw_root_mode not in ("same", "separate", "locked"):
        raise ValueError(f"Invalid root_password_mode: {raw_root_mode!r}")
    root_password_mode: Literal["same", "separate", "locked"] = raw_root_mode
    root_password = data.get("root_password", None)
    if root_password is not None:
        root_password = str(root_password)

    raw_country = data.get("reflector_country", None)
    reflector_country = str(raw_country) if raw_country else None

    cpu_vendor = data.get("cpu_vendor", hw.cpu if hw is not None else None)
    if cpu_vendor is not None:
        cpu_vendor = str(cpu_vendor) or None

    if "modules" in data:
        raw_modules = data["modules"]
        modules: tuple[str, ...] | None = (
            None if raw_modules is None else tuple(str(m) for m in raw_modules)
        )
    elif filesystem == "ext4":
        modules = tuple(m.name for m in all_modules if m.name != "snapper")
    else:
        modules = None

    wifi_entries: list[WifiCredential] = []
    for entry in data.get("wifi", ()):
        raw_mgmt = entry.get("key_mgmt", "wpa-psk")
        if raw_mgmt not in ("wpa-psk", "sae"):
            raise ValueError(f"Invalid wifi key_mgmt: {raw_mgmt!r}")
        wifi_entries.append(
            WifiCredential(
                ssid=str(entry["ssid"]),
                psk=str(entry["psk"]),
                key_mgmt=raw_mgmt,
            )
        )
    wifi = tuple(wifi_entries)

    plan = InstallPlan(
        disk_mode=disk_mode,
        target_disk=target_disk,
        efi_partition=efi_partition,
        format_efi=format_efi,
        root_partition=root_partition,
        luks=luks,
        luks_discard=luks_discard,
        luks_name=luks_name,
        luks_header_backup_usb=luks_header_backup_usb,
        filesystem=filesystem,
        swap_size=swap_size,
        hostname=hostname,
        profile=profile,
        timezone=timezone,
        locale=locale,
        keymap=keymap,
        username=username,
        root_password_mode=root_password_mode,
        reflector_country=reflector_country,
        cpu_vendor=cpu_vendor,
        modules=modules,
        wifi=wifi,
        othala_source=othala_source,
        othala_ref=othala_ref,
    )
    secrets = Secrets(
        luks_passphrase=luks_passphrase,
        user_password=user_password,
        root_password=root_password,
    )
    return plan, secrets


def format_summary(plan: InstallPlan) -> str:
    """Human-readable key/value summary of the install plan (never contains secrets)."""
    guard = _destructive_target(plan)
    if plan.disk_mode == "whole":
        destructive = f"WIPE ENTIRE DISK {guard}"
    else:
        destructive = f"FORMAT ROOT PARTITION {guard}"

    if plan.luks:
        luks_parts = [f"LUKS2 ({plan.luks_name})"]
        luks_parts.append("discard=on" if plan.luks_discard else "discard=off")
        if plan.luks_header_backup_usb:
            luks_parts.append(f"header backup -> {plan.luks_header_backup_usb}")
        encryption = ", ".join(luks_parts)
    else:
        encryption = "none"

    if plan.modules is None:
        modules_str = "all"
    elif plan.modules:
        modules_str = f"{len(plan.modules)} selected ({', '.join(plan.modules)})"
    else:
        modules_str = "none"

    wifi_str = ", ".join(w.ssid for w in plan.wifi) if plan.wifi else "none"
    efi_action = "format FAT32" if plan.format_efi else "keep existing"
    mirrors_str = (
        f"reflector ({plan.reflector_country})" if plan.reflector_country else "default"
    )

    rows = [
        ("Destructive target", destructive),
        ("Disk layout", plan.disk_mode),
        ("Target disk", plan.target_disk or "(custom)"),
        ("EFI partition", f"{plan.efi_partition} ({efi_action})"),
        ("Root partition", plan.root_partition),
        ("Encryption", encryption),
        ("Filesystem", plan.filesystem),
        ("Swapfile", plan.swap_size or "none"),
        ("Hostname", plan.hostname),
        ("Profile", plan.profile),
        ("CPU vendor", plan.cpu_vendor or "none"),
        ("Timezone", plan.timezone),
        ("Locale", plan.locale),
        ("Keymap", plan.keymap),
        ("Username", plan.username),
        ("Root account", plan.root_password_mode),
        ("Mirrors", mirrors_str),
        ("Wi-Fi carryover", wifi_str),
        ("Othala modules", modules_str),
        ("Othala source", f"{plan.othala_source} ({plan.othala_ref})"),
    ]
    width = max(len(label) for label, _ in rows)
    lines = ["Install plan summary:", "-" * 60]
    lines.extend(f"  {label:<{width}}  {value}" for label, value in rows)
    lines.append("-" * 60)
    return "\n".join(lines)


def _is_online(
    host: str = "archlinux.org", port: int = 443, timeout: float = 3.0
) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _run_iwctl(*args: str) -> str:
    try:
        proc = subprocess.run(
            ["iwctl", *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        _warn(f"Could not run iwctl: {exc}")
        return ""
    return _ANSI_RE.sub("", proc.stdout)


def _iwctl_devices() -> list[str]:
    output = _run_iwctl("device", "list")
    devices: list[str] = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line or line.startswith(("-", "Devices")):
            continue
        cols = line.split()
        if len(cols) >= 4 and cols[0] != "Name":
            devices.append(cols[0])
    return devices


def _iwctl_networks(device: str) -> list[tuple[str, str]]:
    _run_iwctl("station", device, "scan")
    time.sleep(2)
    output = _run_iwctl("station", device, "get-networks")
    networks: list[tuple[str, str]] = []
    seen: set[str] = set()
    for line in output.splitlines():
        match = _NETWORK_RE.match(line)
        if match:
            ssid = match.group(1).strip()
            security = match.group(2).strip()
            if ssid and ssid not in seen:
                seen.add(ssid)
                networks.append((ssid, security))
    return networks


def _connect_wifi_interactive() -> None:
    _warn("No internet connection detected (archlinux.org:443 unreachable).")
    devices = _iwctl_devices()
    if not devices:
        if prompt.confirm("No wireless devices found. Continue without Wi-Fi?", False):
            return
        raise RuntimeError("No internet connection and no wireless devices available")

    device = (
        devices[0]
        if len(devices) == 1
        else devices[prompt.select("Wireless device?", devices)]
    )

    while not _is_online():
        _info(f"Scanning Wi-Fi networks on {device}...")
        networks = _iwctl_networks(device)
        options = [f"{ssid}  [{security}]" for ssid, security in networks]
        hidden_idx = len(options)
        options.append("Enter hidden SSID manually")
        rescan_idx = len(options)
        options.append("Rescan networks")
        skip_idx = len(options)
        options.append("Skip Wi-Fi setup (continue anyway)")

        choice = prompt.select("Select Wi-Fi network?", options)
        if choice == rescan_idx:
            continue
        if choice == skip_idx:
            return

        if choice == hidden_idx:
            ssid = prompt.text("Hidden Wi-Fi SSID", validator=_non_empty)
            is_open = False
        else:
            ssid, security = networks[choice]
            is_open = security == "open"

        if is_open:
            cmd = ["iwctl", "station", device, "connect", ssid]
        else:
            pw = prompt.password(f"Wi-Fi passphrase for {ssid}", allow_empty=True)
            if pw:
                cmd = ["iwctl", "--passphrase", pw, "station", device, "connect", ssid]
            else:
                cmd = ["iwctl", "station", device, "connect", ssid]

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout).strip()
                _warn(f"iwctl connect failed: {detail or f'exit {proc.returncode}'}")
        except OSError as exc:
            _warn(f"Could not run iwctl: {exc}")

        for _ in range(3):
            if _is_online():
                _info(f"Connected to {ssid}.")
                return
            time.sleep(1)

        _warn("Still offline after connecting. Try again or skip.")


def _apply_keymap(keymap: str) -> None:
    try:
        proc = subprocess.run(["loadkeys", keymap], check=False)
        if proc.returncode != 0:
            _warn(f"loadkeys {keymap} exited with {proc.returncode}; continuing.")
    except OSError as exc:
        _warn(f"Could not run loadkeys: {exc}; continuing.")


def _enable_ntp() -> None:
    try:
        subprocess.run(["timedatectl", "set-ntp", "true"], check=False)
    except OSError:
        pass


def run_interactive(
    config_root: Path,
    *,
    othala_source: str,
    othala_ref: str,
    dry_run: bool = False,
) -> tuple[InstallPlan, Secrets]:
    """Run the interactive Arch installation Q&A flow and return (InstallPlan, Secrets)."""
    # 1. Keymap
    keymap = prompt.text("Console keymap?", "fr", validator=_no_whitespace)
    if not dry_run and keymap:
        _apply_keymap(keymap)

    # 2. Network check
    if not dry_run and not _is_online():
        _connect_wifi_interactive()

    # 3. NTP sync
    if not dry_run:
        _enable_ntp()

    # 4. Probe hardware and discover disks
    hw = probe_hardware()
    boot_disk = None if dry_run else live_boot_disk()
    disks = list(discover_disks(exclude_disk=boot_disk))
    _info(_format_hardware(hw))

    # 5. Disk mode
    mode_idx = prompt.select(
        "Disk layout?",
        [
            "Whole disk (wipe, 1G FAT32 /boot + root)",
            "Custom / dual-boot (keep existing partitions)",
        ],
    )
    if mode_idx == 0:
        if not disks:
            raise RuntimeError("No target disks found")
        disk_idx = prompt.select(
            "Target disk (WILL BE WIPED)?",
            [_format_disk(d) for d in disks],
        )
        chosen = disks[disk_idx]
        disk_mode: Literal["whole", "custom"] = "whole"
        target_disk = chosen.path
        efi_partition = partition_path(chosen.path, 1)
        format_efi = True
        root_partition = partition_path(chosen.path, 2)
        target_rota = chosen.rota
    else:
        disk_mode = "custom"
        if disks and prompt.confirm(
            "Open cfdisk to inspect or edit partitions?", False
        ):
            edit_idx = prompt.select(
                "Disk to open in cfdisk?",
                [_format_disk(d) for d in disks],
            )
            if not dry_run:
                subprocess.run(["cfdisk", disks[edit_idx].path], check=False)
                disks = list(discover_disks(exclude_disk=boot_disk))

        all_parts: list[tuple[Disk, Partition]] = [
            (disk, part) for disk in disks for part in disk.partitions
        ]
        if len(all_parts) < 2:
            raise RuntimeError(
                "Need at least two partitions (EFI + root) for custom layout"
            )

        esp_candidates = sorted(
            all_parts,
            key=lambda pair: (
                0 if pair[1].fstype.lower() == "vfat" else 1,
                pair[1].path,
            ),
        )
        while True:
            esp_idx = prompt.select(
                "EFI System Partition (/boot)?",
                [_format_partition(part, disk) for disk, part in esp_candidates],
            )
            _, esp_part = esp_candidates[esp_idx]
            if 0 < esp_part.size < _MIN_ESP_BYTES:
                _warn(
                    f"{esp_part.path} is {format_size(esp_part.size)}; mounting /boot on an ESP "
                    "smaller than 512 MiB may run out of space with linux-lts and linux kernels."
                )
                if not prompt.confirm("Use this EFI partition anyway?", False):
                    continue
            break
        efi_partition = esp_part.path
        if esp_part.fstype.lower() != "vfat":
            format_efi = prompt.confirm(
                f"Format {esp_part.path} as FAT32 (currently {esp_part.fstype or 'unformatted'})?",
                True,
            )
        else:
            format_efi = prompt.confirm(
                f"Format {esp_part.path} as FAT32 (No keeps existing bootloaders for dual-boot)?",
                False,
            )

        root_candidates = [
            (disk, part) for disk, part in all_parts if part.path != efi_partition
        ]
        root_idx = prompt.select(
            "Target root partition (WILL BE FORMATTED)?",
            [_format_partition(part, disk) for disk, part in root_candidates],
        )
        root_disk, root_part = root_candidates[root_idx]
        root_partition = root_part.path
        target_disk = root_disk.path
        target_rota = root_disk.rota

    # 6. Encryption (LUKS2)
    luks = prompt.confirm("Encrypt root partition with LUKS2?", hw.chassis == "laptop")
    luks_passphrase: str | None = None
    luks_discard = True
    luks_name = "cryptroot"
    luks_header_backup_usb: str | None = None
    if luks:
        luks_passphrase = prompt.password(
            "LUKS passphrase", confirm_question="Confirm LUKS passphrase"
        )
        luks_discard = prompt.confirm(
            "Allow TRIM/discard through LUKS (recommended for SSD)?",
            not target_rota,
        )
        usb_disks = [d for d in removable_usb_disks(disks) if d.path != target_disk]
        usb_targets: list[tuple[str, str]] = []
        for usb in usb_disks:
            if usb.partitions:
                for part in usb.partitions:
                    usb_targets.append((part.path, _format_partition(part, usb)))
            else:
                usb_targets.append((usb.path, _format_disk(usb)))
        if usb_targets:
            usb_options = [
                "None (keep only at /root/cryptroot-header.img)",
                *(label for _, label in usb_targets),
            ]
            usb_idx = prompt.select(
                "Copy LUKS header backup to removable USB?", usb_options, default=0
            )
            if usb_idx > 0:
                luks_header_backup_usb = usb_targets[usb_idx - 1][0]

    # 7. Filesystem
    fs_idx = prompt.select(
        "Root filesystem?",
        ["btrfs + snapper snapshots", "ext4 (plain, no snapshots)"],
        default=0,
    )
    filesystem: Literal["btrfs", "ext4"] = "btrfs" if fs_idx == 0 else "ext4"

    # 8. Swapfile
    swap_choices = ["4G", "8G", "Custom", "None"]
    swap_idx = prompt.select("Swapfile size?", swap_choices, default=0)
    if swap_idx in (0, 1):
        swap_size: str | None = swap_choices[swap_idx]
    elif swap_idx == 2:
        swap_size = prompt.text(
            "Swapfile size (e.g. 16G)", "4G", validator=_validate_swap_size
        )
    else:
        swap_size = None

    # 9. Identity
    hostname = prompt.text(
        "Hostname",
        "thurisaz" if hw.chassis == "laptop" else "arch",
        validator=_validate_hostname,
    )
    profile_idx = prompt.select(
        "Machine profile?",
        ["laptop", "desktop"],
        default=0 if hw.chassis == "laptop" else 1,
    )
    profile: Literal["laptop", "desktop"] = "laptop" if profile_idx == 0 else "desktop"
    timezone = prompt.text("Timezone", "Europe/Paris", validator=_validate_timezone)
    locale = prompt.text("Locale", "en_US.UTF-8", validator=_no_whitespace)
    username = prompt.text("Username", "brewen", validator=_validate_username)
    user_password = prompt.password(
        f"Password for {username}",
        confirm_question=f"Confirm password for {username}",
    )
    root_mode_idx = prompt.select(
        "Root account password?",
        ["Same as user", "Separate password", "Lock root account"],
        default=0,
    )
    root_modes: tuple[Literal["same", "separate", "locked"], ...] = (
        "same",
        "separate",
        "locked",
    )
    root_password_mode = root_modes[root_mode_idx]
    root_password: str | None = None
    if root_password_mode == "separate":
        root_password = prompt.password(
            "Root password", confirm_question="Confirm root password"
        )

    # 10. Mirrors
    reflector_country: str | None = None
    if prompt.confirm("Rank mirrors with reflector before pacstrap?", False):
        reflector_country = prompt.text(
            "Reflector country", "France", validator=_non_empty
        )

    # 11. Othala modules
    all_modules = list(discover_modules(config_root))
    available_modules = (
        all_modules
        if filesystem == "btrfs"
        else [m for m in all_modules if m.name != "snapper"]
    )
    default_names = [m.name for m in available_modules]
    modules_question = (
        "Enable all othala modules?"
        if filesystem == "btrfs"
        else "Enable all othala modules (except snapper)?"
    )
    if prompt.confirm(modules_question, True):
        selected_modules: tuple[str, ...] | None = (
            None if filesystem == "btrfs" else tuple(default_names)
        )
    else:
        ticked = list(range(len(available_modules)))
        labels = [f"{m.name} ({m.layer})  {m.label}" for m in available_modules]
        picked = prompt.multi_select("Select othala modules", labels, ticked=ticked)
        picked_names = [available_modules[i].name for i in picked]
        if filesystem == "btrfs" and len(picked) == len(available_modules):
            selected_modules = None
        else:
            selected_modules = tuple(picked_names)

    # 12. Wi-Fi carryover
    wifi = () if dry_run else tuple(read_iwd_credentials())

    # 13. Build plan, validate, and show summary
    plan = InstallPlan(
        disk_mode=disk_mode,
        target_disk=target_disk,
        efi_partition=efi_partition,
        format_efi=format_efi,
        root_partition=root_partition,
        luks=luks,
        luks_discard=luks_discard,
        luks_name=luks_name,
        luks_header_backup_usb=luks_header_backup_usb,
        filesystem=filesystem,
        swap_size=swap_size,
        hostname=hostname,
        profile=profile,
        timezone=timezone,
        locale=locale,
        keymap=keymap,
        username=username,
        root_password_mode=root_password_mode,
        reflector_country=reflector_country,
        cpu_vendor=hw.cpu,
        modules=selected_modules,
        wifi=wifi,
        othala_source=othala_source,
        othala_ref=othala_ref,
    )
    secrets = Secrets(
        luks_passphrase=luks_passphrase,
        user_password=user_password,
        root_password=root_password,
    )
    errors = validate_plan(plan)
    if errors:
        raise ValueError("Invalid install plan:\n- " + "\n- ".join(errors))

    sys.stderr.write("\n" + format_summary(plan) + "\n\n")
    sys.stderr.flush()

    # 14. Destructive guard
    if not dry_run:
        guard = _destructive_target(plan)
        prompt.text(
            f"Type {guard} to wipe and install",
            validator=lambda v: (
                None if v == guard else f"Must type exact target: {guard}"
            ),
        )

    return plan, secrets
