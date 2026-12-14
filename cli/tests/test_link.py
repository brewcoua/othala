import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from othala.link import plan as link
from othala.link.plan import LinkError, StowDir
from othala.modules import catalog as modules
from othala.paths import Paths
from othala.sysio import fsread as _fsread
from othala.txn import engine as txn

BESIDE = "repo"
INSIDE = "home/.local/share/othala/repo"


def put(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def manifest(label: str) -> str:
    return f'{{"label":"{label}","description":"d"}}'


class Fixture(unittest.TestCase):
    """A fixture HOME and checkout, and the helpers that plan and apply against them."""

    def fixture(self, checkout: str = BESIDE) -> None:
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.sandbox = sandbox
        self.root = sandbox / checkout
        self.home = sandbox / "home"
        self.stow = self.root / "modules/tools"
        for name in ("zsh", "bin"):
            put(self.stow / name / "module.json", manifest(name))
        put(self.stow / "zsh/home/.zshenv", "env\n")
        put(self.stow / "zsh/home/.config/zsh/.zshrc", "rc\n")
        put(self.stow / "zsh/home/.config/zsh/conf.d/10-a.zsh", "a\n")
        put(self.stow / "zsh/home/README.md", "ignored: top-level README\n")
        put(
            self.stow / "zsh/home/.config/zsh/README.md",
            "linked: README below the top\n",
        )
        put(self.stow / "zsh/home/.config/zsh/old.zsh~", "ignored: backup\n")
        put(self.stow / "zsh/home/.git/HEAD", "ignored: .git\n")
        put(self.stow / "zsh/home/.gitignore", "ignored\n")
        put(self.stow / "bin/home/.local/bin/tool", "#!/bin/sh\n")
        os.symlink("tool", self.stow / "bin/home/.local/bin/t")
        (self.home / ".local/state").mkdir(parents=True)
        self.paths = Paths.from_env(
            {"HOME": str(self.home), "OTHALA_ROOT": str(self.root)}
        )

    def dir(self, *names: str) -> StowDir:
        return StowDir.modules(
            self.paths, modules.load_all(self.paths), names or ("bin", "zsh"), None
        )

    def plan(
        self, *pkgs: str, stamp: str = "s", names: tuple[str, ...] = ()
    ) -> link.Plan:
        stow = self.dir(*names)
        return link.link(self.paths, stow, pkgs or stow.packages(), stamp)

    def run_plan(self, plan: link.Plan) -> txn.Summary:
        return txn.run(self.paths, "link", "test", plan.ops())

    def run_link(self) -> txn.Summary:
        return self.run_plan(self.plan(stamp="stamp"))

    def run_unlink(self, *names: str) -> txn.Summary:
        return txn.run(
            self.paths,
            "unlink",
            "test",
            link.unlink(self.paths, self.dir(), names).ops(),
        )

    def kinds(self, plan: link.Plan) -> list[tuple[str, str]]:
        return [(c.kind, c.link) for c in plan.pending()]

    def tree(self) -> dict[str, str]:
        """HOME without othala's state: kind and link contents."""
        out = {}
        for rel, kind in _fsread.walk(str(self.home)):
            if rel == ".local" or rel.startswith((".local/state", ".local/share")):
                continue
            path = self.home / rel
            match kind:
                case "symlink":
                    out[rel] = f"-> {os.readlink(path)}"
                case "dir":
                    out[rel] = "dir"
                case "file":
                    out[rel] = f"file {path.read_text()!r}"
                case _:
                    out[rel] = "other"
        return out

    def agents(self) -> Path:
        """A module with no `home/` whose `git` recipe links two files of its clone."""
        put(
            self.stow / "agents/module.json",
            '{"label":"a","description":"d","install":[{"kind":"git","url":"https://h/agents.git",'
            '"dest":"~/.local/share/agents","links":{"~/.pi/AGENTS.md":"AGENTS.md",'
            '"~/.claude/CLAUDE.md":"AGENTS.md"}}]}',
        )
        return self.home / ".local/share/agents"

    def skills(self) -> Path:
        """A module whose `git` recipe links each skill directory of its clone; returns the clone's `skills/`."""
        put(
            self.stow / "skills/module.json",
            '{"label":"s","description":"d","install":[{"kind":"git","url":"https://h/agents.git",'
            '"dest":"~/.local/share/agents","links":{"~/.claude/skills/*":"skills/*"}}]}',
        )
        return self.home / ".local/share/agents/skills"


class LinkTests(Fixture):
    """The linker with the checkout beside HOME."""

    def setUp(self):
        self.fixture()

    def test_stow_ignore_list(self):
        for yes in [
            ".git",
            ".git/HEAD",
            "a/.git/x",
            "README.md",
            "LICENSE",
            "COPYING",
            "a/b~",
            "x,v",
            ".#lock",
            "#x#",
            "CVS",
        ]:
            self.assertTrue(link.ignored(yes), yes)
        for no in [
            ".config/README.md",
            "a/LICENSE",
            ".gitconfig",
            "~",
            ".zshrc",
            ".config/git/ignore",
        ]:
            self.assertFalse(link.ignored(no), no)

    def test_relative_targets_are_stows(self):
        to = "/h/.local/share/othala/repo/stow/othala/.local/bin/othala"
        # What stow wrote on the machine this was ported on.
        self.assertEqual(
            link.stow_target("/h", ".local/bin/othala", to),
            "../../.local/share/othala/repo/stow/othala/.local/bin/othala",
        )
        self.assertEqual(link.stow_target("/h", ".zshenv", "/h/r/.zshenv"), "r/.zshenv")
        self.assertEqual(link.stow_target("/h", ".a/b", "/r/s/.a/b"), "../../r/s/.a/b")
        self.assertEqual(
            link.relative("/h/.local/bin", to),
            "../share/othala/repo/stow/othala/.local/bin/othala",
        )
        self.assertEqual(link.normalize("/a/./b/../c"), "/a/c")

    def test_links_everything_then_nothing_to_do(self):
        summary = self.run_link()
        self.assertEqual(summary.ok, 6)
        self.assertEqual(
            self.tree(),
            {
                ".config": "dir",
                ".config/zsh": "dir",
                ".config/zsh/.zshrc": "-> ../../../repo/modules/tools/zsh/home/.config/zsh/.zshrc",
                ".config/zsh/README.md": "-> ../../../repo/modules/tools/zsh/home/.config/zsh/README.md",
                ".config/zsh/conf.d": "dir",
                ".config/zsh/conf.d/10-a.zsh": "-> ../../../../repo/modules/tools/zsh/home/.config/zsh/conf.d/10-a.zsh",
                ".local/bin": "dir",
                ".local/bin/t": "-> ../../../repo/modules/tools/bin/home/.local/bin/t",
                ".local/bin/tool": "-> ../../../repo/modules/tools/bin/home/.local/bin/tool",
                ".zshenv": "-> ../repo/modules/tools/zsh/home/.zshenv",
            },
        )
        again = self.run_link()
        self.assertEqual((again.ok, again.skipped, again.id), (0, 6, None))

    def test_a_link_spelled_differently_is_in_place(self):
        # Absolute, as another tool might have written it.
        os.symlink(self.stow / "zsh/home/.zshenv", self.home / ".zshenv")
        change = next(c for c in self.plan("zsh").changes if c.link == ".zshenv")
        self.assertEqual(change.kind, "in-place")

    def test_conflicts_are_backed_up_and_rolled_back(self):
        put(self.home / ".zshenv", "mine\n")
        (self.home / ".local/bin").mkdir(parents=True)
        os.symlink("/elsewhere", self.home / ".local/bin/tool")
        before = self.tree()
        summary = self.run_link()
        self.assertEqual(summary.ok, 6)
        backup = self.home / ".local/state/othala/backup/stamp"
        self.assertEqual((backup / ".zshenv").read_text(), "mine\n")
        self.assertEqual(os.readlink(backup / ".local/bin/tool"), "/elsewhere")

        assert summary.id is not None
        txn.rollback(self.paths, summary.id)
        self.assertEqual(self.tree(), before)

    def test_stale_links_of_ours_are_relinked_and_dangling_ones_removed(self):
        self.run_link()
        # Ours, pointing at the wrong file of the checkout.
        (self.home / ".zshenv").unlink()
        os.symlink(
            "../repo/modules/tools/zsh/home/.config/zsh/.zshrc", self.home / ".zshenv"
        )
        # The file behind a link left the package.
        (self.stow / "zsh/home/.config/zsh/conf.d/10-a.zsh").unlink()
        self.assertEqual(
            self.kinds(self.plan()),
            [("relink", ".zshenv"), ("stale", ".config/zsh/conf.d/10-a.zsh")],
        )
        self.run_plan(self.plan())
        tree = self.tree()
        self.assertEqual(tree[".zshenv"], "-> ../repo/modules/tools/zsh/home/.zshenv")
        self.assertNotIn(".config/zsh/conf.d/10-a.zsh", tree)

    def test_a_subtree_that_left_its_package_is_swept(self):
        put(self.stow / "zsh/home/.config/zsh/plugins/a/x.zsh", "x\n")
        put(self.stow / "zsh/home/.config/zsh/plugins/b/y.zsh", "y\n")
        self.run_link()
        # Not ours to walk past: a directory holding a file of its own.
        put(self.home / ".config/zsh/cache/f", "f\n")
        (self.home / ".config/zsh/cache/deep").mkdir()
        os.symlink(
            "../../../../../repo/modules/tools/zsh/home/gone",
            self.home / ".config/zsh/cache/deep/l",
        )
        shutil.rmtree(self.stow / "zsh/home/.config/zsh/plugins")
        self.assertEqual(
            self.kinds(self.plan()),
            [
                ("stale", ".config/zsh/plugins/a/x.zsh"),
                ("stale", ".config/zsh/plugins/b/y.zsh"),
            ],
        )
        self.run_plan(self.plan())
        tree = self.tree()
        self.assertFalse([k for k in tree if k.startswith(".config/zsh/plugins")], tree)
        self.assertIn(".config/zsh/cache/deep/l", tree)

    def test_a_directory_of_stale_links_in_the_way_is_replaced(self):
        put(self.stow / "skills/module.json", manifest("s"))
        put(self.stow / "skills/home/.claude/skills/grill/SKILL.md", "old\n")
        put(self.stow / "skills/home/.claude/skills/grill/refs/a.md", "old\n")
        self.run_plan(self.plan("skills", names=("skills",)))
        put(self.home / ".claude/skills/synced/x/SKILL.md", "synced\n")

        # The skill moves to a clone, linked as a directory.
        shutil.rmtree(self.stow / "skills/home")
        put(
            self.stow / "skills/module.json",
            '{"label":"s","description":"d","install":[{"kind":"git","url":"https://h/agents.git",'
            '"dest":"~/.local/share/agents","links":{"~/.claude/skills/grill":"skills/grill"}}]}',
        )
        put(self.home / ".local/share/agents/skills/grill/SKILL.md", "new\n")
        plan = self.plan("skills", names=("skills",))
        self.assertEqual(
            self.kinds(plan),
            [
                ("stale", ".claude/skills/grill/SKILL.md"),
                ("stale", ".claude/skills/grill/refs/a.md"),
                ("replace", ".claude/skills/grill"),
            ],
        )
        self.run_plan(plan)
        self.assertEqual(
            (self.home / ".claude/skills/grill/SKILL.md").read_text(), "new\n"
        )
        self.assertTrue((self.home / ".claude/skills/synced/x/SKILL.md").exists())
        self.assertFalse((self.home / ".local/state/othala/backup").exists())
        self.assertEqual(self.plan("skills", names=("skills",)).pending(), [])

    def test_a_folded_directory_is_refused(self):
        (self.home / ".config").mkdir()
        os.symlink(
            "../../repo/modules/tools/zsh/home/.config/zsh", self.home / ".config/zsh"
        )
        with self.assertRaisesRegex(LinkError, "folded stow directory") as raised:
            self.plan("zsh")
        self.assertIn("rm ~/.config/zsh", raised.exception.hint or "")

    def test_a_link_to_a_foreign_directory_is_refused(self):
        (self.home / ".config").mkdir()
        os.symlink("/elsewhere", self.home / ".config/zsh")
        with self.assertRaisesRegex(
            LinkError, "does not link inside a linked directory"
        ) as raised:
            self.plan("zsh")
        self.assertIn("real directory", raised.exception.hint or "")

    def test_a_path_in_two_packages_is_refused(self):
        put(self.stow / "bin/home/.zshenv", "dup\n")
        with self.assertRaisesRegex(
            LinkError, r"^~/\.zshenv is in two stow packages: bin and zsh$"
        ):
            self.plan()

    def test_unknown_module_names_the_known_ones_and_one_without_home_is_skipped(self):
        with self.assertRaisesRegex(
            modules.ModuleError, "no module named nope"
        ) as raised:
            self.dir("nope")
        self.assertEqual(raised.exception.hint, "modules: bin zsh")
        put(self.stow / "btop/module.json", manifest("b"))
        self.assertEqual(self.dir("btop", "zsh").packages(), ["zsh"])

    def test_a_package_that_is_not_a_file_tree_is_refused(self):
        put(self.stow / "zsh/home/.stow-local-ignore", "x\n")
        with self.assertRaisesRegex(LinkError, r"\.stow-local-ignore is not supported"):
            self.plan("zsh")

    def test_a_special_file_is_refused(self):
        os.mkfifo(self.stow / "zsh/home/pipe")
        with self.assertRaisesRegex(LinkError, "is a special file"):
            self.plan("zsh")

    def test_a_directory_with_a_file_of_its_own_is_a_conflict(self):
        put(self.home / ".config/zsh/.zshrc/mine", "m\n")
        plan = self.plan("zsh")
        change = next(c for c in plan.changes if c.link == ".config/zsh/.zshrc")
        self.assertEqual(
            (change.kind, change.backup), ("conflict", "backup/s/.config/zsh/.zshrc")
        )

    def test_the_ops_are_txn_specs_with_removals_first(self):
        self.run_link()
        (self.stow / "zsh/home/.config/zsh/conf.d/10-a.zsh").unlink()
        (self.home / ".zshenv").unlink()
        put(self.home / ".zshenv", "mine\n")
        ops = self.plan("zsh").ops()
        self.assertEqual(
            ops[0],
            {
                "op": "remove",
                "loc": {"root": "home", "rel": ".config/zsh/conf.d/10-a.zsh"},
                "prune_up_to": {"root": "home", "rel": ".config/zsh/conf.d"},
            },
        )
        conflict = next(
            o for o in ops if o["op"] == "symlink" and o["link"]["rel"] == ".zshenv"
        )
        self.assertEqual(
            conflict,
            {
                "op": "symlink",
                "link": {"root": "home", "rel": ".zshenv"},
                "target": "../repo/modules/tools/zsh/home/.zshenv",
                "backup": {"root": "state", "rel": "backup/s/.zshenv"},
                "replace_link": False,
            },
        )

    def test_unlink_removes_only_its_own_links_and_keeps_directories(self):
        self.run_link()
        (self.home / ".local/bin/tool").unlink()
        put(self.home / ".local/bin/tool", "not a link\n")
        summary = self.run_unlink("bin", "zsh")
        self.assertEqual(summary.ok, 5)
        self.assertEqual(
            self.tree(),
            {
                ".config": "dir",
                ".config/zsh": "dir",
                ".config/zsh/conf.d": "dir",
                ".local/bin": "dir",
                ".local/bin/tool": "file 'not a link\\n'",
            },
        )
        self.assertEqual(len(txn.JournalStore(self.paths.state).all()), 2)

    def test_a_clones_links_are_linked_relinked_and_unlinked_like_home(self):
        clone = self.agents()
        stow = self.dir("agents")
        self.assertEqual(stow.packages(), ["agents"])

        # Not cloned yet: nothing is planned.
        with self.assertLogs("othala.link.plan", "WARNING"):
            self.assertEqual(link.link(self.paths, stow, ["agents"], "s").changes, [])

        put(clone / "AGENTS.md", "rules\n")
        put(clone / "OLD.md", "old\n")
        # A link into the clone pointing elsewhere is ours: relinked, not backed up.
        (self.home / ".pi").mkdir()
        os.symlink("../.local/share/agents/OLD.md", self.home / ".pi/AGENTS.md")
        plan = link.link(self.paths, stow, ["agents"], "s")
        self.assertEqual(
            [(c.link, c.kind) for c in plan.changes],
            [(".claude/CLAUDE.md", "create"), (".pi/AGENTS.md", "relink")],
        )
        self.run_plan(plan)
        self.assertEqual((self.home / ".claude/CLAUDE.md").read_text(), "rules\n")
        self.assertEqual(
            os.readlink(self.home / ".pi/AGENTS.md"), "../.local/share/agents/AGENTS.md"
        )
        self.assertEqual(link.link(self.paths, stow, ["agents"], "s").pending(), [])

        removed = link.unlink(self.paths, stow, ["agents"])
        self.assertEqual([c.kind for c in removed.changes], ["unlink", "unlink"])

    def test_a_clone_recipe_for_another_distro_is_ignored(self):
        put(
            self.stow / "agents/module.json",
            '{"label":"a","description":"d","install":[{"kind":"git","url":"https://h/a.git",'
            '"dest":"~/a","links":{"~/x":"x"},"distros":["arch"]}]}',
        )
        found = modules.load_all(self.paths)
        cases: list[tuple[modules.Distro | None, list[str]]] = [
            ("arch", ["agents"]),
            ("fedora", []),
            (None, []),
        ]
        for distro, packages in cases:
            stow = StowDir.modules(self.paths, found, ["agents"], distro)
            self.assertEqual(stow.packages(), packages, distro)

    def test_a_clone_link_on_a_home_file_is_refused(self):
        self.agents()
        put(self.stow / "zsh/home/.pi/AGENTS.md", "dup\n")
        with (
            self.assertRaisesRegex(
                LinkError,
                r"^~/\.pi/AGENTS\.md is in two stow packages: agents and zsh$",
            ),
            self.assertLogs("othala.link.plan", "WARNING"),
        ):
            self.plan("agents", "zsh", names=("agents", "zsh"))

    def test_a_glob_links_each_child_directory_of_the_clone(self):
        skills = self.skills()
        for name in ("a", "b", ".hidden"):
            put(skills / name / "SKILL.md", f"{name}\n")
        put(skills / "README.md", "not a skill\n")
        os.symlink("a", skills / "alias")
        local = self.home / ".claude/skills"
        put(local / "synced/x/SKILL.md", "local\n")
        put(local / "paseo/SKILL.md", "daemon\n")

        plan = self.plan(names=("skills",))
        self.assertEqual(
            self.kinds(plan),
            [("create", ".claude/skills/a"), ("create", ".claude/skills/b")],
        )
        self.run_plan(plan)
        self.assertEqual(os.readlink(local / "a"), "../../.local/share/agents/skills/a")
        self.assertEqual((local / "synced/x/SKILL.md").read_text(), "local\n")
        self.assertEqual((local / "paseo/SKILL.md").read_text(), "daemon\n")
        self.assertEqual(self.plan(names=("skills",)).pending(), [])

    def test_a_child_removed_from_the_clone_has_its_link_removed(self):
        skills = self.skills()
        for name in ("a", "b"):
            put(skills / name / "SKILL.md", f"{name}\n")
        self.run_plan(self.plan(names=("skills",)))
        shutil.rmtree(skills / "b")
        local = self.home / ".claude/skills"
        os.symlink("../../elsewhere/x", local / "foreign")
        put(local / "synced/SKILL.md", "local\n")

        plan = self.plan(names=("skills",))
        self.assertEqual(self.kinds(plan), [("stale", ".claude/skills/b")])
        self.run_plan(plan)
        self.assertEqual(sorted(os.listdir(local)), ["a", "foreign", "synced"])

    def test_a_glob_on_a_missing_clone_warns_and_removes_nothing(self):
        self.skills()
        local = self.home / ".claude/skills"
        local.mkdir(parents=True)
        os.symlink("../../.local/share/agents/skills/a", local / "a")
        stow = self.dir("skills")
        self.assertEqual(stow.packages(), ["skills"])
        with self.assertLogs("othala.link.plan", "WARNING"):
            self.assertEqual(link.link(self.paths, stow, ["skills"], "s").changes, [])

    def test_per_child_links_become_a_glob_in_place(self):
        skills = self.skills()
        put(skills / "a/SKILL.md", "a\n")
        put(
            self.stow / "skills/module.json",
            '{"label":"s","description":"d","install":[{"kind":"git","url":"https://h/agents.git",'
            '"dest":"~/.local/share/agents","links":{"~/.claude/skills/a":"skills/a"}}]}',
        )
        self.run_plan(self.plan(names=("skills",)))
        self.skills()
        self.assertEqual(self.plan(names=("skills",)).pending(), [])

    def test_a_glob_under_a_folded_directory_is_refused(self):
        skills = self.skills()
        put(skills / "a/SKILL.md", "a\n")
        (self.home / ".claude").mkdir()
        os.symlink("../.local/share/agents/skills", self.home / ".claude/skills")
        with self.assertRaisesRegex(LinkError, "folded stow directory") as raised:
            self.plan(names=("skills",))
        self.assertIn("rm ~/.claude/skills", raised.exception.hint or "")

    def test_unlink_removes_a_globs_links_and_its_dangling_ones(self):
        skills = self.skills()
        for name in ("a", "b"):
            put(skills / name / "SKILL.md", f"{name}\n")
        self.run_plan(self.plan(names=("skills",)))
        shutil.rmtree(skills / "b")
        put(self.home / ".claude/skills/synced/SKILL.md", "local\n")
        removed = link.unlink(self.paths, self.dir("skills"), ["skills"])
        self.assertEqual(
            self.kinds(removed),
            [("unlink", ".claude/skills/a"), ("stale", ".claude/skills/b")],
        )

    def test_gnupg_directory_is_created_0700(self):
        put(self.stow / "gpg/module.json", manifest("gpg"))
        put(self.stow / "gpg/home/.gnupg/gpg.conf", "use-agent\n")
        put(self.stow / "gpg/home/.gnupg/sub/item", "x\n")
        self.run_plan(self.plan("gpg", names=("gpg",)))
        self.assertEqual(stat.S_IMODE((self.home / ".gnupg").stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.home / ".gnupg/sub").stat().st_mode), 0o700)


class LinkInsideHomeTests(Fixture):
    """The layout of a real machine, where the checkout sits inside HOME and stow's links are not the shortest."""

    def setUp(self):
        self.fixture(INSIDE)

    def test_links_everything_then_nothing_to_do(self):
        self.assertEqual(self.run_link().ok, 6)
        tree = self.tree()
        self.assertEqual(
            tree[".zshenv"],
            "-> .local/share/othala/repo/modules/tools/zsh/home/.zshenv",
        )
        self.assertEqual(
            tree[".local/bin/tool"],
            "-> ../../.local/share/othala/repo/modules/tools/bin/home/.local/bin/tool",
        )
        self.assertEqual(self.plan().pending(), [])


@unittest.skipUnless(shutil.which("stow"), "GNU stow is not installed")
class StowParityTests(Fixture):
    """Where GNU stow is installed, it and the linker must leave the same tree.

    The same links, spelled the same, and the same directories; then both
    unlink back to the same tree too.
    """

    def stow_run(self, stow_dir: Path, target: Path, flag: str) -> None:
        for name in ("bin", "zsh"):
            subprocess.run(
                ["stow", "--dir", str(stow_dir / name), "--target", str(target)]
                + ["--no-folding", flag, "home"],
                check=True,
            )

    def same_tree_as_gnu_stow(self, checkout: str) -> None:
        self.fixture(checkout)
        # Stow's twin: a copy of HOME, checkout included.
        twin = self.sandbox / "twin"
        shutil.copytree(self.home, twin, symlinks=True)
        twin_stow = (
            twin / ".local/share/othala/repo/modules/tools"
            if checkout == INSIDE
            else self.stow
        )
        # A dangling link into the stow directory, which a restow cleans up.
        for home, stow in [(self.home, self.stow), (twin, twin_stow)]:
            (home / ".config/zsh").mkdir(parents=True, exist_ok=True)
            gone = str(stow / "zsh/home/.config/zsh/gone.zsh")
            os.symlink(
                link.relative(str(home / ".config/zsh"), gone),
                home / ".config/zsh/gone.zsh",
            )

        self.run_link()
        self.stow_run(twin_stow, twin, "--restow")
        self.assertEqual(_tree(self.home), _tree(twin))
        self.run_unlink("bin", "zsh")
        self.stow_run(twin_stow, twin, "--delete")
        self.assertEqual(_tree(self.home), _tree(twin))

    def test_with_the_checkout_beside_home(self):
        self.same_tree_as_gnu_stow(BESIDE)

    def test_with_the_checkout_inside_home(self):
        self.same_tree_as_gnu_stow(INSIDE)


def _tree(home: Path) -> dict[str, str]:
    out = {}
    for rel, kind in _fsread.walk(str(home)):
        if rel == ".local" or rel.startswith((".local/state", ".local/share")):
            continue
        out[rel] = f"-> {os.readlink(home / rel)}" if kind == "symlink" else kind
    return out


if __name__ == "__main__":
    unittest.main()
