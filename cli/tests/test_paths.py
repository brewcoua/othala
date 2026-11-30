import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1]


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.sandbox / "home"
        self.home.mkdir()
        self.cwd = self.sandbox / "unrelated"
        self.cwd.mkdir()
        self.env = {
            "HOME": str(self.home),
            "XDG_DATA_HOME": str(self.sandbox / "data"),
            "PYTHONPATH": str(CLI),
        }

    def python(self, *args: str) -> str:
        return subprocess.run(
            [sys.executable, "-B", *args],
            cwd=self.cwd,
            env=self.env,
            capture_output=True,
            check=True,
            text=True,
        ).stdout.strip()

    def paths(self) -> list[str | None]:
        return json.loads(
            self.python(
                "-c",
                "import json; from othala.paths import Paths; p = Paths.from_env(); "
                "print(json.dumps([p.root, p.agents, p.managed_checkout]))",
            )
        )

    def copy_cli(self, cli: Path):
        shutil.copytree(
            CLI / "othala", cli / "othala", ignore=shutil.ignore_patterns("__pycache__")
        )
        self.env["PYTHONPATH"] = str(cli)

    def stage_checkout(self, *, git: bool = True) -> tuple[Path, Path]:
        data = self.sandbox / "data/othala"
        checkout = data / "checkout"
        config = checkout / "config"
        config.mkdir(parents=True)
        (config / "othala.toml").touch()
        (checkout / "agents").mkdir()
        self.copy_cli(checkout / "cli")
        if git:
            subprocess.run(
                ["git", "init", "--quiet", "--template=", str(checkout)],
                env={
                    "HOME": str(self.home),
                    "PATH": os.defpath,
                    "GIT_CONFIG_NOSYSTEM": "1",
                },
                check=True,
            )
        return data, checkout

    def test_editable_cli_root_comes_from_the_imported_source(self):
        data, _ = self.stage_checkout()
        # A customized legacy install does not override the clone being run.
        (data / "config").mkdir()
        (data / "config/othala.toml").write_text("custom")
        self.env["PYTHONPATH"] = str(CLI)
        self.assertEqual(
            self.python("-m", "othala", "root"), str(CLI.parent / "config")
        )
        self.assertEqual(
            self.paths(), [str(CLI.parent / "config"), str(CLI.parent / "agents"), None]
        )

    def test_explicit_root_wins_and_preserves_relative_path_spelling(self):
        _, checkout = self.stage_checkout()
        (self.cwd / "other/deep").mkdir(parents=True)
        (self.cwd / "jump").symlink_to("other/deep")
        for root, absolute in [
            ("jump/../config", str(self.cwd / "jump/../config")),
            (str(checkout / "config"), str(checkout / "config")),
        ]:
            with self.subTest(root=root):
                self.env["OTHALA_ROOT"] = root
                self.assertEqual(
                    self.paths(),
                    [absolute, str(self.home / ".local/share/othala/agents"), None],
                )
        self.env["OTHALA_ROOT"] = ""
        self.assertEqual(self.paths()[2], str(checkout))

    def test_managed_checkout_is_found_from_inside_and_outside_it(self):
        _, checkout = self.stage_checkout()
        expected = [str(checkout / "config"), str(checkout / "agents"), str(checkout)]
        self.assertEqual(self.paths(), expected)
        self.copy_cli(self.sandbox / "site-packages")
        self.assertEqual(self.paths(), expected)

    def test_legacy_config_or_agents_blocks_the_staged_checkout(self):
        data, _ = self.stage_checkout()
        config = data / "config"
        agents = self.home / ".local/share/othala/agents"
        for legacy in (config, agents):
            with self.subTest(legacy=legacy):
                legacy.mkdir(parents=True)
                edit = legacy / "my-edit"
                edit.write_text("custom")
                self.assertEqual(self.paths(), [str(config), str(agents), None])
                self.assertEqual(edit.read_text(), "custom")
                edit.unlink()
                legacy.rmdir()
        config.symlink_to("missing-config")
        self.assertEqual(self.paths(), [str(config), str(agents), None])

    def test_managed_payload_aliases_keep_the_spelling_used_by_home_links(self):
        data, checkout = self.stage_checkout()
        config = data / "config"
        config.symlink_to("checkout/config")
        agents = self.home / ".local/share/othala/agents"
        agents.parent.mkdir(parents=True)
        agents.symlink_to(checkout / "agents")
        self.assertEqual(self.paths(), [str(config), str(agents), str(checkout)])

    def test_symlink_into_a_developer_clone_does_not_make_it_managed(self):
        data, checkout = self.stage_checkout()
        developer = self.sandbox / "developer"
        checkout.rename(developer)
        checkout.symlink_to(developer)
        self.assertEqual(
            self.paths(),
            [str(data / "config"), str(self.home / ".local/share/othala/agents"), None],
        )

    def test_non_git_managed_directory_and_missing_adjacent_payload_use_legacy(self):
        data, _ = self.stage_checkout(git=False)
        agents = str(self.home / ".local/share/othala/agents")
        self.assertEqual(self.paths(), [str(data / "config"), agents, None])
        self.copy_cli(self.sandbox / "site-packages")
        self.env["XDG_DATA_HOME"] = "relative"
        self.assertEqual(
            self.paths(), [str(self.home / ".local/share/othala/config"), agents, None]
        )

    def test_checkout_discovery_leaves_xdg_outputs_and_session_intact(self):
        from othala.paths import Paths

        paths = Paths.from_env(
            {
                **self.env,
                "XDG_CONFIG_HOME": str(self.sandbox / "settings"),
                "XDG_STATE_HOME": str(self.sandbox / "state"),
                "XDG_CACHE_HOME": str(self.sandbox / "cache"),
                "XDG_RUNTIME_DIR": str(self.sandbox / "run"),
                "TMUX_TMPDIR": str(self.sandbox / "tmux"),
                "TMPDIR": str(self.sandbox / "tmp"),
                "LOGNAME": "tester",
            }
        )
        self.assertEqual(
            paths.exported(),
            {
                "OTHALA_ROOT": str(CLI.parent / "config"),
                "OTHALA_CONFIG_DIR": str(self.sandbox / "settings/othala"),
                "OTHALA_STATE_DIR": str(self.sandbox / "state/othala"),
                "OTHALA_DATA_DIR": str(self.sandbox / "data/othala"),
                "OTHALA_CACHE_DIR": str(self.sandbox / "cache/othala"),
                "OTHALA_GENERATED_DIR": str(self.sandbox / "state/othala/generated"),
                "OTHALA_BACKUP_DIR": str(self.sandbox / "state/othala/backup"),
            },
        )
        self.assertEqual(
            paths.local_toml, str(self.sandbox / "settings/othala/local.toml")
        )
        self.assertEqual(paths.bin_dir, str(self.home / ".local/bin"))
        self.assertEqual(paths.session.runtime_dir, str(self.sandbox / "run"))
        self.assertEqual(paths.session.tmux_tmpdir, str(self.sandbox / "tmux"))
        self.assertEqual(paths.session.tmpdir, str(self.sandbox / "tmp"))
        self.assertEqual(paths.session.uid, os.getuid())
        self.assertEqual(paths.session.user, "tester")
