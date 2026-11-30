"""`-v` prints each program it starts as `debug: run: <command>`, as Rust does."""

import json

from twin import Twin


class RunLines(Twin):
    def test_module_add_with_v_shows_each_program_it_runs(self):
        def build(side):
            module = side.repo / "modules/tools/editor"
            module.mkdir(parents=True)
            (module / "module.json").write_text(
                json.dumps(
                    {
                        "label": "Editor",
                        "description": "d",
                        "install": [{"kind": "pkg", "arch": ["vim"]}],
                    }
                )
            )
            side.write(".config/othala/local.toml", "[modules]\nenabled = []\n")

        self.both(build)
        shown = self.same("-v", "module", "add", "editor", code=0)
        self.assertIn("debug: run: pacman -T vim", shown.err)
        self.assertIn("debug: run: sudo pacman -S --needed vim", shown.err)
        quiet = self.same("module", "rm", "editor", code=0)
        self.assertNotIn("run:", quiet.err)
