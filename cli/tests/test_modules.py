import tempfile
import unittest
from pathlib import Path

from othala.modules import catalog as modules
from othala.modules.catalog import ModuleError
from othala.paths import Paths


class ModuleTests(unittest.TestCase):
    def setUp(self):
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = sandbox / "home"
        self.root = sandbox / "repo"
        self.home.mkdir()
        self.paths = Paths.from_env(
            {"HOME": str(self.home), "OTHALA_ROOT": str(self.root)}
        )

    def put(self, layer: str, name: str, body: str) -> None:
        path = self.root / "modules" / layer / name / "module.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)

    def simple(self, layer: str, name: str, *requires: str) -> None:
        req = ",".join(f'"{r}"' for r in requires)
        self.put(
            layer, name, f'{{"label":"{name}","description":"d","requires":[{req}]}}'
        )

    def load(self) -> list[modules.Module]:
        return modules.load_all(self.paths)

    def test_discovers_modules_sorted_with_their_layer(self):
        self.put(
            "tools",
            "nvim",
            '{"label":"Editor","description":"d","requires":["theme"],'
            '"service":"x.service","install":[{"kind":"pkg","arch":["neovim",{"name":"qs","aur":true}]}]}',
        )
        self.simple("desktop", "plasma")
        self.simple("tools", "theme")
        stray = self.root / "modules/tools/stray/notes.txt"
        stray.parent.mkdir(parents=True)
        stray.write_text("no manifest")
        (self.root / "modules/README").write_text("not a layer")
        found = self.load()
        self.assertEqual([m.name for m in found], ["nvim", "plasma", "theme"])
        nvim = modules.find(found, "nvim")
        self.assertEqual(nvim.layer, "tools")
        self.assertEqual(nvim.service, "x.service")
        self.assertEqual([p.name for p in nvim.packages("arch")], ["neovim", "qs"])
        self.assertTrue(nvim.home.endswith("nvim/home"))
        with self.assertRaisesRegex(ModuleError, "no module named nope") as raised:
            modules.find(found, "nope")
        self.assertEqual(raised.exception.hint, "modules: nvim plasma theme")

    def test_a_bad_manifest_is_an_error(self):
        bodies = [
            '{"label":"x"}',
            '{"label":"x","description":"d","extra":1}',
            '{"label":"x","label":"y","description":"d"}',
            '{"label":"x","description":"d","requires":null}',
            '{"label":"x","description":"d","requires":["../x"]}',
            '{"label":"x","description":"d","install":[{"kind":"pkg","arch":["-bad"]}]}',
            '{"label":"x","description":"d","install":[{"kind":"nope"}]}',
            '{"label":"x","description":"d","install":[{"kind":"pkg","fedora":[{"name":"a","aur":true}]}]}',
            '{"label":"x","description":"d","install":[{"kind":"pkg","arch":["a"],"distros":["arch"]}]}',
            '{"label":"x","description":"d","install":[{"kind":"npm","packages":["a@1"]}]}',
            '{"label":"x","description":"d","install":[{"kind":"git","url":"http://h/a","dest":"~/a"}]}',
            '{"label":"x","description":"d","install":[{"kind":"git","url":"https://h/a","dest":"~/a","links":{"~/x":"../a"}}]}',
            '{"label":"x","description":"d","install":[{"kind":"git","url":"https://h/a","dest":"~/a","links":{"~/x/*":"x"}}]}',
            '{"label":"x","description":"d","install":[{"kind":"git","url":"https://h/a","dest":"~/a","links":{"~/x":"x/*"}}]}',
            '{"label":"x","description":"d","install":[{"kind":"git","url":"https://h/a","dest":"~/a","links":{"~/x/*/y":"x/*"}}]}',
            '{"label":"x","description":"d","install":[{"kind":"git","url":"https://h/a","dest":"~/a","links":{"~/*":"x/*"}}]}',
            '{"label":"x","description":"d","install":[{"kind":"git","url":"https://h/a","dest":"~/a","links":{"~/a*b":"x"}}]}',
            '{"label":"x","description":"d","install":[{"kind":"release","version":"https://h/v","asset":"a","platforms":{"x":"y"},"dest":"~/a-{version}","links":{"~/b":"{dir}"}}]}',
            '{"label":"x","description":"d","service":NaN}',
            "[]",
        ]
        for body in bodies:
            with self.subTest(body=body):
                self.put("tools", "a", body)
                with self.assertRaises(ModuleError):
                    self.load()

    def test_a_valid_release_and_unflagged_extras_load(self):
        self.put(
            "tools",
            "a",
            '{"label":"x","description":"d","install":['
            '{"kind":"pkg","arch":[{"name":"a","aur":true,"zzz":1}]},'
            '{"kind":"release","version":{"github":"o/r"},"asset":"a-{version}-{platform}.tgz",'
            '"platforms":{"x86_64":"x"},"dest":"~/.local/share/t-{version}",'
            '"links":{"~/.local/bin/t":"{dir}/bin/t"},'
            '"verify":{"checksums":"https://h/{version}/SUMS"}}]}',
        )
        self.assertEqual(self.load()[0].install[1].kind, "release")

    def test_a_glob_link_on_both_sides_loads(self):
        self.put(
            "tools",
            "a",
            '{"label":"x","description":"d","install":[{"kind":"git","url":"https://h/a",'
            '"dest":"~/a","links":{"~/.claude/skills/*":"skills/*"}}]}',
        )
        self.assertEqual(
            self.load()[0].install[0].links, (("~/.claude/skills/*", "skills/*"),)
        )

    def test_unknown_layer_is_an_error(self):
        self.simple("misc", "a")
        with self.assertRaisesRegex(ModuleError, "not a module layer") as raised:
            self.load()
        self.assertEqual(raised.exception.hint, "layers: system desktop tools")

    def test_same_name_in_two_layers_is_an_error(self):
        self.simple("tools", "dup")
        self.simple("system", "dup")
        with self.assertRaisesRegex(ModuleError, r"dup.*system.*tools"):
            self.load()

    def test_closure_adds_requirements_first(self):
        self.simple("tools", "a", "b")
        self.simple("tools", "b", "c")
        self.simple("tools", "c")
        self.assertEqual(modules.closure(self.load(), ["a", "c"]), ["c", "b", "a"])

    def test_unknown_requirement_names_the_known_modules(self):
        self.simple("tools", "a", "ghost")
        with self.assertRaisesRegex(ModuleError, "no module named ghost") as raised:
            modules.closure(self.load(), ["a"])
        self.assertEqual(raised.exception.hint, "modules: a")

    def test_cycle_is_an_error(self):
        self.simple("tools", "a", "b")
        self.simple("tools", "b", "a")
        with self.assertRaisesRegex(ModuleError, "a -> b -> a"):
            modules.closure(self.load(), ["a"])

    def test_distro_follows_the_environment_then_os_release(self):
        etc = self.root / "etc"
        etc.mkdir(parents=True)
        self.assertIsNone(modules.distro({}, str(etc)))
        for text, want in [
            ('NAME="Arch Linux"\nID=arch\n', "arch"),
            ('ID="fedora"\nVERSION_ID=43\n', None),
            ("ID_LIKE=arch\n", None),
            ("ID=debian\n", None),
        ]:
            (etc / "os-release").write_text(text)
            self.assertEqual(modules.distro({}, str(etc)), want, text)
        self.assertEqual(modules.distro({"OTHALA_OS_ID": "arch"}, str(etc)), "arch")
        self.assertEqual(modules.distro({"OTHALA_OS_ID": "fedora"}, str(etc)), None)
        self.assertEqual(modules.distro({"OTHALA_OS_ID": ""}, str(etc)), None)

    def test_a_module_runs_where_it_has_packages(self):
        self.put(
            "tools",
            "arch-pkg",
            '{"label":"a","description":"d","install":[{"kind":"pkg","arch":["x"]}]}',
        )
        self.put(
            "tools",
            "empty-pkg",
            '{"label":"a","description":"d","install":[{"kind":"pkg","arch":[]}]}',
        )
        self.simple("tools", "bare")
        self.simple("system", "sys")
        found = self.load()

        def here(distro):
            return [m.name for m in found if m.runs_here(distro)]

        self.assertEqual(here(None), [])
        self.assertEqual(here("arch"), ["arch-pkg", "bare", "sys"])
        self.assertEqual(modules.find(found, "arch-pkg").packages("arch")[0].name, "x")

    def test_absent_list_enables_every_runnable_module_and_what_it_requires(self):
        self.simple("tools", "a")
        self.simple("system", "b")
        found = self.load()
        self.assertEqual(modules.enabled(found, None, None), [])
        self.assertEqual(modules.enabled(found, "arch", None), ["a", "b"])

    def test_an_explicit_list_is_closed_under_requires(self):
        self.simple("tools", "a", "b")
        self.simple("tools", "b")
        self.simple("tools", "c")
        found = self.load()
        self.assertEqual(modules.enabled(found, None, ["a"]), ["b", "a"])
        self.assertEqual(modules.enabled(found, None, []), [])
        with self.assertLogs("othala.modules.catalog", "WARNING"):
            self.assertEqual(modules.enabled(found, None, ["ghost", "c"]), ["c"])

    def test_a_renamed_module_reads_as_its_successors(self):
        self.simple("tools", "claude")
        self.simple("tools", "zsh")
        found = self.load()
        self.assertEqual(
            modules.enabled(found, None, ["agents-common", "opencode", "zsh"]),
            ["claude", "zsh"],
        )
        listed = ["agents", "agents-common", "opencode", "ghost"]
        self.assertEqual(modules.renamed(found, listed), ["claude", "ghost"])
        only = [m for m in found if m.name != "claude"]
        self.assertEqual(modules.renamed(only, ["agents"]), [])

    def test_a_module_that_exists_is_not_renamed(self):
        self.simple("tools", "agents")
        self.simple("tools", "opencode")
        found = self.load()
        self.assertEqual(modules.renamed(found, ["agents"]), ["agents"])
        self.assertEqual(modules.renamed(found[:1], ["pi"]), ["agents"])

    def test_pgp_keys_and_flatpak_recipes_validate(self):
        fp = "227ff3f8f829d9a9314d9eba02bb8048bbff222c"
        self.put(
            "tools",
            "tud",
            '{"label":"TUD","description":"d","install":['
            f'{{"kind":"pkg","arch":[{{"name":"python-eduvpn-client","aur":true,"pgp_keys":[{{"url":"https://app.eduvpn.org/key.asc","fingerprint":"{fp}"}}]}}]}},'
            '{"kind":"flatpak","packages":["app.eduroam.geteduroam"]}]}',
        )
        mod = modules.find(self.load(), "tud")
        pkg = mod.packages("arch")[0]
        self.assertEqual(pkg.pgp_keys[0].fingerprint, fp.upper())
        self.assertEqual(mod.install[1].kind, "flatpak")
        self.assertEqual(mod.install[1].remote, "flathub")
        self.assertEqual(mod.install[1].remote_url, modules.FLATHUB_URL)

        bad = [
            f'{{"label":"x","description":"d","install":[{{"kind":"pkg","arch":[{{"name":"a","aur":false,"pgp_keys":[{{"url":"https://h/k","fingerprint":"{fp}"}}]}}]}}]}}',
            '{"label":"x","description":"d","install":[{"kind":"pkg","arch":[{"name":"a","aur":true,"pgp_keys":[{"url":"http://h/k","fingerprint":"227ff3f8f829d9a9314d9eba02bb8048bbff222c"}]}]}]}',
            '{"label":"x","description":"d","install":[{"kind":"pkg","arch":[{"name":"a","aur":true,"pgp_keys":[{"url":"https://h/k","fingerprint":"deadbeef"}]}]}]}',
            '{"label":"x","description":"d","install":[{"kind":"flatpak","packages":[]}]}',
            '{"label":"x","description":"d","install":[{"kind":"flatpak","packages":["not-an-app-id"]}]}',
            '{"label":"x","description":"d","install":[{"kind":"flatpak","remote":"custom","packages":["org.example.App"]}]}',
        ]
        for body in bad:
            with self.subTest(body=body):
                self.put("tools", "bad", body)
                with self.assertRaises(ModuleError):
                    self.load()

    def test_conditional_overlays_validate_peers(self):
        self.simple("tools", "git")
        self.simple("tools", "tud")
        overlay = self.root / "modules/tools/tud/for/git/home/.config/git/config.tud"
        overlay.parent.mkdir(parents=True)
        overlay.write_text("[user]\nemail = a@tudelft.nl\n")
        found = self.load()
        tud = modules.find(found, "tud")
        self.assertEqual([p for p, _ in tud.overlays], ["git"])

        ghost = self.root / "modules/tools/tud/for/ghost/home/f"
        ghost.parent.mkdir(parents=True)
        ghost.write_text("x\n")
        with self.assertRaisesRegex(
            ModuleError, "overlay peer 'ghost' is not a known module"
        ):
            self.load()
        (self.root / "modules/tools/tud/for/ghost/home/f").unlink()
        (self.root / "modules/tools/tud/for/ghost/home").rmdir()
        (self.root / "modules/tools/tud/for/ghost").rmdir()

        self.simple("tools", "tud", "git")
        with self.assertRaisesRegex(ModuleError, "already requires git"):
            self.load()

    def test_options_system_service_and_system_env_validate(self):
        self.put(
            "tools",
            "netbird",
            '{"label":"NetBird","description":"d",'
            '"install":[{"kind":"pkg","arch":[{"name":"netbird-bin","aur":true}]}],'
            '"system_service":"netbird@main.service",'
            '"system_env":{"file":"default/netbird","env":{"NB_ENABLE_PQ_MLKEM":"true"}},'
            '"options":{'
            '"gui":{"label":"GUI","default":false,"install":[{"kind":"pkg","arch":[{"name":"netbird-ui-bin","aur":true}]}],"service":"netbird-ui.service"},'
            '"ssh":{"label":"SSH","default":true,"system_env":{"NB_ALLOW_SERVER_SSH":"true"}}'
            "}}",
        )
        gui_unit = (
            self.root
            / "modules/tools/netbird/options/gui/home/.config/systemd/user/netbird-ui.service"
        )
        gui_unit.parent.mkdir(parents=True)
        gui_unit.write_text("[Unit]\nDescription=NetBird UI\n")

        mod = modules.find(self.load(), "netbird")
        self.assertEqual(mod.system_service, "netbird@main.service")
        assert mod.system_env is not None
        self.assertEqual(mod.system_env.file, "default/netbird")
        self.assertEqual([o.name for o in mod.options], ["gui", "ssh"])
        gui_opt = mod.option("gui")
        ssh_opt = mod.option("ssh")
        assert gui_opt is not None and ssh_opt is not None
        self.assertIsNotNone(gui_opt.home)
        self.assertIsNone(ssh_opt.home)
        self.assertEqual([p.name for p in mod.packages("arch")], ["netbird-bin"])
        self.assertEqual(
            [p.name for p in mod.packages("arch", ["gui"])],
            ["netbird-bin", "netbird-ui-bin"],
        )
        self.assertEqual(mod.user_services(), ())
        self.assertEqual(mod.user_services(["gui"]), ("netbird-ui.service",))
        self.assertIn("NB_ENABLE_PQ_MLKEM=true\n", mod.render_system_env() or "")
        self.assertIn("NB_ALLOW_SERVER_SSH=true\n", mod.render_system_env() or "")
        self.assertNotIn("NB_ALLOW_SERVER_SSH", mod.render_system_env([]) or "")

        bad_opt = self.root / "modules/tools/netbird/options/unknown/home/f"
        bad_opt.parent.mkdir(parents=True)
        bad_opt.write_text("x\n")
        with self.assertRaisesRegex(ModuleError, "option 'unknown' is not declared"):
            self.load()
        bad_opt.unlink()
        bad_opt.parent.rmdir()
        bad_opt.parent.parent.rmdir()

        self.put(
            "tools",
            "other",
            '{"label":"Other","description":"d","system_env":{"file":"default/netbird"}}',
        )
        with self.assertRaisesRegex(ModuleError, "both .* declare system_env"):
            self.load()
        (self.root / "modules/tools/other/module.json").unlink()
        (self.root / "modules/tools/other").rmdir()

        for body in (
            '{"label":"x","description":"d","options":{"a":{"label":"A","system_env":{"K":"1"}}}}',
            '{"label":"x","description":"d","system_env":{"file":"/etc/a"}}',
            '{"label":"x","description":"d","system_env":{"file":"a","env":{"1BAD":"x"}}}',
            '{"label":"x","description":"d","system_env":{"file":"a","env":{"OK":"a\\nb"}}}',
            '{"label":"x","description":"d","options":{"a":{"label":"A","default":"yes"}}}',
            '{"label":"x","description":"d","system_service":"-bad.service"}',
        ):
            with self.subTest(body=body):
                self.put("tools", "bad", body)
                with self.assertRaises(ModuleError):
                    self.load()

    def test_repo_config_modules_load_including_netbird(self):
        repo_config = Path(__file__).resolve().parents[2] / "config"
        paths = Paths.from_env(
            {"HOME": str(self.home), "OTHALA_ROOT": str(repo_config)}
        )
        found = modules.load_all(paths)
        nb = modules.find(found, "netbird")
        self.assertEqual(nb.system_service, "netbird@main.service")
        self.assertEqual(
            [opt.name for opt in nb.options],
            ["gui", "ssh", "pq-strict", "block-inbound"],
        )
        nb_gui = nb.option("gui")
        assert nb_gui is not None
        self.assertIsNotNone(nb_gui.home)
        self.assertEqual([peer for peer, _ in nb.overlays], ["zsh"])
        rendered = nb.render_system_env(["ssh", "pq-strict", "block-inbound"])
        assert rendered is not None
        for line in (
            "NB_ENABLE_PQ_MLKEM=true",
            "NB_ALLOW_SERVER_SSH=true",
            "NB_PQ_MLKEM_STRICT=true",
            "NB_BLOCK_INBOUND=true",
        ):
            self.assertIn(f"{line}\n", rendered)


if __name__ == "__main__":
    unittest.main()
