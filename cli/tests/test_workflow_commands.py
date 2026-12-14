"""Exercise workflow effects inside a networkless bubblewrap machine."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import golden
from _guard import check_env
from _twin import _INSTALL, _WRAPPED
from twin import CLI, Side, Twin

from othala.context import Options
from othala.machine.hardware import Hardware, grub_dropin
from othala.paths import Paths
from othala.ui.caps import Caps
from othala.workflow import bootstrap

_BWRAP = shutil.which("bwrap")
_COMMIT = "d" * 40


@unittest.skipUnless(_BWRAP, "needs bubblewrap for a private /etc and no network")
class Workflow(Twin):
    def setUp(self):
        super().setUp()
        assert _BWRAP
        for side in self.sides:
            sandbox = side.base
            etc = sandbox / "etc"
            etc.mkdir()
            (etc / "os-release").write_text(f"ID={self.os_id}\n")
            (etc / "shells").write_text("/bin/sh\n/usr/bin/zsh\n/bin/zsh\n")
            cpu = sandbox / "cpuinfo"
            cpu.write_text("processor: 0\n")
            pci = sandbox / "pci"
            pci.mkdir()
            check_env([*side.launcher, "bootstrap"], side.env)
            side.launcher = [
                _BWRAP, "--die-with-parent", "--unshare-net", "--unshare-pid",
                "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
                "--bind", str(sandbox), str(sandbox), "--bind", str(etc), "/etc",
                "--ro-bind", str(cpu), "/proc/cpuinfo",
                "--ro-bind", str(pci), "/sys/bus/pci/devices",
                *side.launcher,
            ]  # fmt: skip
            for name in _WRAPPED:
                body = _INSTALL if name == "install" else f'exec /usr/bin/{name} "$@"\n'
                side.stubs.replace(name, body)
            side.stubs.replace(
                "getent",
                """shell=$(cat "$S/shell")
printf 'tester:x:%s:1000::%s:%s\\n' "$2" "$HOME" "$shell"
""",
            )
            side.stubs.replace("chsh", 'printf "%s\\n" "$2" > "$S/shell"\n')
            (side.stubs.state / "shell").write_text("/bin/sh\n")

    def test_bootstrap_base_and_helper(self):
        for side in self.sides:
            first = side.run("bootstrap", "--only", "base", "-n", "-y")
            real = side.run("bootstrap", "--only", "base", "-y")
            again = side.run("bootstrap", "--only", "base", "-y")
            for result in (first, real, again):
                self.assertEqual(result.code, 0, result.err)
            self.assertIn(
                "plan: install 2 packages with pacman: base-devel git", first.err
            )
            self.assertEqual(sorted(side.stubs.installed()), ["base-devel", "git"])
            self.assertEqual(len(side.journal_ids()), 1)
            result = side.run("bootstrap", "--only", "helper")
            self.assertEqual(result.code, 0, result.err)
            self.assertIn("paru is already installed", result.err)
            progress = json.loads((side.state / "bootstrap.json").read_text())
            self.assertEqual(progress["done"], ["base", "helper"])
        self.assertEqual(self.python.calls(), self.recorded.calls())
        self.assertEqual(self.python.journals(), self.recorded.journals())

    def test_setup_modules_repeated(self):
        for side in self.sides:
            module = side.repo / "modules/tools/editor"
            (module / "home").mkdir(parents=True)
            (module / "module.json").write_text(
                '{"label":"Editor","description":"d","install":[{"kind":"pkg","arch":["vim"]}]}'
            )
            (module / "home/.editor").write_text("fixture\n")
            args = ("setup", "--only", "modules", "--modules", "editor", "-y")
            self.assertEqual(side.run(*args, "-n").code, 0)
            self.assertFalse((side.config / "local.toml").exists())
            result = side.run(*args)
            self.assertEqual(result.code, 0, result.err)
            self.assertTrue((side.home / ".editor").is_symlink())
            repeat = side.run(*args)
            self.assertEqual(repeat.code, 0, repeat.err)
            self.assertIn("the modules stay as they are", repeat.err)
        self.assertCountEqual(self.python.journals(), self.recorded.journals())

    def test_setup_defaults_repeated_and_restored(self):
        for side in self.sides:
            old = "[Default Applications]\nimage/png=old.desktop;\ntext/plain=mine.desktop;\n"
            mime = side.write(".config/mimeapps.list", old)
            result = side.run("setup", "--only", "defaults")
            self.assertEqual(result.code, 0, result.err)
            self.assertIn("image/png=org.kde.gwenview.desktop;", mime.read_text())
            self.assertIn("video/mp4=org.kde.haruna.desktop;", mime.read_text())
            self.assertIn("text/plain=mine.desktop;", mime.read_text())
            journals = set(side.journal_ids())
            repeat = side.run("setup", "--only", "defaults")
            self.assertEqual(repeat.code, 0, repeat.err)
            self.assertEqual(set(side.journal_ids()), journals)
            (latest,) = journals
            result = side.run("txn", "rollback", latest, "-y")
            self.assertEqual(result.code, 0, result.err)
            self.assertEqual(mime.read_text(), old)
        self.assertEqual(self.python.journals(), self.recorded.journals())

    @unittest.skipUnless(
        Path("/usr/bin/zsh").is_file() or Path("/bin/zsh").is_file(),
        "needs zsh present",
    )
    def test_login_shell_rolls_back(self):
        for side in self.sides:
            result = side.run("setup", "--only", "login-shell")
            self.assertEqual(result.code, 0, result.err)
            self.assertIn("log out and back in for it to take effect", result.err)
            repeat = side.run("setup", "--only", "login-shell")
            self.assertEqual(repeat.code, 0, repeat.err)
            self.assertIn("the login shell is already", repeat.err)
            self.assertEqual(len(side.journal_ids()), 1)
        self.assertEqual(self.python.calls(), self.recorded.calls())
        self.assertEqual(self.python.journals(), self.recorded.journals())
        self.rollback()
        for side in self.sides:
            self.assertEqual((side.stubs.state / "shell").read_text(), "/bin/sh\n")

    def rollback(self):
        for side in self.sides:
            result = side.run("txn", "rollback", side.journal_ids()[0], "-y")
            self.assertEqual(result.code, 0, result.err)

    def test_checkout_clone_is_repeatable_and_not_removed_by_rollback(self):
        for side in self.sides:
            self._clone_fixture(side)
            result = side.run("setup", "--only", "checkout", "-n")
            self.assertEqual(result.code, 0, result.err)
            self.assertIn("plan: clone", result.err)
            self.assertFalse(side.repo.exists())
            result = side.run("setup", "--only", "checkout")
            self.assertEqual(result.code, 0, result.err)
            self.assertTrue((side.repo / ".git/HEAD").exists())
            again = side.run("setup", "--only", "checkout")
            self.assertEqual(again.code, 0, again.err)
            self.assertEqual(len(side.journal_ids()), 1)
        self.rollback()
        for side in self.sides:
            self.assertTrue((side.repo / ".git/HEAD").exists())
        self.assertEqual(
            self.python.journals()[0]["entries"][0][0],
            {
                "op": "clone",
                "checkout": "config",
                "url": "https://fixture.test/monorepo",
            },
        )

    def _clone_fixture(self, side: Side) -> None:
        side.repo = side.data / "checkout"
        side.env["OTHALA_ROOT"] = str(side.repo)
        side.env["OTHALA_REPO"] = "https://fixture.test/monorepo"
        del side.env["OTHALA_ROOT"]
        launcher = side.base / "launcher"
        shutil.copytree(
            CLI / "othala",
            launcher / "othala",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        side.env["PYTHONPATH"] = str(launcher)
        side.in_process = False
        side.stubs.replace(
            "git",
            f"""shift 2
if [ "$1" = clone ]; then
    shift; while [ "$#" -gt 2 ]; do shift; done
    mkdir -p "$2/.git" "$2/cli/othala" "$2/config" "$2/agents"
    printf '%s\\n' '{_COMMIT}' > "$2/.git/HEAD"
    touch "$2/cli/othala/__main__.py"
    printf 'cli = ">=0.1.0"\\nschema = 10\\n' > "$2/config/othala.toml"
    exit 0
fi
shift 2; case "$1" in rev-parse) printf '%s\\n' '{_COMMIT}';; esac
""",
        )

    def test_update_upgrades_packages_and_updates_recipes(self):
        for side in self.sides:
            sets = side.repo / "modules/system/hardware/hardware.json"
            sets.parent.mkdir(parents=True)
            sets.write_text('{"cpu":{},"gpu":{}}\n')
            dropin = side.base / "etc/default/grub.hardware"
            dropin.parent.mkdir()
            dropin.write_text(grub_dropin(Hardware()))
            module = side.repo / "modules/tools/editor"
            module.mkdir(parents=True)
            (module / "module.json").write_text(
                json.dumps(
                    {
                        "label": "Editor",
                        "description": "d",
                        "install": [
                            {"kind": "npm", "packages": ["fixture-node"]},
                            {
                                "kind": "git",
                                "url": "https://fixture.test/recipe.git",
                                "dest": "~/.clone",
                            },
                        ],
                    }
                )
            )
            side.write(".local/lib/node_modules/fixture-node/package.json", "{}")
            side.write(".clone/.git/url", "https://fixture.test/recipe.git\n")
            side.stubs.replace("npm", "exit 0\n")
            preview = side.run("update", "-n", "-y")
            self.assertFalse(side.journal_ids(), preview.err)
            self.assertIn(
                "plan: update with npm in ~/.local: fixture-node", preview.err
            )
            for _ in range(2):
                result = side.run("update", "-y")
                self.assertIn("[10/10] doctor", result.err)
                self.assertIn("the Plasma module is disabled", result.err)
            relevant = [j for j in side.journals() if j["scope"] in {"pkg", "recipe"}]
            self.assertCountEqual(
                [[e[0]["op"] for e in j["entries"]] for j in relevant],
                [["system_upgrade"], ["npm_update", "pull_in"]] * 2,
            )

        def check(side: Side | golden.Replay) -> list[str]:
            return [
                call
                for call in side.calls()
                if " -Syu " in call
                or " upgrade " in call
                or "npm update" in call
                or " pull --ff-only " in call
            ]

        self.assertEqual(check(self.python), check(self.recorded))


class BootstrapHelperTests(unittest.TestCase):
    def test_helper_builds_paru_with_rmdeps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = Paths.from_env({"HOME": tmp, "OTHALA_ROOT": f"{tmp}/repo"})
            recorded: list[list[dict[str, object]]] = []

            def fake_txn_run(
                _paths: Paths,
                _scope: str,
                _command: str,
                ops: list[dict[str, object]],
                **_kwargs: object,
            ) -> None:
                recorded.append(ops)

            options = Options(
                dry_run=True,
                yes=True,
                no_input=True,
                caps=Caps(False, False),
                log=lambda *_a, **_kw: None,
            )
            with (
                mock.patch.object(bootstrap.recipe, "_helper", return_value=None),
                mock.patch.object(bootstrap._proc, "which", return_value=None),
                mock.patch.object(bootstrap.txn, "run", side_effect=fake_txn_run),
            ):
                bootstrap._helper(paths, "bootstrap", options)

        self.assertEqual(len(recorded), 1)
        makepkg_op = recorded[0][1]
        self.assertEqual(
            makepkg_op["argv"],
            {
                "program": "makepkg",
                "args": ["-sri"],
                "cwd": str(Path(paths.cache) / "build/paru"),
            },
        )
