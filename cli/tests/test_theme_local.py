"""local.toml edits: what `othala` writes back when it sets, unsets or pins.

The first group is the Rust unit tests of the same writer; the second runs the
edits through both binaries on the same files, among them the shapes that tomlkit
got wrong (a table written before the next one lost its blank line).
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_render_parity import RUST

from othala import theme_local
from othala._theme_files import ThemeError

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

    def test_overrides_written_as_dotted_keys_are_refused(self):
        with self.assertRaisesRegex(ThemeError, "cannot edit"):
            theme_local.render("overrides.shape.radius = 4\n", {}, None)
        with self.assertRaisesRegex(ThemeError, "cannot edit"):
            theme_local.render("[overrides]\nshape.radius = 4\n", {}, None)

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
)
EDITS = (
    ("theme", "set", "shape.radius", "8"),
    ("theme", "set", "colors.primary", "#112233", "fonts.size", "13"),
    ("theme", "set", "scheme", "nocturne-dark"),
    ("theme", "unset", "shape.radius"),
    ("theme", "unset", "scheme"),
    ("theme", "unset", "--all"),
)


@unittest.skipUnless(
    RUST.is_file() and os.geteuid() != 0, "needs the Rust binary and a non-root user"
)
class RustParityTests(unittest.TestCase):
    def edited(self, launcher: list[str], text: str, edit: tuple[str, ...]) -> str:
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        home, repo = sandbox / "home", sandbox / "repo"
        (home / ".config/othala").mkdir(parents=True)
        (sandbox / "bin").mkdir()
        (sandbox / "run").mkdir()
        shutil.copytree(FIXTURE, repo)
        env = {
            "HOME": str(home),
            "OTHALA_ROOT": str(repo),
            "PATH": str(sandbox / "bin"),
            "PYTHONPATH": str(CLI),
            "LC_ALL": "C",
            "NO_COLOR": "1",
            "XDG_RUNTIME_DIR": str(sandbox / "run"),
            "TMPDIR": str(sandbox),
        }
        # Something to apply over: the preset is active.
        subprocess.run(
            [RUST, "preset", "use", "ember"], env=env, capture_output=True, check=False
        )
        local = home / ".config/othala/local.toml"
        local.write_text(text)
        done = subprocess.run(
            [*launcher, *edit], env=env, capture_output=True, check=False
        )
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        return local.read_text()

    def test_every_edit_of_every_shape_matches_rust(self):
        python = [sys.executable, "-m", "othala"]
        for text in SHAPES:
            for edit in EDITS:
                with self.subTest(text=text, edit=edit):
                    self.assertEqual(
                        self.edited(python, text, edit),
                        self.edited([str(RUST)], text, edit),
                    )
