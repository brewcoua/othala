"""Execute an Arch Linux installation plan from the live ISO (stdlib-only)."""

import os
import re
import shlex
import shutil
import subprocess
import sys
import uuid
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from .detect import WifiCredential
from .plan import (
    InstallPlan,
    nmconnection_filename,
    pacstrap_packages,
    patch_grub_default,
    patch_mkinitcpio_conf,
    render_crypttab,
    render_hosts,
    render_local_toml,
    render_locale_conf,
    render_mkinitcpio_hooks,
    render_nmconnection,
    render_resume_issue,
    render_resume_json,
    render_resume_script,
    render_snapshots_fstab_line,
    render_sudoers_wheel,
    render_vconsole_conf,
    validate_plan,
)
from .prompt_flow import Secrets, format_summary

_BTRFS_SUBVOLUMES = ("@", "@home", "@snapshots", "@var_log", "@var_cache", "@swap")
_TEMP_HEADER_BACKUP = Path("/tmp/cryptroot-header.img")
_TEMP_USB_MOUNT = Path("/tmp/othala-usb-backup")


class InstallError(Exception):
    """Raised when plan validation or an installation step fails."""


def _open_private(path: Path, mode: int) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    os.chmod(path, mode)
    return fd


def _write_file(path: Path, content: str, mode: int = 0o644) -> None:
    fd = _open_private(path, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(content)


def _copy_private_file(src: Path, dst: Path, mode: int) -> None:
    fd = _open_private(dst, mode)
    with src.open("rb") as reader, os.fdopen(fd, "wb") as writer:
        shutil.copyfileobj(reader, writer)


def _nmconnection_entries(
    wifi: Sequence[WifiCredential],
) -> list[tuple[WifiCredential, str, str]]:
    """Return `(cred, uuid, unique_filename)` entries, disambiguating slug collisions."""
    used: set[str] = set()
    entries: list[tuple[WifiCredential, str, str]] = []
    for cred in wifi:
        conn_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"othala-wifi-{cred.ssid}"))
        filename = nmconnection_filename(cred.ssid)
        if filename in used:
            stem = filename.removesuffix(".nmconnection")
            filename = f"{stem}-{conn_uuid[:8]}.nmconnection"
        used.add(filename)
        entries.append((cred, conn_uuid, filename))
    return entries


def _usb_header_backup_path(mount_dir: Path, plan: InstallPlan) -> Path:
    """Return a non-overwriting LUKS header backup filename on `mount_dir`."""
    base = f"{plan.hostname}-{plan.luks_name}-header"
    candidate = mount_dir / f"{base}.img"
    if not candidate.exists():
        return candidate
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return mount_dir / f"{base}-{stamp}.img"


def _find_root_spec(fstab_text: str) -> str:
    for raw_line in fstab_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.split()
        if len(fields) >= 2 and fields[1] == "/":
            return fields[0]
    raise InstallError("could not find root mount '/' in generated fstab")


def _uncomment_locale(locale_gen_text: str, locale: str) -> str:
    active_re = re.compile(rf"^[ \t]*{re.escape(locale)}(?:\s|$)")
    commented_re = re.compile(rf"^[ \t]*#[ \t]*({re.escape(locale)}(?:\s.*)?)$")
    lines = locale_gen_text.splitlines()
    for line in lines:
        if active_re.match(line):
            return "\n".join(lines) + "\n"
    for idx, line in enumerate(lines):
        match = commented_re.match(line)
        if match:
            lines[idx] = match.group(1)
            return "\n".join(lines) + "\n"
    entry = locale if any(ch.isspace() for ch in locale) else f"{locale} UTF-8"
    lines.append(entry)
    return "\n".join(lines) + "\n"


def _planned_steps(plan: InstallPlan) -> list[str]:
    steps: list[str] = []
    if plan.reflector_country:
        steps.append(f"Rank pacman mirrors with reflector ({plan.reflector_country})")
    if plan.disk_mode == "whole":
        steps.append(f"Partition {plan.target_disk} (GPT: 1G EFI + Linux root)")
    if plan.format_efi:
        steps.append(f"Format EFI partition {plan.efi_partition} as FAT32")
    if plan.luks:
        steps.append(
            f"Format LUKS2 on {plan.root_partition}, back up header, open as {plan.luks_name}"
        )
    root_dev = f"/dev/mapper/{plan.luks_name}" if plan.luks else plan.root_partition
    if plan.filesystem == "btrfs":
        steps.append(
            f"Format {root_dev} as btrfs, create subvolumes {', '.join(_BTRFS_SUBVOLUMES)}, mount /mnt and /mnt/boot"
        )
    else:
        steps.append(f"Format {root_dev} as ext4 and mount /mnt and /mnt/boot")
    pkgs = pacstrap_packages(plan)
    steps.append(f"pacstrap -K /mnt ({len(pkgs)} packages)")
    if plan.swap_size:
        swap_path = (
            "/mnt/swap/swapfile" if plan.filesystem == "btrfs" else "/mnt/swapfile"
        )
        steps.append(f"Create and activate {plan.swap_size} swapfile at {swap_path}")
    steps.append("Generate /mnt/etc/fstab (genfstab -U)")
    steps.append(
        f"Configure timezone ({plan.timezone}), locale ({plan.locale}), keymap ({plan.keymap}), hostname ({plan.hostname})"
    )
    steps.append(
        f"Create user {plan.username} (wheel), set passwords (root: {plan.root_password_mode}), write sudoers"
    )
    if plan.luks:
        steps.append(
            "Write /mnt/etc/crypttab and install /mnt/root/cryptroot-header.img"
        )
    steps.append("Patch /mnt/etc/mkinitcpio.conf and run mkinitcpio -P")
    steps.append("Patch /mnt/etc/default/grub, run grub-install and grub-mkconfig")
    steps.append("Enable NetworkManager.service and fstrim.timer")
    if plan.filesystem == "btrfs":
        steps.append("Initialize snapper root config and mount /.snapshots")
    if plan.wifi:
        steps.append(f"Carry over {len(plan.wifi)} Wi-Fi NetworkManager connection(s)")
    steps.append(
        "Seed Phase 2 files (local.toml, install-resume.json, 99-othala-resume.sh, 99-othala-resume.issue)"
    )
    steps.append("Copy install log to /mnt/var/log/othala-install.log and unmount")
    return steps


def _render_dry_run(plan: InstallPlan) -> str:
    sections: list[str] = [format_summary(plan), ""]
    sections.append("Planned steps (dry run; no commands executed, no files written):")
    for idx, description in enumerate(_planned_steps(plan), start=1):
        sections.append(f"  {idx:2d}. {description}")

    sections.append("")
    sections.append("pacstrap packages:")
    sections.append("  " + " ".join(pacstrap_packages(plan)))

    sections.append("")
    sections.append("/etc/mkinitcpio.conf HOOKS:")
    sections.append("  " + render_mkinitcpio_hooks(plan))

    if plan.luks:
        sections.append("")
        sections.append("/etc/crypttab:")
        sections.append(render_crypttab("<LUKS-UUID>", plan).rstrip())

    if plan.filesystem == "btrfs":
        root_spec = f"/dev/mapper/{plan.luks_name}" if plan.luks else "UUID=<ROOT-UUID>"
        sections.append("")
        sections.append("/etc/fstab @snapshots entry:")
        sections.append("  " + render_snapshots_fstab_line(root_spec).rstrip())

    sections.append("")
    sections.append(f"/home/{plan.username}/.config/othala/local.toml:")
    sections.append(render_local_toml(plan).rstrip())

    sections.append("")
    sections.append("/var/lib/othala/install-resume.json:")
    sections.append(render_resume_json(plan).rstrip())

    sections.append("")
    sections.append("NetworkManager Wi-Fi connection files:")
    if plan.wifi:
        for _, _, filename in _nmconnection_entries(plan.wifi):
            sections.append(f"  /etc/NetworkManager/system-connections/{filename}")
    else:
        sections.append("  (none)")

    sections.append("")
    sections.append("/etc/profile.d/99-othala-resume.sh:")
    sections.append(render_resume_script(plan).rstrip())
    return "\n".join(sections) + "\n"


def _validate_secrets(plan: InstallPlan, secrets: Secrets) -> None:
    if plan.luks and not secrets.luks_passphrase:
        raise InstallError("LUKS passphrase is required when LUKS is enabled")
    if not secrets.user_password:
        raise InstallError(f"password is required for user {plan.username!r}")
    if plan.root_password_mode == "separate" and not secrets.root_password:
        raise InstallError(
            "root password is required when root_password_mode is 'separate'"
        )


def execute_plan(
    plan: InstallPlan,
    secrets: Secrets,
    *,
    dry_run: bool = False,
    log_path: Path = Path("/tmp/othala-install.log"),
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    target_root: Path = Path("/mnt"),
) -> None:
    """Validate and execute `plan`, or print a preview to stderr when `dry_run` is True."""
    errors = validate_plan(plan)
    if errors:
        raise InstallError("Invalid install plan:\n- " + "\n- ".join(errors))

    if dry_run:
        sys.stderr.write(_render_dry_run(plan))
        sys.stderr.flush()
        return

    _validate_secrets(plan, secrets)

    swap_active_path: str | None = None
    mounted = False
    luks_opened = False

    log_fd = _open_private(log_path, 0o600)
    with os.fdopen(log_fd, "w", encoding="utf-8") as log_file:
        _run_steps(
            plan=plan,
            secrets=secrets,
            log_path=log_path,
            log_file=log_file,
            runner=runner,
            target_root=target_root,
            state={
                "swap_active_path": swap_active_path,
                "mounted": mounted,
                "luks_opened": luks_opened,
            },
        )


def _run_steps(
    *,
    plan: InstallPlan,
    secrets: Secrets,
    log_path: Path,
    log_file: TextIO,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    target_root: Path,
    state: dict[str, object],
) -> None:
    def _log(message: str) -> None:
        log_file.write(f"{message}\n")
        log_file.flush()

    def _step(message: str) -> None:
        _log(f"==> {message}")
        sys.stderr.write(f"==> {message}\n")
        sys.stderr.flush()

    def _warn(message: str) -> None:
        _log(f"WARNING: {message}")
        sys.stderr.write(f"warning: {message}\n")
        sys.stderr.flush()

    def _cmd(
        argv: list[str],
        *,
        input_text: str | None = None,
        capture: bool = False,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        rendered = shlex.join(argv)
        _log(f"$ {rendered}")
        try:
            proc = runner(
                argv,
                input=input_text,
                text=True,
                capture_output=capture,
                check=False,
            )
        except OSError as exc:
            raise InstallError(f"could not execute {rendered}: {exc}") from exc
        if capture and proc.stderr:
            _log(proc.stderr.rstrip())
        if check and proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip() if capture else ""
            suffix = f": {detail}" if detail else ""
            raise InstallError(
                f"command failed ({proc.returncode}): {rendered}{suffix}"
            )
        return proc

    def _teardown(*, strict: bool = False) -> None:
        failures: list[str] = []
        _TEMP_HEADER_BACKUP.unlink(missing_ok=True)

        swap_path = state["swap_active_path"]
        if isinstance(swap_path, str):
            state["swap_active_path"] = None
            try:
                proc = _cmd(["swapoff", swap_path], check=False)
                if proc.returncode != 0:
                    msg = f"swapoff {swap_path} exited with {proc.returncode}"
                    _warn(msg)
                    failures.append(msg)
            except (InstallError, OSError) as exc:
                msg = f"swapoff {swap_path} failed during cleanup: {exc}"
                _warn(msg)
                failures.append(msg)

        if state["mounted"]:
            state["mounted"] = False
            try:
                proc = _cmd(["umount", "-R", str(target_root)], check=False)
                if proc.returncode != 0:
                    msg = f"umount -R {target_root} exited with {proc.returncode}"
                    _warn(msg)
                    failures.append(msg)
            except (InstallError, OSError) as exc:
                msg = f"umount -R {target_root} failed during cleanup: {exc}"
                _warn(msg)
                failures.append(msg)

        if state["luks_opened"]:
            state["luks_opened"] = False
            try:
                proc = _cmd(["cryptsetup", "close", plan.luks_name], check=False)
                if proc.returncode != 0:
                    msg = f"cryptsetup close {plan.luks_name} exited with {proc.returncode}"
                    _warn(msg)
                    failures.append(msg)
            except (InstallError, OSError) as exc:
                msg = f"cryptsetup close {plan.luks_name} failed during cleanup: {exc}"
                _warn(msg)
                failures.append(msg)

        if strict and failures:
            raise InstallError("clean unmount failed: " + "; ".join(failures))

    target_str = str(target_root)

    try:
        # 1. Optional reflector
        if plan.reflector_country:
            _step(f"Ranking mirrors with reflector ({plan.reflector_country})")
            _cmd(
                [
                    "reflector",
                    "--country",
                    plan.reflector_country,
                    "--age",
                    "12",
                    "--protocol",
                    "https",
                    "--sort",
                    "rate",
                    "--save",
                    "/etc/pacman.d/mirrorlist",
                ]
            )

        # 2. Partitioning
        if plan.disk_mode == "whole":
            _step(f"Partitioning {plan.target_disk}")
            _cmd(["sgdisk", "--zap-all", plan.target_disk])
            _cmd(
                [
                    "sgdisk",
                    "-n",
                    "1:0:+1G",
                    "-t",
                    "1:ef00",
                    "-c",
                    "1:EFI",
                    plan.target_disk,
                ]
            )
            _cmd(
                [
                    "sgdisk",
                    "-n",
                    "2:0:0",
                    "-t",
                    "2:8300",
                    "-c",
                    "2:Linux",
                    plan.target_disk,
                ]
            )
            _cmd(["partprobe", plan.target_disk])
            _cmd(["udevadm", "settle"])

        # 3. Format ESP
        if plan.format_efi:
            _step(f"Formatting EFI partition {plan.efi_partition}")
            _cmd(["mkfs.fat", "-F32", plan.efi_partition])

        # 4. Optional LUKS2
        if plan.luks:
            assert secrets.luks_passphrase
            _step(f"Setting up LUKS2 on {plan.root_partition}")
            _cmd(
                [
                    "cryptsetup",
                    "luksFormat",
                    "--batch-mode",
                    "--key-file",
                    "-",
                    plan.root_partition,
                ],
                input_text=secrets.luks_passphrase,
            )
            _TEMP_HEADER_BACKUP.unlink(missing_ok=True)
            _cmd(
                [
                    "cryptsetup",
                    "luksHeaderBackup",
                    plan.root_partition,
                    "--header-backup-file",
                    str(_TEMP_HEADER_BACKUP),
                ]
            )
            if _TEMP_HEADER_BACKUP.exists():
                os.chmod(_TEMP_HEADER_BACKUP, 0o600)
            _cmd(
                [
                    "cryptsetup",
                    "open",
                    "--key-file",
                    "-",
                    plan.root_partition,
                    plan.luks_name,
                ],
                input_text=secrets.luks_passphrase,
            )
            state["luks_opened"] = True
            root_dev = f"/dev/mapper/{plan.luks_name}"
        else:
            root_dev = plan.root_partition

        # 5. Filesystem & mounts
        _step(f"Creating {plan.filesystem} filesystem on {root_dev} and mounting")
        if plan.filesystem == "btrfs":
            _cmd(["mkfs.btrfs", "-f", "-L", "arch", root_dev])
            _cmd(["mount", root_dev, target_str])
            state["mounted"] = True
            for subvol in _BTRFS_SUBVOLUMES:
                _cmd(["btrfs", "subvolume", "create", str(target_root / subvol)])
            _cmd(["umount", target_str])
            state["mounted"] = False

            _cmd(
                ["mount", "-o", "noatime,compress=zstd,subvol=@", root_dev, target_str]
            )
            state["mounted"] = True
            _cmd(
                [
                    "mount",
                    "--mkdir",
                    "-o",
                    "noatime,compress=zstd,subvol=@home",
                    root_dev,
                    str(target_root / "home"),
                ]
            )
            _cmd(
                [
                    "mount",
                    "--mkdir",
                    "-o",
                    "noatime,compress=zstd,subvol=@var_log",
                    root_dev,
                    str(target_root / "var/log"),
                ]
            )
            _cmd(
                [
                    "mount",
                    "--mkdir",
                    "-o",
                    "noatime,compress=zstd,subvol=@var_cache",
                    root_dev,
                    str(target_root / "var/cache"),
                ]
            )
            _cmd(
                [
                    "mount",
                    "--mkdir",
                    "-o",
                    "noatime,subvol=@swap",
                    root_dev,
                    str(target_root / "swap"),
                ]
            )
        else:
            _cmd(["mkfs.ext4", "-F", "-L", "arch", root_dev])
            _cmd(["mount", root_dev, target_str])
            state["mounted"] = True

        _cmd(["mount", "--mkdir", plan.efi_partition, str(target_root / "boot")])

        # 6. pacstrap
        _step("Installing base packages with pacstrap")
        _cmd(["pacstrap", "-K", target_str, *pacstrap_packages(plan)])

        # 7. Optional swapfile
        if plan.swap_size:
            swap_file = (
                target_root / "swap/swapfile"
                if plan.filesystem == "btrfs"
                else target_root / "swapfile"
            )
            _step(f"Creating {plan.swap_size} swapfile at {swap_file}")
            _cmd(["mkswap", "--size", plan.swap_size, "--file", str(swap_file)])
            _cmd(["swapon", str(swap_file)])
            state["swap_active_path"] = str(swap_file)

        # 8. fstab
        _step("Generating /etc/fstab")
        fstab_proc = _cmd(["genfstab", "-U", target_str], capture=True)
        fstab_text = fstab_proc.stdout
        if plan.filesystem == "btrfs":
            root_spec = _find_root_spec(fstab_text)
            if fstab_text and not fstab_text.endswith("\n"):
                fstab_text += "\n"
            fstab_text += render_snapshots_fstab_line(root_spec)
        _write_file(target_root / "etc/fstab", fstab_text, 0o644)

        # 9. System identity
        _step("Configuring timezone, locale, keymap, and hostname")
        zoneinfo_dir = target_root / "usr/share/zoneinfo"
        if zoneinfo_dir.is_dir() and not (zoneinfo_dir / plan.timezone).is_file():
            raise InstallError(
                f"timezone not found in target system: {plan.timezone!r}"
            )
        localtime = target_root / "etc/localtime"
        localtime.parent.mkdir(parents=True, exist_ok=True)
        localtime.unlink(missing_ok=True)
        os.symlink(f"/usr/share/zoneinfo/{plan.timezone}", localtime)
        _cmd(["arch-chroot", target_str, "hwclock", "--systohc"])

        locale_gen_path = target_root / "etc/locale.gen"
        locale_gen_orig = (
            locale_gen_path.read_text(encoding="utf-8")
            if locale_gen_path.exists()
            else ""
        )
        _write_file(
            locale_gen_path,
            _uncomment_locale(locale_gen_orig, plan.locale),
            0o644,
        )
        _cmd(["arch-chroot", target_str, "locale-gen"])
        _write_file(
            target_root / "etc/locale.conf", render_locale_conf(plan.locale), 0o644
        )
        _write_file(
            target_root / "etc/vconsole.conf", render_vconsole_conf(plan.keymap), 0o644
        )
        _write_file(target_root / "etc/hostname", f"{plan.hostname}\n", 0o644)
        _write_file(target_root / "etc/hosts", render_hosts(plan.hostname), 0o644)

        # 10. Users & sudo
        _step(f"Creating user {plan.username} and configuring sudo")
        _cmd(
            [
                "arch-chroot",
                target_str,
                "useradd",
                "-m",
                "-G",
                "wheel",
                "-s",
                "/bin/bash",
                plan.username,
            ]
        )
        _cmd(
            ["arch-chroot", target_str, "chpasswd"],
            input_text=f"{plan.username}:{secrets.user_password}\n",
        )
        if plan.root_password_mode == "same":
            _cmd(
                ["arch-chroot", target_str, "chpasswd"],
                input_text=f"root:{secrets.user_password}\n",
            )
        elif plan.root_password_mode == "separate":
            assert secrets.root_password
            _cmd(
                ["arch-chroot", target_str, "chpasswd"],
                input_text=f"root:{secrets.root_password}\n",
            )
        elif plan.root_password_mode == "locked":
            _cmd(["arch-chroot", target_str, "passwd", "-l", "root"])
        else:
            raise InstallError(
                f"unsupported root_password_mode: {plan.root_password_mode!r}"
            )
        _write_file(
            target_root / "etc/sudoers.d/10-wheel", render_sudoers_wheel(), 0o440
        )

        # 11. LUKS target config
        if plan.luks:
            _step("Writing /etc/crypttab and saving LUKS header backup")
            blkid_proc = _cmd(
                ["blkid", "-s", "UUID", "-o", "value", plan.root_partition],
                capture=True,
            )
            luks_uuid = blkid_proc.stdout.strip()
            if not luks_uuid:
                raise InstallError(
                    f"could not determine LUKS UUID for {plan.root_partition}"
                )
            _write_file(
                target_root / "etc/crypttab",
                render_crypttab(luks_uuid, plan),
                0o644,
            )
            header_dst = target_root / "root/cryptroot-header.img"
            _copy_private_file(_TEMP_HEADER_BACKUP, header_dst, 0o600)
            _TEMP_HEADER_BACKUP.unlink(missing_ok=True)

            if plan.luks_header_backup_usb:
                usb_mounted = False
                try:
                    _TEMP_USB_MOUNT.mkdir(parents=True, exist_ok=True)
                    _cmd(["mount", plan.luks_header_backup_usb, str(_TEMP_USB_MOUNT)])
                    usb_mounted = True
                    usb_dst = _usb_header_backup_path(_TEMP_USB_MOUNT, plan)
                    shutil.copyfile(header_dst, usb_dst)
                    _cmd(["sync"])
                except (InstallError, OSError) as exc:
                    _warn(
                        f"could not copy LUKS header backup to "
                        f"{plan.luks_header_backup_usb}: {exc}"
                    )
                finally:
                    if usb_mounted:
                        try:
                            umount_usb = _cmd(
                                ["umount", str(_TEMP_USB_MOUNT)], check=False
                            )
                            if umount_usb.returncode != 0:
                                _warn(
                                    f"umount {_TEMP_USB_MOUNT} exited with {umount_usb.returncode}"
                                )
                        except (InstallError, OSError) as exc:
                            _warn(f"could not unmount {_TEMP_USB_MOUNT}: {exc}")

        # 12. Initramfs
        _step("Configuring mkinitcpio and building initramfs")
        mkinitcpio_path = target_root / "etc/mkinitcpio.conf"
        mkinitcpio_orig = (
            mkinitcpio_path.read_text(encoding="utf-8")
            if mkinitcpio_path.exists()
            else ""
        )
        _write_file(
            mkinitcpio_path, patch_mkinitcpio_conf(mkinitcpio_orig, plan), 0o644
        )
        _cmd(["arch-chroot", target_str, "mkinitcpio", "-P"])

        # 13. Bootloader (GRUB)
        _step("Installing GRUB bootloader")
        grub_path = target_root / "etc/default/grub"
        grub_orig = grub_path.read_text(encoding="utf-8") if grub_path.exists() else ""
        _write_file(grub_path, patch_grub_default(grub_orig), 0o644)
        _cmd(
            [
                "arch-chroot",
                target_str,
                "grub-install",
                "--target=x86_64-efi",
                "--efi-directory=/boot",
                "--bootloader-id=GRUB",
            ]
        )
        _cmd(
            [
                "arch-chroot",
                target_str,
                "grub-mkconfig",
                "-o",
                "/boot/grub/grub.cfg",
            ]
        )

        # 14. Services
        _step("Enabling system services")
        _cmd(
            [
                "arch-chroot",
                target_str,
                "systemctl",
                "enable",
                "NetworkManager.service",
            ]
        )
        fstrim_proc = _cmd(
            ["arch-chroot", target_str, "systemctl", "enable", "fstrim.timer"],
            check=False,
        )
        if fstrim_proc.returncode != 0:
            _warn(f"systemctl enable fstrim.timer exited with {fstrim_proc.returncode}")

        # 15. Snapper init
        if plan.filesystem == "btrfs":
            _step("Initializing snapper configuration for /")
            _cmd(
                [
                    "arch-chroot",
                    target_str,
                    "snapper",
                    "--no-dbus",
                    "-c",
                    "root",
                    "create-config",
                    "/",
                ]
            )
            _cmd(
                [
                    "arch-chroot",
                    target_str,
                    "btrfs",
                    "subvolume",
                    "delete",
                    "/.snapshots",
                ]
            )
            _cmd(["arch-chroot", target_str, "mkdir", "/.snapshots"])
            _cmd(["arch-chroot", target_str, "mount", "/.snapshots"])

        # 16. Wi-Fi carry-over
        if plan.wifi:
            _step(f"Writing {len(plan.wifi)} NetworkManager Wi-Fi profile(s)")
            nm_dir = target_root / "etc/NetworkManager/system-connections"
            for cred, conn_uuid, filename in _nmconnection_entries(plan.wifi):
                conn_path = nm_dir / filename
                _write_file(conn_path, render_nmconnection(cred, conn_uuid), 0o600)

        # 17. Phase 2 seeding
        _step("Seeding Phase 2 bootstrap resume files")
        resume_plan = plan
        if plan.othala_source.startswith("/"):
            staged_rel = "var/lib/othala/source"
            staged_dst = target_root / staged_rel
            staged_dst.parent.mkdir(parents=True, exist_ok=True)
            _cmd(["git", "clone", "--quiet", "--", plan.othala_source, str(staged_dst)])
            resume_plan = replace(plan, othala_source=f"/{staged_rel}")
        _write_file(
            target_root / "home" / plan.username / ".config/othala/local.toml",
            render_local_toml(resume_plan),
            0o644,
        )
        _cmd(
            [
                "arch-chroot",
                target_str,
                "chown",
                "-R",
                f"{plan.username}:{plan.username}",
                f"/home/{plan.username}/.config",
            ]
        )
        _write_file(
            target_root / "var/lib/othala/install-resume.json",
            render_resume_json(resume_plan),
            0o644,
        )
        _write_file(
            target_root / "etc/profile.d/99-othala-resume.sh",
            render_resume_script(resume_plan),
            0o644,
        )
        _write_file(
            target_root / "etc/issue.d/99-othala-resume.issue",
            render_resume_issue(resume_plan),
            0o644,
        )

        # 18. Persist install log and cleanly unmount
        _step("Saving install log and unmounting target filesystems")
        log_file.flush()
        _copy_private_file(log_path, target_root / "var/log/othala-install.log", 0o600)
        _teardown(strict=True)
    finally:
        _teardown(strict=False)
