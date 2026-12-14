"""CLI entry point for the Arch live-ISO installer (`python3 -m othala.installer`)."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from ..ui import prompt
from .detect import discover_modules, is_live_iso, is_uefi, probe_hardware
from .execute import InstallError, execute_plan
from .prompt_flow import load_answers, run_interactive

_DEFAULT_SOURCE = "https://github.com/brewcoua/othala.git"
_DEFAULT_REF = "master"


def _default_config_root() -> Path:
    return Path(__file__).resolve().parents[3] / "config"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="othala.installer",
        description="Automated Arch Linux installer for Othala.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and preview generated configs without modifying disks.",
    )
    parser.add_argument(
        "--answers",
        type=Path,
        default=None,
        metavar="PATH",
        help="Load install plan and secrets from a JSON answers file.",
    )
    parser.add_argument(
        "--source",
        default=os.environ.get("OTHALA_SOURCE", _DEFAULT_SOURCE),
        help="Othala repository URL or absolute local path.",
    )
    parser.add_argument(
        "--ref",
        default=os.environ.get("OTHALA_REF", _DEFAULT_REF),
        help="Othala Git branch, tag, or commit ID.",
    )
    parser.add_argument(
        "--no-reboot",
        action="store_true",
        help="Skip the reboot prompt after installation completes.",
    )
    parser.add_argument(
        "--config-root",
        type=Path,
        default=None,
        metavar="PATH",
        help="Override the Othala config directory used for module discovery.",
    )
    return parser


def _err(message: str) -> int:
    sys.stderr.write(f"error: {message}\n")
    sys.stderr.flush()
    return 1


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if not args.dry_run:
        if not is_live_iso():
            return _err(
                "must run from the Arch Linux live ISO (/run/archiso not found); "
                "pass --dry-run to preview on an installed system"
            )
        if os.geteuid() != 0:
            return _err("must run as root inside the Arch live ISO")
        if not is_uefi():
            return _err("UEFI boot is required (/sys/firmware/efi/efivars not found)")

    config_root = (
        args.config_root if args.config_root is not None else _default_config_root()
    )

    try:
        if args.answers is not None:
            if not args.dry_run:
                try:
                    subprocess.run(["timedatectl", "set-ntp", "true"], check=False)
                except OSError:
                    pass
            hw = probe_hardware()
            modules = discover_modules(config_root)
            plan, secrets = load_answers(
                args.answers,
                othala_source=args.source,
                othala_ref=args.ref,
                hw=hw,
                all_modules=modules,
            )
        else:
            plan, secrets = run_interactive(
                config_root,
                othala_source=args.source,
                othala_ref=args.ref,
                dry_run=args.dry_run,
            )

        execute_plan(plan, secrets, dry_run=args.dry_run)

        if (
            not args.dry_run
            and not args.no_reboot
            and prompt.confirm("Installation complete. Reboot now?", True)
        ):
            subprocess.run(["systemctl", "reboot"], check=False)
    except KeyboardInterrupt:
        return _err("Installation interrupted by user")
    except (prompt.PromptError, InstallError, ValueError, RuntimeError, OSError) as exc:
        return _err(str(exc))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
