"""Colour-on log lines: Python styles them as Rust does, summaries and paths included."""

import json

from twin import Twin


class ColourLines(Twin):
    def setUp(self):
        super().setUp()
        for side in self.sides:
            side.make_checkout(
                {
                    "modules/tools/m/module.json": json.dumps(
                        {
                            "label": "M",
                            "description": "d",
                            "install": [{"kind": "pkg", "arch": ["pkg-m"]}],
                        }
                    ),
                    "modules/tools/m/home/.config/m.conf": "x\n",
                    "modules/tools/m/merge/.config/apprc": "[General]\nheld=old\n",
                }
            )
            side.write(".config/othala/local.toml", '[modules]\nenabled = ["m"]\n')
            del side.env["NO_COLOR"]
            side.env["OTHALA_COLOR"] = "always"

    def test_summaries_paths_and_counts_are_styled_alike(self):
        for args in (
            ("link",),
            ("sync", "pkg"),
            ("-n", "unlink", "--all"),
            ("unlink", "--all"),
            ("unlink",),
        ):
            result = self.same(*args)
            self.assertIn("\x1b[", result.err)
        self.assertIn("\x1b[1mlink\x1b[22m: \x1b[35m", self.python.run("link").err)
