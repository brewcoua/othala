"""local.toml edits: what `othala` writes back when it sets, unsets or pins.

The first group is the unit tests of the writer; the second runs the edits
through the command line on the same files and compares the exit code and the
file with what the Rust CLI left (tests/golden/test_theme_local.txt), among them
the shapes that tomlkit got wrong (a table written before the next one lost its
blank line).
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

import golden
import inproc

from othala import theme_local

CLI = Path(__file__).resolve().parents[1]
FIXTURE = CLI / "tests/fixtures/config"
HEADER = theme_local.HEADER


class WriterTests(unittest.TestCase):
    def test_a_new_file_is_written_as_the_bash_wrote_it(self):
        new = {
            "shape": {"radius": 4},
            "match_wallpaper": False,
            "colors": {"primary": "#ff0066"},
        }
        self.assertEqual(
            theme_local.render(None, new, None),
            f"{HEADER}\n[overrides]\nmatch_wallpaper = false\n\n[overrides.shape]\nradius = 4\n\n"
            '[overrides.colors]\nprimary = "#ff0066"\n',
        )
        self.assertEqual(
            theme_local.render(None, {"shape": {"radius": 4}}, None),
            f"{HEADER}\n[overrides.shape]\nradius = 4\n",
        )

    def test_editing_keeps_comments_and_order(self):
        source = '# mine\nlook = "ember" # default\n\n[overrides.shape]\n# rounder\nradius = 4 # px\n'
        new = {"shape": {"radius": 8}, "colors": {"primary": "#ff0066"}}
        self.assertEqual(
            theme_local.render(source, new, None),
            '# mine\nlook = "ember" # default\n\n[overrides.shape]\n# rounder\nradius = 8 # px\n\n'
            '[overrides.colors]\nprimary = "#ff0066"\n',
        )
        self.assertEqual(
            theme_local.render(source, {}, None), '# mine\nlook = "ember" # default\n'
        )

    def test_a_flat_key_in_a_file_with_only_tables(self):
        source = f"{HEADER}\n[overrides.shape]\nradius = 4\n"
        new = {"shape": {"radius": 4}, "scheme": "x"}
        self.assertEqual(
            theme_local.render(source, new, None),
            f'{HEADER}\n[overrides]\nscheme = "x"\n\n[overrides.shape]\nradius = 4\n',
        )

    def test_the_header_stays_when_the_overrides_go(self):
        source = f"{HEADER}\n[overrides.shape]\nradius = 4\n"
        self.assertEqual(theme_local.render(source, {}, None), HEADER)

    def test_a_legacy_theme_key_is_written_back_as_preset(self):
        source = '# mine\ntheme = "ember" # default\n\n[overrides.shape]\nradius = 4\n'
        self.assertEqual(
            theme_local.render(source, {"shape": {"radius": 8}}, None),
            '# mine\npreset = "ember" # default\n\n[overrides.shape]\nradius = 8\n',
        )
        both = 'preset = "aurora"\ntheme = "ember"\n'
        self.assertEqual(theme_local.render(both, {}, None), 'preset = "aurora"\n')

    def test_the_preset_is_pointed_at_the_base_asked_for(self):
        new = {"shape": {"radius": 4}}
        self.assertEqual(
            theme_local.render(None, new, "ember"),
            f'{HEADER}preset = "ember"\n\n[overrides.shape]\nradius = 4\n',
        )
        self.assertEqual(
            theme_local.render('theme = "aurora" # old\n', {}, "ember"),
            'preset = "ember" # old\n',
        )
        self.assertEqual(
            theme_local.render(HEADER, {}, "ember"), f'{HEADER}preset = "ember"\n'
        )

    def test_the_first_overrides_table_keeps_a_blank_line_before_the_next(self):
        # The case tomlkit lost: the table written first has no blank line in
        # front of it in the file, and the one added after it still gets one.
        source = 'preset = "ember"\n[overrides.shape]\nradius = 4\n'
        new = {"shape": {"radius": 4}, "colors": {"primary": "#ff0066"}}
        self.assertEqual(
            theme_local.render(source, new, None),
            'preset = "ember"\n\n[overrides.shape]\nradius = 4\n\n'
            '[overrides.colors]\nprimary = "#ff0066"\n',
        )

    def test_a_new_table_goes_after_the_last_one_below_overrides(self):
        source = (
            '[overrides.fonts]\nsize = 11\n# note\n[overrides] # hdr\nscheme = "x"\n'
        )
        new = {"scheme": "x", "fonts": {"size": 11}, "shape": {"blur": True}}
        self.assertEqual(
            theme_local.render(source, new, None),
            "\n[overrides.fonts]\nsize = 11\n\n[overrides.shape]\nblur = true\n"
            '# note\n[overrides] # hdr\nscheme = "x"\n',
        )

    def test_comments_after_the_last_table_stay_after_it(self):
        self.assertEqual(
            theme_local.render(HEADER, {"shape": {"radius": 4}}, None),
            f"\n[overrides.shape]\nradius = 4\n{HEADER}",
        )

    def test_dotted_keys_are_edited_in_place_and_kept_together(self):
        source = '[overrides]\nshape.radius = 4 # px\nscheme = "x"\nshape.gap = 2\n'
        new = {"shape": {"radius": 8, "gap": 2, "blur": True}, "scheme": "x"}
        self.assertEqual(
            theme_local.render(source, new, None),
            '\n[overrides]\nshape.radius = 8 # px\nshape.gap = 2\nshape.blur = true\nscheme = "x"\n',
        )
        self.assertEqual(
            theme_local.render(
                "overrides.shape.radius = 4\n", {"shape": {"radius": 8}}, None
            ),
            "overrides.shape.radius = 8\n",
        )
        self.assertEqual(
            theme_local.render("overrides.shape.radius = 4\n", {}, None), "\n"
        )

    def test_an_overrides_that_is_not_a_table_is_replaced_by_one(self):
        self.assertEqual(
            theme_local.render(
                "overrides = { shape = { radius = 4 } }\n",
                {"shape": {"radius": 8}},
                None,
            ),
            "\n[overrides.shape]\nradius = 8\n",
        )
        self.assertEqual(
            theme_local.render('[[overrides]]\nscheme = "x"\n', {"scheme": "y"}, None),
            '\n[overrides]\nscheme = "y"\n',
        )

    def test_values_are_written_as_toml_edit_writes_them(self):
        cases = {
            True: "true",
            4: "4",
            12.0: "12.0",
            0.1: "0.1",
            1e21: "1000000000000000000000.0",
            1e-7: "0.0000001",
            -0.5: "-0.5",
            "plain": '"plain"',
            "tab\there": '"tab\\there"',
            "it's": '"it\'s"',
            'say "hi"': "'say \"hi\"'",
            "C:\\x": "'C:\\x'",
            "a'b\"c": '"""a\'b"c"""',
            "x\x07y": '"x\\u0007y"',
            "é": '"é"',
            "a\nb": '"""\na\nb"""',
            (1, "a", 2.5): None,
        }
        for value, expected in cases.items():
            if expected is None:
                continue
            with self.subTest(value=value):
                self.assertEqual(theme_local.toml_value(value), expected)
        self.assertEqual(theme_local.toml_value([1, "a", 2.5]), '[1, "a", 2.5]')
        self.assertEqual(theme_local.key("a b"), '"a b"')
        self.assertEqual(theme_local.key("a-b_1"), "a-b_1")


SHAPES = (
    'preset = "ember"\n',
    'preset = "ember"\n\n[overrides.shape]\nradius = 4\n',
    'preset = "ember"\n[overrides.shape]\nradius = 4\n',
    'preset = "ember"\n# why\n[overrides.shape]\nradius = 4\n',
    "[overrides.shape]\nradius = 4\n",
    "# top\n[overrides.shape]\nradius = 4\n",
    '[modules]\nenabled = ["foot"]\n',
    'preset = "ember"\n[modules]\nenabled = ["foot"]\n[overrides.shape]\nradius = 4\n',
    'preset = "ember"\n[overrides.shape]\nradius = 4\n[modules]\nenabled = ["foot"]\n',
    'preset = "ember"\n[overrides]\nscheme = "ember-dark" # c\n',
    (
        'theme = "ember"\n# other\n\n[overrides.fonts]\n# why\nsize = 11\n# a\n'
        '[overrides.colors] # h\naccent = "#00ff66" # c\nprimary = "#ff0066"\n\n'
        '# note\n[overrides] # hdr\nscheme = "ember-dark"\n'
    ),
    (
        '# r\ntheme = "ember"\n\n[overrides.fonts]\nsize = 11\n\n# note\n'
        '[overrides] # hdr\n# why\nscheme = "ember-dark"\n\n[modules] # hdr\n'
        'enabled = ["foot"]\n\n# end\n'
    ),
    f"{HEADER}",
    # dotted keys, inline tables and arrays of tables, which Rust edits in place or replaces
    "[overrides]\nshape.radius = 4\n",
    '# top\n[overrides]\n# why\nshape.radius = 4 # c\n# more\nshape.gap = 2\ncolors.primary = "#ff0066"\nscheme = "ember-dark"\n\n[modules]\nenabled = ["foot"]\n',
    '[overrides]\nshape.radius = 4\nscheme = "ember-dark"\nshape.gap = 2\n',
    'preset = "ember"\n# c\noverrides.shape.radius = 4\noverrides.scheme = "ember-dark"\n# t\n[modules]\nenabled = ["foot"]\n[other]\nx = 1\n',
    'overrides.shape.radius = 4\n[modules]\nenabled = ["foot"]\n[other]\nx = 1\n',
    'preset = "ember"\n# inl\noverrides = { scheme = "ember-dark", shape = { radius = 4 } }\nother = 1\n[modules]\nenabled = ["foot"]\n',
    '[modules]\nenabled = ["foot"]\n[[overrides]]\nscheme = "ember-dark"\n[other]\nx = 1\n',
    '# lead\n[[overrides]]\nscheme = "ember-dark"\n[[overrides]]\nscheme = "x"\n[modules]\nenabled = ["foot"]\n',
    'overrides = 5\n[modules]\nenabled = ["foot"]\n',
    "[overrides.shape]\nradius.x = 4\n",
    '[overrides]\nshape.radius = 4\n[overrides.colors]\nprimary = "#ff0066"\n',
    '[overrides]\nshape = { radius = 4, gap = 2 }\ncolors.primary = "#ff0066"\n',
    "overrides.shape = { radius = 4 }\n",
    'preset = "ember"\ntheme = "x"\noverrides.shape.radius = 4 # k\n',
)
EDITS = (
    ("theme", "set", "shape.radius", "8"),
    ("theme", "set", "colors.primary", "#112233", "fonts.size", "13"),
    ("theme", "set", "scheme", "nocturne-dark"),
    ("theme", "unset", "shape.radius"),
    ("theme", "unset", "scheme"),
    ("theme", "unset", "--all"),
    ("theme", "set", "shape.gap", "2"),
    ("theme", "set", "shape.radius", "8", "shape.gap", "3", "scheme", "nocturne-dark"),
    ("theme", "unset", "shape.gap"),
    ("preset", "use", "ember"),
)


# The three tests below are what was recorded as one.
RECORDED_AS = "test_theme_local.RecordedEditTests.test_every_edit_of_every_shape_matches_the_recording"


@unittest.skipIf(os.geteuid() == 0, "the CLI refuses to run as root")
class RecordedEditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """A sandbox with the preset applied, built once; each edit starts from a copy."""
        cls.template = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.template)
        home, repo = cls.template / "home", cls.template / "repo"
        (home / ".config/othala").mkdir(parents=True)
        (cls.template / "bin").mkdir()
        (cls.template / "run").mkdir()
        shutil.copytree(FIXTURE, repo)
        # Something to apply over: the preset is active.
        run = inproc.run(
            ("preset", "use", "ember"), env=cls.env(cls.template), cwd=cls.template
        )
        assert run.returncode == 0, run.stderr

    @staticmethod
    def env(sandbox: Path) -> dict[str, str]:
        return {
            "HOME": str(sandbox / "home"),
            "OTHALA_ROOT": str(sandbox / "repo"),
            "PATH": str(sandbox / "bin"),
            "LC_ALL": "C",
            "NO_COLOR": "1",
            "XDG_RUNTIME_DIR": str(sandbox / "run"),
            "TMPDIR": str(sandbox),
        }

    def edited(self, text: str, edit: tuple[str, ...]) -> tuple[int, str]:
        """The exit code and the file after: an edit both refuse leaves it as it was."""
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        shutil.copytree(self.template, sandbox, symlinks=True, dirs_exist_ok=True)
        # The one thing the first run wrote with the sandbox's own path in it.
        for journal in sandbox.glob("home/.local/state/othala/txn/*/journal.json"):
            journal.write_text(
                journal.read_text().replace(str(self.template), str(sandbox))
            )
        local = sandbox / "home/.config/othala/local.toml"
        local.write_text(text)
        code = inproc.run(edit, env=self.env(sandbox), cwd=sandbox).returncode
        return code, local.read_text()

    def check(self, part: int, of: int) -> None:
        """Every edit of this part of the shapes; the parts together are what was recorded as one test."""
        self.golden = golden.Log(self, RECORDED_AS)
        first = len(SHAPES) * part // of
        last = len(SHAPES) * (part + 1) // of
        self.golden.skip("edit", first * len(EDITS))
        for text in SHAPES[first:last]:
            for edit in EDITS:
                with self.subTest(text=text, edit=edit):
                    recorded = self.golden.take("edit")
                    self.assertEqual(self.edited(text, edit), tuple(recorded))

    def test_every_edit_of_every_shape_matches_the_recording_1(self):
        self.check(0, 3)

    def test_every_edit_of_every_shape_matches_the_recording_2(self):
        self.check(1, 3)

    def test_every_edit_of_every_shape_matches_the_recording_3(self):
        self.check(2, 3)
