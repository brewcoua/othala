import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gitfx

from othala.paths import Paths
from othala.selfupdate.migration import MigrationError, plan_migration

CONFIG_URL = "https://gitlab.com/futharkd/othala/config.git"
AGENTS_URL = "https://github.com/brewcoua/agents.git"


def git_env(root: Path) -> dict[str, str]:
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(root),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_ALLOW_PROTOCOL": "file",
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.test",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.test",
    }


class MigrationTests(unittest.TestCase):
    _template: Path | None = None
    # Another tree to start from, for a test that builds on this one's (test_cutover).
    start_from: Path | None = None
    _import_commit: str = ""

    @classmethod
    def template(cls) -> Path:
        """The seeds and the checkout, built once; each test starts from a copy."""
        if MigrationTests._template is None:
            root = gitfx.template()
            MigrationTests._import_commit = cls.build(root)
            MigrationTests._template = root
        return MigrationTests._template

    @classmethod
    def build(cls, root: Path) -> str:
        """The two seeds and the monorepo checkout under `root`; the commit that imports both."""
        env = git_env(root)
        paths = Paths.from_env(
            {"HOME": str(root / "home"), "XDG_DATA_HOME": str(root / "xdg")}
        )
        checkout = Path(paths.data) / "checkout"
        config_seed = root / "config-seed"
        agents_seed = root / "agents-seed"

        def git(repo, *args):
            return cls.run_git(env, repo, *args)

        def init(repo, object_format):
            repo.mkdir(parents=True)
            git(
                repo,
                "init",
                "-q",
                "--template=",
                "-b",
                "main",
                f"--object-format={object_format}",
            )

        init(config_seed, "sha256")
        init(agents_seed, "sha1")
        init(checkout, "sha1")

        for target in [config_seed, checkout / "config"]:
            target.mkdir(exist_ok=True)
            (target / "othala.toml").write_text("schema = 8\n")
            (target / ".gitignore").write_text("scratch\n")
        for target in [agents_seed, checkout / "agents"]:
            target.mkdir(exist_ok=True)
            (target / "script").write_bytes(b"#!/bin/sh\n")
            (target / "script").chmod(0o755)
            (target / "link").symlink_to("script")
            (target / "plugins").mkdir()
            (target / "plugins/README").write_text("plugins\n")

        entry = checkout / "cli/othala/__main__.py"
        entry.parent.mkdir(parents=True)
        entry.touch()
        for repo in [config_seed, agents_seed, checkout]:
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "fixture")
        # The config seed is SHA-256, like the installed clone; the SHA-1
        # checkout cannot fetch it, so the import records only its tree.
        imported_config = git(checkout, "commit-tree", "HEAD:config", "-m", "config")
        imported_agents = git(checkout, "commit-tree", "HEAD:agents", "-m", "agents")
        import_commit = git(
            checkout,
            "commit-tree",
            "HEAD^{tree}",
            "-p",
            "HEAD",
            "-p",
            imported_config,
            "-p",
            imported_agents,
            "-m",
            "import",
        )
        git(checkout, "update-ref", "HEAD", import_commit)
        return import_commit

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        gitfx.copy(self.start_from or self.template(), root)
        self.root = root
        self.import_commit = MigrationTests._import_commit
        self.git_env = git_env(root)
        self.paths = Paths.from_env(
            {"HOME": str(root / "home"), "XDG_DATA_HOME": str(root / "xdg")}
        )
        self.checkout = Path(self.paths.data) / "checkout"
        self.config = self.checkout.with_name("config")
        self.agents = Path(self.paths.home) / ".local/share/othala/agents"
        self.config_seed = root / "config-seed"
        self.agents_seed = root / "agents-seed"

    @staticmethod
    def run_git(env, repo, *args):
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def git(self, repo, *args):
        return self.run_git(self.git_env, repo, *args)

    def init(self, repo, object_format):
        repo.mkdir(parents=True)
        self.git(
            repo,
            "init",
            "-q",
            "--template=",
            "-b",
            "main",
            f"--object-format={object_format}",
        )

    def commit(self, repo, *args):
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", "fixture", *args)

    def clone(self, seed, url, dest, *options):
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.git(
            seed,
            "-c",
            f"url.{seed}.insteadOf={url}",
            "clone",
            "-q",
            "--no-local",
            *options,
            url,
            str(dest),
        )

    def plan(self):
        return plan_migration(self.paths, import_commit=self.import_commit)

    def test_clean_checkouts_get_same_parent_archives_without_writes(self):
        self.clone(self.config_seed, CONFIG_URL, self.config)
        self.clone(self.agents_seed, AGENTS_URL, self.agents)
        occupied = self.config.with_suffix(".pre-monorepo")
        occupied.symlink_to("missing")
        index = self.config / ".git/index"
        index_before = index.stat().st_mtime_ns

        plan = self.plan()

        self.assertEqual(plan.checkout, self.checkout)
        self.assertEqual(plan.checkout_head, self.import_commit)
        config, agents = plan.steps
        self.assertEqual(config.action, "archive-and-link")
        self.assertEqual(config.path, self.config)
        self.assertEqual(config.target, self.checkout / "config")
        self.assertEqual(config.archive, self.config.with_suffix(".pre-monorepo.1"))
        self.assertEqual(agents.action, "archive-and-link")
        self.assertEqual(agents.path, self.agents)
        self.assertEqual(agents.target, self.checkout / "agents")
        self.assertEqual(agents.archive, self.agents.with_suffix(".pre-monorepo"))
        self.assertEqual(len(agents.legacy_head or ""), 40)
        self.assertTrue(self.config.is_dir())
        self.assertTrue(self.agents.is_dir())
        self.assertTrue(occupied.is_symlink())
        self.assertFalse(agents.archive and agents.archive.exists())
        self.assertEqual(index.stat().st_mtime_ns, index_before)

    def test_absent_and_existing_relative_alias_are_explicit_noops(self):
        self.config.symlink_to("checkout/config")

        config, agents = self.plan().steps

        self.assertEqual(config.action, "keep-alias")
        self.assertEqual(agents.action, "leave-missing")
        self.assertIsNone(config.archive)
        self.assertIsNone(agents.archive)

    def test_existing_archive_does_not_excuse_custom_active_checkout(self):
        self.clone(
            self.config_seed, CONFIG_URL, self.config.with_suffix(".pre-monorepo")
        )
        self.clone(self.config_seed, CONFIG_URL, self.config)
        (self.config / "othala.toml").write_text("custom\n")

        with self.assertRaisesRegex(MigrationError, "tracked content differs"):
            self.plan()
        self.assertEqual((self.config / "othala.toml").read_text(), "custom\n")

    def test_untracked_and_ignored_entries_refuse(self):
        self.clone(self.config_seed, CONFIG_URL, self.config)
        for name in ["scratch", "untracked", "empty"]:
            with self.subTest(name=name):
                extra = self.config / name
                if name == "empty":
                    extra.mkdir()
                else:
                    extra.touch()
                with self.assertRaisesRegex(MigrationError, "untracked or ignored"):
                    self.plan()
                if extra.is_dir():
                    extra.rmdir()
                else:
                    extra.unlink()

    def bridge(self, root, text="bridge\n"):
        path = root / "plugins/paseo-managed-bridge"
        path.mkdir()
        (path / "server.js").write_text(text)
        return path

    def test_paseo_bridge_is_accepted_and_planned_for_carry_over(self):
        self.clone(self.agents_seed, AGENTS_URL, self.agents)
        source = self.bridge(self.agents)

        step = self.plan().steps[1]

        self.assertEqual(step.action, "archive-and-link")
        self.assertEqual(step.carry_over.source, source)
        self.assertEqual(
            step.carry_over.destination,
            self.checkout / "agents/plugins/paseo-managed-bridge",
        )
        self.assertFalse(step.carry_over.destination.exists())

    def test_paseo_bridge_already_carried_over_is_not_replanned(self):
        self.clone(self.agents_seed, AGENTS_URL, self.agents)
        self.bridge(self.agents)
        self.bridge(self.checkout / "agents")

        self.assertIsNone(self.plan().steps[1].carry_over)

    def test_other_untracked_entry_beside_paseo_bridge_refuses(self):
        self.clone(self.agents_seed, AGENTS_URL, self.agents)
        self.bridge(self.agents)
        (self.agents / "plugins/other").touch()

        with self.assertRaisesRegex(MigrationError, "untracked or ignored"):
            self.plan()

    def test_paseo_bridge_destination_conflict_refuses(self):
        self.clone(self.agents_seed, AGENTS_URL, self.agents)
        self.bridge(self.agents)
        self.bridge(self.checkout / "agents", "different\n")

        with self.assertRaisesRegex(MigrationError, "different content"):
            self.plan()

    def test_paseo_bridge_does_not_excuse_a_customization(self):
        self.clone(self.agents_seed, AGENTS_URL, self.agents)
        self.bridge(self.agents)
        (self.agents / "script").write_bytes(b"custom\n")

        with self.assertRaisesRegex(MigrationError, "tracked content differs"):
            self.plan()

    def test_paseo_bridge_symlink_refuses(self):
        self.clone(self.agents_seed, AGENTS_URL, self.agents)
        (self.agents / "plugins/paseo-managed-bridge").symlink_to("elsewhere")

        with self.assertRaisesRegex(MigrationError, "expected a plain directory"):
            self.plan()

    def test_index_changes_refuse_even_if_worktree_matches_head(self):
        self.clone(self.config_seed, CONFIG_URL, self.config)
        path = self.config / "othala.toml"
        original = path.read_bytes()
        path.write_bytes(b"staged change")
        self.git(self.config, "add", "othala.toml")
        path.write_bytes(original)

        with self.assertRaisesRegex(MigrationError, "staged changes"):
            self.plan()

    def test_same_tree_unpublished_agents_head_refuses(self):
        self.clone(self.agents_seed, AGENTS_URL, self.agents)
        self.commit(self.agents, "--allow-empty")

        with self.assertRaisesRegex(MigrationError, "not at the recorded origin"):
            self.plan()

    def test_clones_of_each_object_format_match_by_content(self):
        for fmt in ["sha1", "sha256"]:
            with self.subTest(fmt=fmt):
                seed = self.config_seed.with_name(f"config-{fmt}")
                self.init(seed, fmt)
                (seed / "othala.toml").write_text("schema = 8\n")
                (seed / ".gitignore").write_text("scratch\n")
                self.commit(seed)
                self.clone(seed, CONFIG_URL, self.config)

                self.assertEqual(self.plan().steps[0].action, "archive-and-link")
                self.config.rename(self.config.with_name(f"config-{fmt}-done"))

    def test_published_config_tree_must_match_bytes_and_modes(self):
        for change in [
            lambda p: p.write_bytes(b"custom\n"),
            lambda p: p.chmod(0o755),
        ]:
            with self.subTest(change=change):
                change(self.config_seed / "othala.toml")
                self.commit(self.config_seed)
                self.clone(self.config_seed, CONFIG_URL, self.config)
                with self.assertRaisesRegex(MigrationError, "differs from the import"):
                    self.plan()
                self.config.rename(
                    self.config.with_name(self.git(self.config, "rev-parse", "HEAD"))
                )
                self.git(self.config_seed, "switch", "--quiet", "--detach", "HEAD^")
                self.git(self.config_seed, "branch", "--force", "main", "HEAD")
                self.git(self.config_seed, "switch", "--quiet", "main")

    def test_shallow_agents_clone_is_accepted(self):
        self.clone(self.agents_seed, AGENTS_URL, self.agents, "--depth=1")

        self.assertEqual(self.plan().steps[1].action, "archive-and-link")

    def test_agents_clone_with_noncanonical_origin_refuses(self):
        self.clone(self.agents_seed, "https://example.test/fork.git", self.agents)

        with self.assertRaisesRegex(MigrationError, "origin is not the standalone"):
            self.plan()

    def test_unpublished_other_branch_refuses(self):
        self.commit(self.agents_seed, "--allow-empty")
        custom = self.git(self.agents_seed, "rev-parse", "HEAD")
        self.git(self.agents_seed, "update-ref", "refs/heads/main", "HEAD^")
        self.git(self.agents_seed, "branch", "work", custom)
        self.clone(self.agents_seed, AGENTS_URL, self.agents)
        self.git(self.agents, "branch", "work", "origin/work")
        self.git(self.agents, "update-ref", "-d", "refs/remotes/origin/work")

        with self.assertRaisesRegex(MigrationError, "unpublished local refs"):
            self.plan()

    def test_published_agents_tree_must_match_bytes_modes_and_links(self):
        for file, change in [
            ("script", lambda p: p.write_bytes(b"custom\n")),
            ("script", lambda p: p.chmod(0o644)),
            ("link", lambda p: (p.unlink(), p.symlink_to("elsewhere"))),
        ]:
            with self.subTest(file=file, change=change):
                change(self.agents_seed / file)
                self.commit(self.agents_seed)
                self.clone(self.agents_seed, AGENTS_URL, self.agents)
                with self.assertRaisesRegex(MigrationError, "differs from the import"):
                    self.plan()
                self.agents.rename(
                    self.agents.with_name(self.git(self.agents, "rev-parse", "HEAD"))
                )
                self.git(self.agents_seed, "switch", "--quiet", "--detach", "HEAD^")
                self.git(self.agents_seed, "branch", "--force", "main", "HEAD")
                self.git(self.agents_seed, "switch", "--quiet", "main")

    def test_staged_payload_may_move_past_the_import(self):
        self.clone(self.config_seed, CONFIG_URL, self.config)
        (self.checkout / "config/othala.toml").write_text("schema = 8\n# later\n")
        self.commit(self.checkout)

        plan = self.plan()

        self.assertEqual(plan.steps[0].action, "archive-and-link")
        self.assertNotEqual(plan.checkout_head, self.import_commit)

    def test_clean_agents_clone_still_matches_after_the_payload_moves_on(self):
        self.clone(self.agents_seed, AGENTS_URL, self.agents)
        (self.checkout / "agents/script").write_bytes(b"#!/bin/sh\n# later\n")
        self.commit(self.checkout)

        self.assertEqual(self.plan().steps[1].action, "archive-and-link")

    def test_keep_customized_turns_a_refusal_into_a_kept_path(self):
        self.clone(self.config_seed, CONFIG_URL, self.config)
        (self.config / "othala.toml").write_text("custom\n")

        with self.assertRaisesRegex(MigrationError, "differs from HEAD"):
            self.plan()
        config, agents = plan_migration(
            self.paths, import_commit=self.import_commit, keep_customized=True
        ).steps

        self.assertEqual(config.action, "keep-legacy")
        self.assertIn("differs from HEAD", config.reason or "")
        self.assertEqual(agents.action, "leave-missing")

    def test_staged_payload_on_disk_must_match_commit(self):
        (self.checkout / "agents/script").chmod(0o644)

        with self.assertRaisesRegex(MigrationError, "tracked mode differs"):
            self.plan()

    def test_occupied_path_and_wrong_alias_are_not_candidates(self):
        self.config.mkdir()
        with self.assertRaisesRegex(MigrationError, "not a standalone Git checkout"):
            self.plan()
        self.config.rmdir()
        self.config.write_text("file")
        with self.assertRaisesRegex(MigrationError, "not a checkout directory"):
            self.plan()
        self.config.unlink()
        self.config.symlink_to("missing")
        with self.assertRaisesRegex(MigrationError, "does not point to"):
            self.plan()
        self.config.unlink()
        self.config.symlink_to("missing/../checkout/config")
        with self.assertRaisesRegex(MigrationError, "does not point to"):
            self.plan()

    def test_missing_leaf_with_dangling_parent_refuses(self):
        self.agents.parent.parent.mkdir(parents=True)
        self.agents.parent.symlink_to("missing")

        with self.assertRaisesRegex(MigrationError, "is not a directory"):
            self.plan()

    def test_caller_git_environment_cannot_redirect_inspection(self):
        self.clone(self.config_seed, CONFIG_URL, self.config)
        with patch.dict(os.environ, {"GIT_DIR": str(self.agents_seed / ".git")}):
            self.assertEqual(self.plan().steps[0].action, "archive-and-link")
