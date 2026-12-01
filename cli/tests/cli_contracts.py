"""CLI contracts run as a non-root user, against `python -m othala` in a sandbox.

Every case sets OTHALA_ROOT; root discovery without it is covered by
tests/test_paths.py. Other test modules reuse `CliContracts` as a sandbox with
a `cli()` runner; its own cases run from tests/test_cli_contracts.py.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Sequence
from pathlib import Path
from subprocess import CompletedProcess

import inproc

CLI = Path(__file__).resolve().parents[1]
# Programs a reload hook may reach: stubs earlier on PATH keep the session untouched.
STUBS = (
    "gsettings",
    "makoctl",
    "pkill",
    "bat",
    "tmux",
    "nvim",
    "plasma-apply-colorscheme",
    "plasma-apply-wallpaperimage",
    "qdbus6",
    "kwriteconfig6",
)
FIXTURE = Path(__file__).resolve().parent / "fixtures/config"


def catalogue_fields(contents: bytes) -> dict:
    """The catalogue as the recorded runs wrote it: those had thumbnail and colour fields, this one has none."""
    document = json.loads(contents)
    for wallpaper in document["wallpapers"]:
        for key in ("thumb", "colors", "color_names"):
            wallpaper.pop(key, None)
    for preset in document["presets"]:
        preset["wallpaper"].pop("thumb", None)
    return document


class CliContracts(unittest.TestCase):
    # Stands in for `cli.main` where a test wraps the CLI (a clock that moves on every run).
    main: Callable[[Sequence[str]], int] | None = None

    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(prefix="othala-cli-")
        self.addCleanup(sandbox.cleanup)
        self.sandbox = Path(sandbox.name).resolve()
        self.home = self.sandbox / "home"
        self.checkout = self.sandbox / "repo"
        shutil.copytree(FIXTURE, self.checkout)

        local = self.home / ".config/othala/local.toml"
        local.parent.mkdir(parents=True)
        local.write_text(
            '[modules]\nenabled = ["starship", "foot"]\n', encoding="utf-8"
        )
        runtime = self.sandbox / "run"
        runtime.mkdir()
        commands = self.sandbox / "bin"
        commands.mkdir()
        # A broken snapshot dry run must never reach the machine's sudo or snapper.
        for name in ("sudo", "snapper"):
            stub = commands / name
            stub.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$0" >> unexpected-command\nexit 99\n',
                encoding="utf-8",
            )
            stub.chmod(0o755)

        self.env = {
            "HOME": str(self.home),
            "OTHALA_ROOT": str(self.checkout),
            "PATH": os.pathsep.join((str(commands), os.defpath)),
            "LC_ALL": "C",
            "NO_COLOR": "1",
            # The host's /etc/os-release must not decide which modules run here.
            "OTHALA_OS_ID": "arch",
            "TMPDIR": str(runtime),
            "TMUX_TMPDIR": str(runtime),
            "XDG_RUNTIME_DIR": str(runtime),
        }
        # The tests run from the sandbox, so the package is found by absolute path.
        self.env["PYTHONPATH"] = str(CLI)

    def cli(self, *args: str, code: int = 0) -> CompletedProcess[str]:
        result = inproc.run(args, env=self.env, cwd=self.sandbox, main=self.main)
        self.assertEqual(
            result.returncode,
            code,
            f"{result.args!r}\nstdout: {result.stdout!r}\nstderr: {result.stderr!r}",
        )
        return result

    def json_list(self, *args: str) -> list:
        result = self.cli(*args, "--json")
        self.assertEqual(result.stderr, "")
        rows = json.loads(result.stdout)
        self.assertIsInstance(rows, list)
        return rows

    def sandbox_contents(self) -> dict[Path, bytes | str | None]:
        # Include hidden files, directories, and symlinks without following links.
        contents = {}
        for path in self.sandbox.rglob("*"):
            relative = path.relative_to(self.sandbox)
            if path.is_symlink():
                contents[relative] = os.readlink(path)
            elif path.is_dir():
                contents[relative] = None
            else:
                contents[relative] = path.read_bytes()
        return contents

    def test_root_honors_override_and_joins_a_relative_one_to_cwd(self):
        override = self.cli("root")
        self.assertEqual(override.stdout, f"{self.checkout}\n")
        self.assertEqual(override.stderr, "")
        self.env["OTHALA_ROOT"] = "repo"
        relative = self.cli("root")
        self.assertEqual(relative.stdout, f"{self.checkout}\n")
        self.assertEqual(relative.stderr, "")

    def test_the_module_entry_point_runs_as_a_process(self):
        # Every other case calls the CLI in this process; this is the one that starts it.
        result = subprocess.run(
            [sys.executable, "-m", "othala", "--version"],
            cwd=self.sandbox,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"^othala \d+\.\d+\.\d+\S*\n\Z")
        self.assertEqual(result.stderr, "")
        usage = subprocess.run(
            [sys.executable, "-m", "othala", "no-such-command"],
            cwd=self.sandbox,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(usage.returncode, 2)

    def test_version_help_and_zsh_completion(self):
        version = self.cli("--version")
        self.assertRegex(version.stdout, r"^othala \d+\.\d+\.\d+\S*\n\Z")
        self.assertEqual(version.stderr, "")
        self.assertEqual(self.cli("self", "version").stdout, version.stdout)
        help_result = self.cli("--help")
        self.assertIn("Usage: othala", help_result.stdout)
        self.assertIn("--dry-run", help_result.stdout)
        self.assertEqual(help_result.stderr, "")
        self.assertIn("#compdef othala", self.cli("completions", "zsh").stdout)

    def test_completions_render_for_each_supported_shell(self):
        registrations = {
            "bash": "complete ",
            "elvish": "edit:completion:arg-completer[othala]",
            "fish": "complete -c othala",
            "powershell": "Register-ArgumentCompleter",
            "zsh": "#compdef othala",
        }
        for shell, registration in registrations.items():
            with self.subTest(shell=shell):
                result = self.cli("completions", shell)
                self.assertEqual(result.stderr, "")
                for text in (registration, "snapshot", "version", "color"):
                    self.assertIn(text, result.stdout)
        self.cli("completions", "unsupported", code=2)

    def test_usage_and_runtime_errors_use_distinct_exit_codes(self):
        usage = self.cli("no-such-command", code=2)
        self.assertEqual(usage.stdout, "")
        self.assertTrue(usage.stderr.startswith("error: "), usage.stderr)
        self.assertIn("no-such-command", usage.stderr)
        error = self.cli("cd", code=1)
        self.assertEqual(error.stdout, "")
        self.assertEqual(
            error.stderr,
            "error: othala cd changes directory through a zsh function this shell does not have\n"
            'hint: use cd "$(othala root)"\n',
        )

    def test_empty_transaction_history_and_alias(self):
        self.assertEqual(self.json_list("history"), [])
        self.assertEqual(self.json_list("txn", "list"), [])

    def test_module_list_json_and_alias(self):
        rows = self.json_list("module", "list")
        self.assertEqual(rows, self.json_list("mod", "list"))
        modules = {row["name"]: row for row in rows}
        self.assertEqual(
            modules["starship"],
            {
                "name": "starship",
                "layer": "tools",
                "label": "starship",
                "description": "fixture",
                "requires": [],
                "enabled": True,
                "runs_here": True,
            },
        )
        self.assertIs(modules["starship"]["enabled"], True)
        self.assertIs(modules["starship"]["runs_here"], True)
        self.assertIs(modules["bat"]["enabled"], False)

    def test_preset_and_scheme_catalogs_without_an_active_theme(self):
        presets = {row["preset"]: row for row in self.json_list("preset", "list")}
        schemes = {row["scheme"]: row for row in self.json_list("scheme", "list")}
        self.assertEqual(presets["ember"]["scheme"], "ember-dark")
        self.assertEqual(presets["ember"]["wallpaper"], "wallhaven-ml96zk")
        self.assertIs(presets["ember"]["shipped"], True)
        self.assertIs(presets["ember"]["active"], False)
        self.assertEqual(schemes["ember-dark"]["variant"], "dark")
        self.assertEqual(schemes["daybreak-light"]["variant"], "light")
        self.assertIs(schemes["ember-dark"]["user"], False)
        self.assertIs(schemes["ember-dark"]["active"], False)
        show = self.cli("theme", "show", "--json", code=1)
        self.assertEqual(show.stdout, "")
        self.assertEqual(
            show.stderr, "error: no preset is active; run othala preset use <name>\n"
        )

    def test_diff_reports_missing_link_and_conflict_without_writing(self):
        path = self.home / ".config/starship.toml"
        row = {
            "area": "link",
            "change": "create",
            "path": str(path),
            "target": "../../repo/modules/tools/starship/home/.config/starship.toml",
        }
        before = self.sandbox_contents()
        self.assertEqual(self.json_list("diff"), [row])
        self.assertEqual(self.sandbox_contents(), before)
        path.write_text("my starship config\n", encoding="utf-8")
        before = self.sandbox_contents()
        (conflict,) = self.json_list("diff")
        backup = Path(conflict.pop("backup")).relative_to(
            self.home / ".local/state/othala/backup"
        )
        self.assertRegex(backup.as_posix(), r"^\d{8}-\d{6}/\.config/starship\.toml\Z")
        self.assertEqual(conflict, {**row, "change": "conflict"})
        self.assertEqual(self.sandbox_contents(), before)

    def test_link_dry_run_keeps_conflicting_file_and_creates_no_backup(self):
        path = self.home / ".config/starship.toml"
        path.write_text("my starship config\n", encoding="utf-8")
        before = self.sandbox_contents()
        plan = self.cli("link", "--dry-run")
        self.assertEqual(plan.stdout, "")
        self.assertIn("plan: link ~/.config/starship.toml", plan.stderr)
        self.assertEqual(self.sandbox_contents(), before)

    def test_preset_dry_run_plans_emitter_output_without_writing(self):
        before = self.sandbox_contents()
        plan = self.cli("preset", "use", "ember", "--dry-run")
        self.assertEqual(plan.stdout, "")
        self.assertIn(
            "plan: write ~/.local/state/othala/generated/foot.ini", plan.stderr
        )
        self.assertIn("info: would apply preset ember", plan.stderr)
        self.assertEqual(self.sandbox_contents(), before)

    def test_snapshot_dry_run_prints_plan_without_running_commands(self):
        before = self.sandbox_contents()
        plan = self.cli("--dry-run", "snapshot", "/bin/sh", "-c", ": > child-ran")
        self.assertEqual(plan.stdout, "")
        self.assertIn(
            "would run: sudo snapper --config root create --type pre", plan.stderr
        )
        self.assertIn("would run: /bin/sh -c ': > child-ran'", plan.stderr)
        self.assertIn(
            "would run: sudo snapper --config root create --type post", plan.stderr
        )
        self.assertEqual(self.sandbox_contents(), before)

    def snapshot_stubs(self):
        bin_dir = self.sandbox / "bin"
        stub = f"""#!{sys.executable}
import json
import os
import sys

name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
with open("snapshot-processes", "a") as log:
    print(json.dumps([name, args, os.environ.get("PRIVATE_VALUE")]), file=log)
if name == "sudo":
    os.execv(args[1], args[1:])
if name == "snapper":
    kind = args[4]
    if kind == "pre":
        print(os.environ.get("OTHALA_TEST_PRE", " 41 "))
    else:
        print("43")
        sys.exit(int(os.environ.get("OTHALA_TEST_POST_STATUS", "0")))
else:
    print("child stdout")
    print("child stderr", file=sys.stderr)
    sys.exit(17)
"""
        for path in (bin_dir / "sudo", bin_dir / "snapper", self.sandbox / "child"):
            path.write_text(stub, encoding="utf-8")
            path.chmod(0o755)
        self.env["PRIVATE_VALUE"] = "keep in user command only"
        self.env["OTHALA_SNAPPER_CONFIG"] = "home"
        return bin_dir

    def snapshot_processes(self):
        return [
            json.loads(line)
            for line in (self.sandbox / "snapshot-processes").read_text().splitlines()
        ]

    def test_snapshot_passes_argv_environment_and_status_through(self):
        bin_dir = self.snapshot_stubs()
        result = self.cli("snapshot", "./child", "--", "-n", "", "two words", code=17)
        desc = "./child -- -n  two words"
        pre = [
            "--config",
            "home",
            "create",
            "--type",
            "pre",
            "--cleanup-algorithm",
            "number",
            "--print-number",
            "--description",
            desc,
        ]
        post = [
            *pre[:4],
            "post",
            *pre[5:7],
            "--pre-number",
            "41",
            *pre[7:],
        ]
        self.assertEqual(
            self.snapshot_processes(),
            [
                ["sudo", ["--", str(bin_dir / "snapper"), *pre], None],
                ["snapper", pre, None],
                ["child", ["--", "-n", "", "two words"], self.env["PRIVATE_VALUE"]],
                ["sudo", ["--", str(bin_dir / "snapper"), *post], None],
                ["snapper", post, None],
            ],
        )
        self.assertEqual(result.stdout, "child stdout\n")
        self.assertIn("child stderr\n", result.stderr)
        self.assertIn("snapper -c home status 41..43", result.stderr)

    def test_snapshot_empty_pre_number_stops_before_the_child(self):
        self.snapshot_stubs()
        self.env["OTHALA_TEST_PRE"] = ""
        result = self.cli("snapshot", "./child", code=1)
        self.assertIn(
            "snapper created the pre snapshot but printed no number", result.stderr
        )
        self.assertEqual(
            [row[0] for row in self.snapshot_processes()], ["sudo", "snapper"]
        )

    def test_snapshot_still_takes_post_after_a_spawn_error(self):
        self.snapshot_stubs()
        self.env["OTHALA_TEST_POST_STATUS"] = "1"
        result = self.cli("snapshot", "--", "./missing", code=127)
        self.assertIn("starting ./missing", result.stderr)
        self.assertIn("the post snapshot failed", result.stderr)
        self.assertEqual(
            [row[1][4] for row in self.snapshot_processes() if row[0] == "snapper"],
            ["pre", "post"],
        )

    def test_snapshot_preserves_a_signaled_child_status(self):
        self.snapshot_stubs()
        self.cli("snapshot", "/bin/sh", "-c", "kill -TERM $$", code=143)
        self.assertEqual(
            [row[1][4] for row in self.snapshot_processes() if row[0] == "snapper"],
            ["pre", "post"],
        )

    def test_snapshot_accepts_options_before_the_wrapped_argv(self):
        before = self.sandbox_contents()
        result = self.cli(
            "snapshot", "--dry-run", "--color=never", "--", "-n", "--help"
        )
        self.assertIn("info: would run: -n --help\n", result.stderr)
        self.assertEqual(self.sandbox_contents(), before)
