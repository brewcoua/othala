"""Install plan data model, validation, and config/script renderers (stdlib-only)."""

import json
import re
from dataclasses import dataclass
from typing import Literal

from .detect import WifiCredential

_HOSTNAME_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$", re.ASCII)
_USERNAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$", re.ASCII)
_LUKS_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]+$", re.ASCII)
_SWAP_SIZE_RE = re.compile(r"^[0-9]+[MGT]$", re.ASCII)
_MKINITCPIO_HOOKS_RE = re.compile(r"^[ \t]*HOOKS=\(")
_GRUB_TOP_LEVEL_RE = re.compile(r"^[ \t]*#?[ \t]*GRUB_TOP_LEVEL=")
_GRUB_DEFAULT_RE = re.compile(r"^[ \t]*GRUB_DEFAULT=")
_NM_SLUG_RE = re.compile(r"[^A-Za-z0-9_-]+")

_GRUB_TOP_LEVEL_LINE = 'GRUB_TOP_LEVEL="/boot/vmlinuz-linux-lts"'
_BASE_PACSTRAP_PACKAGES = (
    "base",
    "linux-lts",
    "linux",
    "linux-firmware",
    "grub",
    "efibootmgr",
    "sudo",
    "vim",
    "networkmanager",
    "git",
    "base-devel",
    "uv",
)


@dataclass(frozen=True)
class InstallPlan:
    disk_mode: Literal["whole", "custom"]
    target_disk: str
    efi_partition: str
    format_efi: bool
    root_partition: str
    luks: bool
    luks_discard: bool
    filesystem: Literal["btrfs", "ext4"]
    swap_size: str | None
    hostname: str
    profile: Literal["laptop", "desktop"]
    timezone: str
    locale: str
    keymap: str
    username: str
    root_password_mode: Literal["same", "separate", "locked"]
    reflector_country: str | None
    cpu_vendor: str | None
    modules: tuple[str, ...] | None
    othala_source: str
    othala_ref: str
    luks_name: str = "cryptroot"
    luks_header_backup_usb: str | None = None
    wifi: tuple[WifiCredential, ...] = ()


def pacstrap_packages(plan: InstallPlan) -> list[str]:
    """Return the ordered list of Arch packages to install via `pacstrap`."""
    pkgs = list(_BASE_PACSTRAP_PACKAGES)
    if plan.cpu_vendor == "amd":
        pkgs.append("amd-ucode")
    elif plan.cpu_vendor == "intel":
        pkgs.append("intel-ucode")
    if plan.luks:
        pkgs.append("cryptsetup")
    if plan.filesystem == "btrfs":
        pkgs.extend(("btrfs-progs", "snapper"))
    return pkgs


def render_mkinitcpio_hooks(plan: InstallPlan) -> str:
    """Return the `HOOKS=(...)` assignment line for `/etc/mkinitcpio.conf`."""
    if plan.luks:
        return (
            "HOOKS=(base systemd autodetect microcode modconf kms keyboard "
            "sd-vconsole block sd-encrypt filesystems fsck)"
        )
    return (
        "HOOKS=(base systemd autodetect microcode modconf kms keyboard "
        "sd-vconsole block filesystems fsck)"
    )


def patch_mkinitcpio_conf(original: str, plan: InstallPlan) -> str:
    """Replace the first uncommented `HOOKS=(...)` line, or append it if absent."""
    hooks_line = render_mkinitcpio_hooks(plan)
    lines = original.splitlines()
    replaced = False
    out: list[str] = []
    for line in lines:
        if not replaced and _MKINITCPIO_HOOKS_RE.match(line):
            out.append(hooks_line)
            replaced = True
        else:
            out.append(line)
    if not replaced:
        out.append(hooks_line)
    return "\n".join(out) + "\n"


def render_crypttab(luks_uuid: str, plan: InstallPlan) -> str:
    """Return `/etc/crypttab` contents for `sd-encrypt`."""
    opts = "x-initrd.attach,discard" if plan.luks_discard else "x-initrd.attach"
    return (
        "# <name>  <device>  <password>  <options>\n"
        f"{plan.luks_name}  UUID={luks_uuid}  none  {opts}\n"
    )


def render_snapshots_fstab_line(root_spec: str) -> str:
    """Return the `/etc/fstab` line mounting the `@snapshots` btrfs subvolume."""
    return (
        f"{root_spec}  /.snapshots  btrfs  "
        "rw,noatime,compress=zstd,subvol=@snapshots  0 0\n"
    )


def render_hosts(hostname: str) -> str:
    """Return `/etc/hosts` contents for `hostname`."""
    return (
        "127.0.0.1  localhost\n"
        "::1        localhost\n"
        f"127.0.1.1  {hostname}.localdomain {hostname}\n"
    )


def render_locale_conf(locale: str) -> str:
    """Return `/etc/locale.conf` contents."""
    return f"LANG={locale}\n"


def render_vconsole_conf(keymap: str) -> str:
    """Return `/etc/vconsole.conf` contents."""
    return f"KEYMAP={keymap}\n"


def render_sudoers_wheel() -> str:
    """Return the sudoers drop-in granting `wheel` full sudo privileges."""
    return "%wheel ALL=(ALL:ALL) ALL\n"


def patch_grub_default(original: str) -> str:
    """Ensure `GRUB_TOP_LEVEL="/boot/vmlinuz-linux-lts"` is set in `/etc/default/grub`."""
    lines = original.splitlines()
    for idx, line in enumerate(lines):
        if _GRUB_TOP_LEVEL_RE.match(line):
            lines[idx] = _GRUB_TOP_LEVEL_LINE
            return "\n".join(lines) + "\n"

    for idx, line in enumerate(lines):
        if _GRUB_DEFAULT_RE.match(line):
            lines.insert(idx + 1, _GRUB_TOP_LEVEL_LINE)
            return "\n".join(lines) + "\n"

    lines.append(_GRUB_TOP_LEVEL_LINE)
    return "\n".join(lines) + "\n"


def render_nmconnection(cred: WifiCredential, conn_uuid: str) -> str:
    """Render a NetworkManager `.nmconnection` keyfile for a WPA-PSK or WPA3-SAE Wi-Fi network."""
    return (
        "[connection]\n"
        f"id={cred.ssid}\n"
        f"uuid={conn_uuid}\n"
        "type=wifi\n"
        "autoconnect=true\n"
        "\n"
        "[wifi]\n"
        "mode=infrastructure\n"
        f"ssid={cred.ssid}\n"
        "\n"
        "[wifi-security]\n"
        f"key-mgmt={cred.key_mgmt}\n"
        f"psk={cred.psk}\n"
        "\n"
        "[ipv4]\n"
        "method=auto\n"
        "\n"
        "[ipv6]\n"
        "method=auto\n"
    )


def nmconnection_filename(ssid: str) -> str:
    """Return a safe `<slug>.nmconnection` filename derived from `ssid`."""
    slug = _NM_SLUG_RE.sub("-", ssid).strip("-_") or "wifi"
    return f"{slug}.nmconnection"


def _toml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def render_local_toml(plan: InstallPlan) -> str:
    """Render initial `~/.config/othala/local.toml` for Phase 2 bootstrap/setup.

    When `snapper` is excluded (for example on ext4), seed an empty enabled list
    so `othala bootstrap` (`othala system`) skips snapper files/units before
    `othala setup --modules ...` enables and installs the selected modules.
    When `snapper` is included (or all modules are enabled), omit `[modules]` so
    `othala system` installs snapper files/units and `othala setup` installs
    every selected module cleanly.
    """
    lines = [
        f"hostname = {_toml_str(plan.hostname)}",
        f"profile = {_toml_str(plan.profile)}",
    ]
    if plan.modules is not None and "snapper" not in plan.modules:
        lines.extend(
            [
                "",
                "# Seeded empty before Phase 2 so bootstrap skips snapper; setup populates this.",
                "[modules]",
                "enabled = []",
            ]
        )
    return "\n".join(lines) + "\n"


def render_resume_json(plan: InstallPlan) -> str:
    """Render `/var/lib/othala/install-resume.json` state for Phase 2 resume."""
    payload = {
        "username": plan.username,
        "othala_source": plan.othala_source,
        "othala_ref": plan.othala_ref,
        "modules": list(plan.modules) if plan.modules is not None else None,
        "luks": plan.luks,
        "filesystem": plan.filesystem,
        "luks_header_backup": "/root/cryptroot-header.img" if plan.luks else None,
    }
    return json.dumps(payload, indent=2) + "\n"


def _sh_quote(value: str) -> str:
    return "'" + value.replace("'", "'\"'\"'") + "'"


def _raw_install_sh_url(source: str, ref: str) -> str:
    repo = source.rstrip("/").removesuffix(".git")
    if repo.startswith("https://github.com/"):
        slug = repo.removeprefix("https://github.com/")
        return f"https://raw.githubusercontent.com/{slug}/{ref}/install.sh"
    return f"{repo}/-/raw/{ref}/install.sh"


def render_resume_script(plan: InstallPlan) -> str:
    """Render `/etc/profile.d/99-othala-resume.sh` (sourced POSIX `sh` script)."""
    q_user = _sh_quote(plan.username)
    q_source = _sh_quote(plan.othala_source)
    q_ref = _sh_quote(plan.othala_ref)

    if plan.othala_source.startswith("/"):
        script_path = f"{plan.othala_source.rstrip('/')}/install.sh"
        install_cmd = (
            f"    OTHALA_SOURCE={q_source} OTHALA_REF={q_ref} "
            "OTHALA_MODE=tool OTHALA_NO_PROMPT_NEXT=1 \\\n"
            f"        sh {_sh_quote(script_path)} || return 1"
        )
    else:
        install_url = _raw_install_sh_url(plan.othala_source, plan.othala_ref)
        install_cmd = (
            f"    curl --proto '=https' --tlsv1.2 -fsSL {_sh_quote(install_url)} | \\\n"
            f"        OTHALA_SOURCE={q_source} OTHALA_REF={q_ref} "
            "OTHALA_MODE=tool OTHALA_NO_PROMPT_NEXT=1 sh || return 1"
        )

    if plan.modules:
        modules_csv = _sh_quote(",".join(plan.modules))
        setup_cmd = (
            f'    "$HOME/.local/bin/othala" setup --yes --modules {modules_csv} '
            "|| return 1"
        )
    else:
        setup_cmd = '    "$HOME/.local/bin/othala" setup --yes || return 1'

    checklist_lines = [
        "    printf '\\n%s\\n' 'Othala Phase 2 complete. Manual post-install checklist:'"
    ]
    if plan.luks:
        checklist_lines.append(
            "    printf '%s\\n' '  - Move /root/cryptroot-header.img off-disk to an offline backup'"
        )
    checklist_lines.extend(
        [
            "    printf '%s\\n' '  - Pick your Plasma Global Theme in System Settings'",
            "    printf '%s\\n' '  - Mark trusted Wi-Fi/LAN connections as firewall home zone'",
            "    printf '%s\\n' '  - Restore GPG keys, pass store, NetBird, and LibreWolf profile'",
        ]
    )
    checklist_block = "\n".join(checklist_lines)

    return (
        "# shellcheck shell=sh\n"
        "# Generated by othala installer. Sourced by login shells; never call exit.\n"
        "_othala_resume() {\n"
        "    [ -f /var/lib/othala/install-resume.json ] || return 0\n"
        f'    [ "$(id -un)" = {q_user} ] || return 0\n'
        '    [ "$(tty 2>/dev/null || true)" = "/dev/tty1" ] || return 0\n'
        '    [ -z "${OTHALA_RESUME_ACTIVE:-}" ] || return 0\n'
        "\n"
        "    OTHALA_RESUME_ACTIVE=1\n"
        "    export OTHALA_RESUME_ACTIVE\n"
        "\n"
        "    if ! nm-online -q -t 15; then\n"
        "        printf '%s\\n' 'Network offline; launching nmtui to connect...'\n"
        "        nmtui || true\n"
        "        if ! nm-online -q -t 15; then\n"
        "            printf '%s\\n' 'Still offline. Connect and log in on tty1 again to resume.' >&2\n"
        "            return 1\n"
        "        fi\n"
        "    fi\n"
        "\n"
        f"{install_cmd}\n"
        '    "$HOME/.local/bin/othala" bootstrap --yes --only base || return 1\n'
        '    "$HOME/.local/bin/othala" bootstrap --yes --only helper || return 1\n'
        '    "$HOME/.local/bin/othala" bootstrap --yes --only checkout || return 1\n'
        '    "$HOME/.local/bin/othala" bootstrap --yes --only hardware || return 1\n'
        f"{setup_cmd}\n"
        '    "$HOME/.local/bin/othala" bootstrap --yes --only system || return 1\n'
        "    sudo grub-mkconfig -o /boot/grub/grub.cfg || return 1\n"
        '    "$HOME/.local/bin/othala" doctor || true\n'
        "\n"
        "    sudo rm -f /var/lib/othala/install-resume.json \\\n"
        "        /etc/profile.d/99-othala-resume.sh \\\n"
        "        /etc/issue.d/99-othala-resume.issue || return 1\n"
        "    sudo rm -rf /var/lib/othala/source || return 1\n"
        "\n"
        f"{checklist_block}\n"
        "\n"
        "    printf '\\n%s' 'Reboot into Plasma now? [Y/n] '\n"
        "    read -r _othala_reboot || _othala_reboot=n\n"
        '    case "$_othala_reboot" in\n'
        "        '' | y | Y | yes | YES)\n"
        "            unset _othala_reboot\n"
        "            sudo systemctl reboot\n"
        "            ;;\n"
        "    esac\n"
        "    unset _othala_reboot\n"
        "}\n"
        "\n"
        "_othala_resume\n"
        "unset -f _othala_resume\n"
        "unset OTHALA_RESUME_ACTIVE\n"
    )


def render_resume_issue(plan: InstallPlan) -> str:
    """Render `/etc/issue.d/99-othala-resume.issue` login banner."""
    return (
        "\n"
        f"Othala install Phase 2 pending: log in as {plan.username} on tty1 to resume.\n"
        "\n"
    )


def _has_whitespace(value: str) -> bool:
    return any(ch.isspace() for ch in value)


def validate_plan(plan: InstallPlan) -> list[str]:
    """Validate `plan` fields and return a list of error messages (empty = valid)."""
    errors: list[str] = []

    if plan.disk_mode == "whole" and not plan.target_disk.strip():
        errors.append("target_disk is required when disk_mode is 'whole'")

    if not plan.efi_partition.strip():
        errors.append("efi_partition is required")
    if not plan.root_partition.strip():
        errors.append("root_partition is required")
    if (
        plan.efi_partition.strip()
        and plan.root_partition.strip()
        and plan.efi_partition == plan.root_partition
    ):
        errors.append("efi_partition and root_partition must be different")

    if not _HOSTNAME_RE.fullmatch(plan.hostname):
        errors.append(
            f"invalid hostname {plan.hostname!r}: must be a 1-63 char RFC 1123 label"
        )

    if plan.username == "root" or not _USERNAME_RE.fullmatch(plan.username):
        errors.append(
            f"invalid username {plan.username!r}: must match ^[a-z_][a-z0-9_-]{{0,31}}$ and not be 'root'"
        )

    if not _LUKS_NAME_RE.fullmatch(plan.luks_name):
        errors.append(
            f"invalid luks_name {plan.luks_name!r}: must match ^[a-zA-Z0-9_-]+$"
        )

    if plan.swap_size is not None and (
        not _SWAP_SIZE_RE.fullmatch(plan.swap_size) or int(plan.swap_size[:-1]) <= 0
    ):
        errors.append(
            f"invalid swap_size {plan.swap_size!r}: expected positive size like '8G' or '512M'"
        )

    if not plan.keymap.strip() or _has_whitespace(plan.keymap):
        errors.append("keymap must be a non-empty value without whitespace")

    if (
        not plan.timezone.strip()
        or _has_whitespace(plan.timezone)
        or plan.timezone.startswith("/")
        or ".." in plan.timezone.split("/")
    ):
        errors.append("timezone must be a relative zoneinfo path without whitespace")

    if plan.filesystem == "ext4" and (
        plan.modules is None or "snapper" in plan.modules
    ):
        errors.append(
            "snapper module requires btrfs; exclude 'snapper' from modules when filesystem is 'ext4'"
        )

    if not plan.locale.strip() or _has_whitespace(plan.locale):
        errors.append("locale must be a non-empty value without whitespace")

    if (
        not plan.othala_source.strip()
        or _has_whitespace(plan.othala_source)
        or not (
            plan.othala_source.startswith("https://")
            or plan.othala_source.startswith("/")
        )
    ):
        errors.append(
            f"invalid othala_source {plan.othala_source!r}: must be an https:// URL or absolute path"
        )

    if (
        not plan.othala_ref.strip()
        or _has_whitespace(plan.othala_ref)
        or plan.othala_ref.startswith("-")
    ):
        errors.append(
            f"invalid othala_ref {plan.othala_ref!r}: must be non-empty and not start with '-'"
        )

    return errors
