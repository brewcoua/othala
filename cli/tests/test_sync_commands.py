"""`othala sync` on twin machines: Rust and Python install the same things and print the same lines."""

import json

from twin import Twin


def module(**fields) -> str:
    return json.dumps({"label": "X", "description": "d", **fields})


class Sync(Twin):
    def setUp(self):
        super().setUp()
        for side in self.sides:
            side.make_checkout(
                {
                    "modules/tools/a/module.json": module(
                        install=[{"kind": "pkg", "arch": ["pkg-a"]}]
                    ),
                    "modules/tools/b/module.json": module(
                        requires=["a"], install=[{"kind": "pkg", "arch": ["pkg-b"]}]
                    ),
                    "modules/tools/c/module.json": module(
                        install=[{"kind": "pkg", "arch": ["pkg-c"]}]
                    ),
                }
            )
            side.write(".config/othala/local.toml", '[modules]\nenabled = ["a", "c"]\n')

    def test_pkg_installs_the_enabled_modules(self):
        result = self.same("sync", "pkg", code=0)
        self.assertEqual(self.python.stubs.installed(), ["pkg-a", "pkg-c"])
        self.assertIn("ok:", result.err)

    def test_pkg_with_modules_takes_what_they_require(self):
        self.same("sync", "packages", "b", code=0)
        self.assertEqual(self.python.stubs.installed(), ["pkg-a", "pkg-b"])
        self.assertEqual(self.rust.stubs.installed(), ["pkg-a", "pkg-b"])

    def test_dry_run_changes_nothing(self):
        self.same("-n", "sync", "pkg", code=0)
        self.assertEqual(self.python.stubs.installed(), [])

    def test_plugins_without_nvim_or_tmux_warn(self):
        result = self.same("sync", "plugins", code=0)
        self.assertIn("nvim is not installed", result.err)

    def test_only_pkg_takes_modules(self):
        result = self.same("sync", "plugins", "a", code=2)
        self.assertIn("only pkg takes modules", result.err)

    def test_an_unknown_module_is_refused(self):
        self.same("sync", "pkg", "nope", code=1)

    def test_an_unknown_target_is_refused(self):
        rust, python = (side.run("sync", "everything") for side in self.sides)
        self.assertEqual((python.code, rust.code), (2, 2))
        self.assertIn("possible values: pkg, plugins, all", rust.err)
        self.assertIn("pkg", python.err)

    def test_all_is_the_default(self):
        self.same("sync", code=0)
        self.assertEqual(self.python.stubs.installed(), ["pkg-a", "pkg-c"])
