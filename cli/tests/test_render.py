"""Emitter rendering, theme resolution and the catalogue, against tests/fixtures/config."""

import json
import os
import tempfile
import unittest
from pathlib import Path

import jinja2

from othala import catalogue, render, resolve
from othala._theme_files import ThemeError
from othala.paths import Paths

FIXTURE = Path(__file__).resolve().parent / "fixtures/config"
SNAPSHOTS = Path(__file__).resolve().parents[1] / "src/theme/snapshots"
STAMP = "2026-01-01T00:00:00Z"
ENABLED = [
    "bat",
    "btop",
    "foot",
    "librewolf",
    "mpv",
    "nvim",
    "starship",
    "task",
    "tmux",
]


def outer(error: BaseException) -> str:
    assert isinstance(error, resolve.ResolveError)
    return error.outer


class Sandbox:
    """A throwaway HOME and a checkout: the fixture, or an empty one to fill."""

    def __init__(self, test: unittest.TestCase, *, fixture: bool = True):
        base = Path(test.enterContext(tempfile.TemporaryDirectory()))
        self.home = base / "home"
        self.root = FIXTURE if fixture else base / "repo"
        self.home.mkdir()
        self.root.mkdir(exist_ok=True)
        self.paths = Paths.from_env(
            {"HOME": str(self.home), "OTHALA_ROOT": str(self.root)}
        )

    def put(self, path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def repo(self, rel: str, text: str) -> Path:
        return self.put(self.root / rel, text)

    def local(self, text: str) -> None:
        self.put(self.home / ".config/othala/local.toml", text)

    def enabled(self, names: list[str]) -> None:
        listed = ", ".join(f'"{n}"' for n in names)
        self.local(f"[modules]\nenabled = [{listed}]\n")

    def state(self, preset: str = "ember", overrides=None, forced=None):
        return resolve.resolve(
            self.paths, preset, forced, overrides or {}, applied_at=STAMP
        )

    def emitter(self, name: str) -> render.Emitter:
        return render.find(self.paths, name)


def fixture_home(test: unittest.TestCase) -> Sandbox:
    box = Sandbox(test)
    (box.home / ".librewolf/othala.default").mkdir(parents=True)
    box.put(
        box.home / ".librewolf/profiles.ini",
        "[Profile0]\nName=default\nIsRelative=1\nPath=othala.default\nDefault=1\n",
    )
    box.enabled(ENABLED)
    return box


def outer_of(error: BaseException) -> str:
    assert isinstance(error, resolve.ResolveError)
    return error.outer


def snapshot(name: str) -> str:
    text = (SNAPSHOTS / f"othala__theme__tests__emitters_{name}.snap").read_text()
    return text.split("\n---\n", 1)[1]


class SnapshotTests(unittest.TestCase):
    """Every emitter's output for the fixture presets, as Rust's insta snapshots hold it."""

    def rendered(self, name: str) -> str:
        box = fixture_home(self)
        state = box.state(name).state
        out = ""
        for emitter in render.emitters(box.paths, ENABLED):
            for w in render.render(box.paths, emitter, state).files:
                shown = resolve.tilde(box.paths, w.path)
                out += f"==> {shown} ({w.mode:o}) <==\n{w.content.decode()}\n"
        return out.replace(str(box.home), "~")

    def check(self, name: str):
        if not (SNAPSHOTS / f"othala__theme__tests__emitters_{name}.snap").is_file():
            self.skipTest("the Rust snapshots are not in this checkout")
        self.assertEqual(self.rendered(name).strip(), snapshot(name).strip())

    def test_ember(self):
        self.check("ember")

    def test_daybreak(self):
        self.check("daybreak")

    def test_nocturne(self):
        self.check("nocturne")


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.state = Sandbox(self).state().state
        self.env = render._environment(self.state, templates=True)

    def run_template(self, source: str, **context):
        return self.env.from_string(source).render(context)

    def test_rgb_gives_decimal_channels_and_refuses_anything_else(self):
        self.assertEqual(self.run_template("{{ c | rgb }}", c="#ff8000"), "255,128,0")
        for bad in ("ff8000", "#ff80zz", "#ff80", "#ff800000"):
            with self.assertRaises(jinja2.TemplateError, msg=bad):
                self.run_template("{{ c | rgb }}", c=bad)

    def test_hex_drops_every_hash(self):
        self.assertEqual(self.run_template("{{ c | hex }}", c="#a1b2c3"), "a1b2c3")

    def test_round_goes_away_from_zero_where_python_goes_to_even(self):
        self.assertEqual(self.run_template("{{ (5 / 2) | round | int }}"), "3")
        self.assertEqual(self.run_template("{{ (-5 / 2) | round | int }}"), "-3")
        self.assertEqual(self.run_template("{{ 4 | round }}"), "4")
        self.assertEqual(self.run_template("{{ 0.125 | round(2) }}"), "0.13")

    def test_the_startingwith_test(self):
        template = '{{ "a" if k is startingwith("ansi") else "b" }}'
        self.assertEqual(self.run_template(template, k="ansi3"), "a")
        self.assertEqual(self.run_template(template, k="base"), "b")

    def test_the_header_names_the_preset_and_the_stamp(self):
        self.assertEqual(
            self.run_template('{{ header("#") }}'),
            "# Generated by othala. Do not edit: run othala preset use <name>.\n"
            "# preset: Ember (ember), scheme: ember-dark\n"
            f"# written: {STAMP}",
        )

    def test_undefined_values_are_errors_and_nothing_is_escaped(self):
        with self.assertRaises(jinja2.UndefinedError):
            self.run_template("{{ c.nope }}", c={})
        with self.assertRaises(jinja2.UndefinedError):
            self.run_template("{{ missing }}")
        self.assertEqual(self.run_template("{{ x }}", x="<&>"), "<&>")

    def test_a_map_key_is_never_read_as_an_attribute(self):
        with self.assertRaises(jinja2.UndefinedError):
            self.run_template("{{ c.items }}", c={})
        self.assertEqual(self.run_template("{{ c.items }}", c={"items": "x"}), "x")

    def test_blocks_trim_their_newline_and_the_final_newline_stays(self):
        self.assertEqual(
            self.run_template("a\n  {% if 1 %}\nb\n  {% endif %}\nc\n"), "a\nb\nc\n"
        )

    def test_a_template_cannot_reach_python(self):
        with self.assertRaises(jinja2.TemplateError):
            self.run_template("{{ ''.__class__.__mro__ }}")


class AlphaTests(unittest.TestCase):
    def test_the_opacity_as_two_hex_digits(self):
        for opacity, want in ((0.86, "db"), (1.0, "ff"), (0, "00"), (0.5, "80")):
            state = {"shape": {"opacity": opacity}}
            self.assertEqual(resolve.alpha_hex(state), want, opacity)


class ResolveTests(unittest.TestCase):
    def test_the_state_has_a_preset_a_schema_and_no_layout(self):
        state = Sandbox(self).state().state
        self.assertEqual(state["schema"], 2)
        self.assertEqual(state["preset"], "ember")
        self.assertNotIn("layout", state)
        self.assertNotIn("theme", state)
        self.assertEqual(
            list(state),
            [
                "schema",
                "preset",
                "name",
                "scheme",
                "variant",
                "wallpaper",
                "colors",
                "shape",
                "fonts",
                "applied_at",
            ],
        )
        self.assertEqual(list(state["colors"]), list(resolve.ROLES))
        self.assertEqual(state["colors"]["primary"], "#f2824c")

    def test_the_file_is_pretty_json_with_the_floats_as_written(self):
        text = resolve.state_bytes(Sandbox(self).state().state).decode()
        self.assertTrue(text.endswith("}\n"))
        self.assertIn('"opacity": 0.86', text)
        self.assertEqual(json.loads(text)["fonts"]["size"], 12)

    def test_overrides_layout_is_dropped_with_one_warning(self):
        overrides = {"layout": {"bar": "top", "dock": True}, "shape": {"radius": 9}}
        resolved = Sandbox(self).state(overrides=overrides)
        warnings = [w for w in resolved.warnings if "layout" in w]
        self.assertEqual(len(warnings), 1, resolved.warnings)
        self.assertEqual(resolved.state["shape"]["radius"], 9)
        self.assertNotIn("layout", resolved.state)

    def test_colour_overrides_come_last_and_must_be_roles_in_hex(self):
        colors = Sandbox(self).state(overrides={"colors": {"primary": "#FF0066"}})
        self.assertEqual(colors.state["colors"]["primary"], "#FF0066")
        for bad, message in (
            ({"nope": "#000000"}, "nope is not a colour role"),
            (
                {"primary": "red", "base": 3},
                "resolved colours are not #rrggbb: primary, base",
            ),
        ):
            with self.assertRaises(ThemeError) as caught:
                Sandbox(self).state(overrides={"colors": bad})
            self.assertIn(message, str(caught.exception))
            self.assertEqual(
                outer(caught.exception),
                "preset ember resolved to invalid colours",
            )

    def test_overrides_pick_another_scheme_and_its_variant(self):
        state = Sandbox(self).state(overrides={"scheme": "daybreak-light"}).state
        self.assertEqual(
            (state["scheme"], state["variant"]), ("daybreak-light", "light")
        )

    def test_a_user_scheme_is_looked_up_before_the_repository(self):
        box = Sandbox(self)
        shipped = (FIXTURE / "schemes/ember-dark.json").read_text()
        box.put(
            box.home / ".config/othala/schemes/ember-dark.json",
            shipped.replace('"primary": "ember"', '"primary": "#010203"'),
        )
        self.assertEqual(box.state().state["colors"]["primary"], "#010203")

    def test_defaults_sit_under_the_preset(self):
        box = Sandbox(self, fixture=False)
        box.repo(
            "presets/defaults.json", '{"fonts":{"ui":"A","size":13},"shape":{"gap":4}}'
        )
        box.repo("presets/x/preset.json", '{"name":"X","fonts":{"ui":"B","mono":"M"}}')
        self.assertEqual(
            resolve.deep_merge(
                json.loads((box.root / "presets/defaults.json").read_text()),
                json.loads((box.root / "presets/x/preset.json").read_text()),
            ),
            {
                "name": "X",
                "fonts": {"ui": "B", "size": 13, "mono": "M"},
                "shape": {"gap": 4},
            },
            "the preset wins key by key, the defaults fill the rest",
        )
        # The preset is missing its scheme: defaults are merged before that is noticed.
        with self.assertRaisesRegex(ThemeError, "names no scheme"):
            resolve.resolve(box.paths, "x")

    def test_defaults_that_are_not_an_object_are_refused(self):
        box = Sandbox(self, fixture=False)
        box.repo("presets/defaults.json", "[]")
        box.repo("presets/x/preset.json", '{"name":"X"}')
        with self.assertRaisesRegex(ThemeError, "defaults.json is not a JSON object"):
            resolve.resolve(box.paths, "x")

    def test_unknown_presets_and_bad_shapes_say_what_is_wrong(self):
        box = Sandbox(self)
        with self.assertRaises(ThemeError) as caught:
            resolve.resolve(box.paths, "nosuchlook")
        self.assertEqual(str(caught.exception), "no preset named nosuchlook")
        self.assertEqual(caught.exception.hint, "try: othala preset list")
        with self.assertRaises(ThemeError):
            resolve.resolve(box.paths, "../etc")
        with self.assertRaisesRegex(
            ThemeError, "does not follow config repo SPECS.md §3.1"
        ):
            box.state(overrides={"nope": 1})
        with self.assertRaisesRegex(ThemeError, "unknown variant `weird`"):
            box.state(overrides={"wallpaper_mode": "weird"})
        with self.assertRaisesRegex(ThemeError, "missing shape or fonts"):
            box.state(overrides={"shape": None})
        with self.assertRaisesRegex(
            ThemeError, "invalid type: null.*missing shape or fonts"
        ):
            box.state(overrides={"shape": {"blur": None}})
        with self.assertRaisesRegex(ThemeError, "which is not in .*schemes"):
            box.state(overrides={"scheme": "nope"})

    def test_a_broken_scheme_names_the_file_and_the_fault(self):
        box = Sandbox(self)
        box.put(
            box.home / ".config/othala/schemes/mine.json",
            json.dumps({"palette": {"a": "red"}, "roles": {}}),
        )
        with self.assertRaises(ThemeError) as caught:
            box.state(overrides={"scheme": "mine"})
        self.assertIn("is invalid (config repo SPECS.md §3.2)", outer(caught.exception))
        self.assertIn("palette entries are not #rrggbb: a", str(caught.exception))

    def test_scheme_errors_name_what_is_wrong(self):
        roles = {r: "nope" for r in resolve.ROLES}
        for scheme, message in (
            (
                {"palette": {"a": "red", "b": "#12345"}},
                "palette entries are not #rrggbb: a, b",
            ),
            ({"roles": {"base": "#000000"}}, "missing role(s): surface, surface_alt, "),
            ({"roles": roles}, 'role base references unknown palette key "nope"'),
        ):
            with self.assertRaises(ThemeError) as caught:
                resolve.scheme_colors(scheme)
            self.assertTrue(str(caught.exception).startswith(message), message)

    def test_roles_resolve_through_the_palette_and_lowercase(self):
        roles = {r: "#AABBCC" for r in resolve.ROLES}
        roles["primary"] = "ink"
        colors = resolve.scheme_colors({"palette": {"ink": "#112233"}, "roles": roles})
        self.assertEqual((colors["base"], colors["primary"]), ("#aabbcc", "#112233"))
        self.assertEqual(list(colors), list(resolve.ROLES))

    def test_a_forced_wallpaper_replaces_the_presets_and_is_marked(self):
        box = Sandbox(self)
        picture = box.put(box.home / "pics/red.mine.png", "x")
        state = box.state(forced=str(picture)).state["wallpaper"]
        self.assertEqual(state["id"], "red.mine")
        self.assertEqual(state["path"], str(picture.resolve()))
        self.assertTrue(state["override"])
        with self.assertRaisesRegex(ThemeError, "no such wallpaper"):
            box.state(forced=str(box.home / "nope.png"))

    def test_the_presets_wallpaper_is_its_package_image_when_installed(self):
        box = Sandbox(self)
        warned = box.state()
        self.assertIsNone(warned.state["wallpaper"]["path"])
        self.assertEqual(len(warned.warnings), 1)
        self.assertIn(
            "wallpaper wallhaven-ml96zk is not installed under ~/.local/share/wallpapers",
            warned.warnings[0],
        )
        image = box.put(
            box.home
            / ".local/share/wallpapers/wallhaven-ml96zk/contents/images/6144x3456.png",
            "x",
        )
        found = box.state()
        self.assertEqual(found.state["wallpaper"]["path"], str(image))
        self.assertEqual(found.warnings, [])

    def test_a_wallpaper_missing_from_the_manifest_is_an_error(self):
        box = Sandbox(self)
        with self.assertRaisesRegex(
            ThemeError,
            "references wallpaper nope, which is not in assets/wallpapers.json",
        ):
            box.state(overrides={"wallpaper": "nope"})

    def test_applying_the_same_theme_keeps_the_stamp(self):
        box = Sandbox(self)
        previous = box.state().state
        again = box.state().state
        again["applied_at"] = "later"
        resolve.keep_stamp(again, previous)
        self.assertEqual(again["applied_at"], STAMP)
        changed = box.state(overrides={"shape": {"radius": 9}}).state
        changed["applied_at"] = "later"
        resolve.keep_stamp(changed, previous)
        self.assertEqual(changed["applied_at"], "later")
        resolve.keep_stamp(changed, None)

    def test_a_state_file_reads_back_with_the_defaults_a_old_one_lacks(self):
        box = Sandbox(self)
        state = box.state().state
        (box.home / ".local/state/othala").mkdir(parents=True)
        path = box.home / ".local/state/othala/theme.json"
        path.write_bytes(resolve.state_bytes(state))
        self.assertEqual(resolve.read_state(box.paths), state)
        del state["schema"], state["wallpaper"]["mode"], state["wallpaper"]["screens"]
        path.write_text(json.dumps(state))
        old = resolve.read_state(box.paths)
        assert old is not None
        assert old is not None
        self.assertEqual(
            (old["schema"], old["wallpaper"]["mode"], old["wallpaper"]["screens"]),
            (0, "duplicate", {}),
        )
        path.write_text("{")
        self.assertIsNone(resolve.read_state(box.paths))

    def test_local_toml_overrides_are_read_without_match_wallpaper(self):
        box = Sandbox(self)
        self.assertEqual(resolve.read_local(box.paths), {})
        box.local(
            'theme = "x"\n[overrides]\nmatch_wallpaper = true\nscheme = "a"\n[overrides.shape]\nradius = 3\n'
        )
        document = resolve.read_local(box.paths)
        self.assertEqual(
            resolve.local_overrides(document), {"scheme": "a", "shape": {"radius": 3}}
        )
        box.local("= not toml")
        with self.assertRaisesRegex(ThemeError, "could not read .*SPECS.md §9"):
            resolve.read_local(box.paths)


class EmitterTests(unittest.TestCase):
    def module(
        self, box: Sandbox, layer: str, name: str, emit: list[str], dirs: list[str]
    ):
        base = f"modules/{layer}/{name}"
        manifest = json.dumps({"label": "x", "description": "d", "emit": emit})
        box.repo(f"{base}/module.json", manifest)
        for d in dirs:
            box.repo(f"{base}/emit/{d}/emit.toml", "")

    def test_all_is_the_enabled_modules_find_is_every_module(self):
        box = Sandbox(self, fixture=False)
        self.module(box, "tools", "b", ["zed", "foot"], ["zed", "foot"])
        self.module(box, "tools", "a", ["bat"], ["bat"])
        self.module(box, "tools", "c", ["mpv"], ["mpv"])
        found = render.emitters(box.paths, ["a", "b"])
        self.assertEqual([e.name for e in found], ["bat", "foot", "zed"])
        self.assertEqual(box.emitter("mpv").module, "c")
        with self.assertRaises(ThemeError) as caught:
            box.emitter("nope")
        self.assertEqual(caught.exception.hint, "emitters: bat foot mpv zed")

    def test_an_emitter_in_two_modules_is_an_error(self):
        box = Sandbox(self, fixture=False)
        self.module(box, "tools", "a", ["x"], ["x"])
        self.module(box, "desktop", "b", ["x"], ["x"])
        with self.assertRaisesRegex(ThemeError, "emitter x.*module a.*module b"):
            render.emitters(box.paths)

    def test_a_manifest_and_its_emit_dir_must_agree(self):
        for emit, dirs in ((["x", "y"], ["x"]), (["x"], ["x", "y"]), (["y"], ["x"])):
            box = Sandbox(self, fixture=False)
            self.module(box, "tools", "a", emit, dirs)
            with self.assertRaisesRegex(ThemeError, "module a lists emitters"):
                render.emitters(box.paths)

    def test_a_spec_parses_and_typos_do_not(self):
        spec = render._parse_spec(
            '[[output]]\npath = "a"\ntemplate = "b"\nvars = { tool = "qt5ct" }\n\n'
            '[[reload]]\nhook = "signal"\nprocess = "waybar"\nsignal = "USR2"\n'
        )
        self.assertEqual(spec.output[0].vars["tool"], "qt5ct")
        self.assertEqual(
            spec.reload, (("signal", (("process", "waybar"), ("signal", "USR2"))),)
        )
        for bad in (
            '[[output]]\npath = "a"\ntemplate = "b"\neach = "x"\n',
            '[[output]]\npath = "a"\ntemplate = "b"\nmerge = "json"\n',
            '[[reload]]\nhook = "sh"\n',
            '[[output]]\npaht = "a"\n',
            '[[output]]\npath = "a"\n',
            '[[reload]]\nhook = "tmux"\nextra = 1\n',
        ):
            with self.assertRaises(ValueError, msg=bad):
                render._parse_spec(bad)
        merged = render._parse_spec(
            '[[output]]\npath = "a"\ntemplate = "b"\nmerge = "kconfig"\nfallback = "c"\n'
        )
        self.assertEqual(
            (merged.output[0].merge, merged.output[0].fallback), ("kconfig", "c")
        )

    def kde(self, box: Sandbox, spec: str, template: str = "") -> render.Emitter:
        base = "modules/desktop/kde"
        box.repo(
            f"{base}/module.json", '{"label":"x","description":"d","emit":["kde"]}'
        )
        box.repo(f"{base}/emit/kde/emit.toml", spec)
        box.repo(f"{base}/emit/kde/t.j2", template)
        return box.emitter("kde")

    def test_each_preset_makes_one_file_per_shipped_preset(self):
        box = Sandbox(self, fixture=False)
        for name in ("nord", "ember"):
            box.repo(f"presets/{name}/preset.json", "{}")
        box.repo("presets/not-one/README.md", "")
        emitter = self.kde(
            box,
            '[[output]]\npath = "{{ paths.home }}/{{ preset }}.desktop"\ntemplate = "t.j2"\neach = "preset"\n',
            "Exec=othala preset use {{ preset }}\n",
        )
        state = Sandbox(self).state().state
        files = render.render(box.paths, emitter, state).files
        self.assertEqual(
            [(w.loc.rel, w.content.decode()) for w in files],
            [
                ("ember.desktop", "Exec=othala preset use ember\n"),
                ("nord.desktop", "Exec=othala preset use nord\n"),
            ],
        )

    def test_outputs_stay_out_of_the_checkout_and_the_system(self):
        for path, message in (
            ("relative/x", "which is not an absolute path"),
            ("{{ paths.home }}/../x", "is outside every directory othala manages"),
            ("/tmp/elsewhere", "is outside every directory othala manages"),
            ("/etc/x", "inside the checkout or /etc"),
        ):
            box = Sandbox(self, fixture=False)
            emitter = self.kde(box, f'[[output]]\npath = "{path}"\ntemplate = "t.j2"\n')
            with self.assertRaisesRegex(ThemeError, message):
                render.render(box.paths, emitter, Sandbox(self).state().state)
        box = Sandbox(self, fixture=False)
        emitter = self.kde(
            box,
            '[[output]]\npath = "{{ paths.generated }}/../../../../r/x"\ntemplate = "t.j2"\n',
        )
        with self.assertRaises(ThemeError):
            render.render(box.paths, emitter, Sandbox(self).state().state)
        inside = self.kde(
            box, f'[[output]]\npath = "{box.root}/x"\ntemplate = "t.j2"\n'
        )
        with self.assertRaisesRegex(ThemeError, "inside the checkout"):
            render.render(box.paths, inside, Sandbox(self).state().state)

    def test_a_template_that_names_nothing_it_has_fails_loudly(self):
        box = Sandbox(self, fixture=False)
        state = Sandbox(self).state().state
        spec = '[[output]]\npath = "{{ paths.home }}/x"\ntemplate = "t.j2"\n'
        for template, message in (
            ("{{ c.nope }}", "render failed for"),
            ("{% if %}", "syntax error"),
        ):
            emitter = self.kde(box, spec, template)
            with self.assertRaisesRegex(ThemeError, message):
                render.render(box.paths, emitter, state)
        emitter = self.kde(
            box, '[[output]]\npath = "{{ nope }}/x"\ntemplate = "t.j2"\n'
        )
        with self.assertRaisesRegex(ThemeError, "output path"):
            render.render(box.paths, emitter, state)
        gone = self.kde(
            box, '[[output]]\npath = "{{ paths.home }}/x"\ntemplate = "gone.j2"\n'
        )
        with self.assertRaisesRegex(ThemeError, "gone.j2 is missing"):
            render.render(box.paths, gone, state)

    def test_an_input_is_read_and_cut_at_its_marker(self):
        box = Sandbox(self, fixture=False)
        box.repo("data/base.toml", "a = 1\nb = 2\n# mark\nc = 3\n")
        spec = (
            '[[input]]\nname = "base"\npath = "data/base.toml"\nuntil = "# mark"\n\n'
            '[[output]]\npath = "{{ paths.home }}/x"\ntemplate = "t.j2"\n'
        )
        emitter = self.kde(box, spec, "{{ input.base }}|")
        state = Sandbox(self).state().state
        self.assertEqual(
            render.render(box.paths, emitter, state).files[0].content,
            b"a = 1\nb = 2\n|",
        )
        box.repo("data/base.toml", "no marker here\n")
        with self.assertRaisesRegex(ThemeError, "has no '# mark' marker"):
            render.render(box.paths, emitter, state)
        for name in ("../x", "/x"):
            hostile = self.kde(box, spec.replace("data/base.toml", name))
            with self.assertRaises(ThemeError):
                render.render(box.paths, hostile, state)

    def test_the_plasma_hook_gets_the_package_or_the_image(self):
        box = Sandbox(self)
        state = box.state().state
        directory = box.home / ".local/share/wallpapers"
        image = directory / "w-a/contents/images/6144x3456.png"
        cases = (
            (str(image), str(directory / "w-a")),
            ("/pics/mine.png", "/pics/mine.png"),
            (None, ""),
            (
                str(directory / "w-a/contents/images"),
                str(directory / "w-a/contents/images"),
            ),
        )
        for path, want in cases:
            state["wallpaper"]["path"] = path
            self.assertEqual(render.plasma_wallpaper(box.paths, state), want, path)

    def test_hooks_carry_the_values_they_need(self):
        box = fixture_home(self)
        state = box.state("daybreak").state
        hooks = render.render(box.paths, box.emitter("tmux"), state).hooks
        self.assertEqual(hooks[0].kind, "tmux")
        self.assertEqual(
            hooks[0].get("conf"),
            str(box.home / ".local/state/othala/generated/tmux.conf"),
        )
        spec = ("gsettings", ())
        self.assertEqual(
            render._hook(box.paths, spec, state, None).args,
            (
                ("color_scheme", "prefer-light"),
                ("icon_theme", "Papirus-Light"),
                ("font", f"{state['fonts']['ui']} {state['fonts']['size']}"),
            ),
        )
        with self.assertRaisesRegex(ThemeError, "tmux hook sources an output"):
            render._hook(box.paths, ("tmux", ()), state, None)

    def test_librewolf_profiles_that_exist_get_a_file_each(self):
        box = fixture_home(self)
        box.put(
            box.home / ".librewolf/profiles.ini",
            "[Profile1]\nPath=gone.default\n[Profile0]\nPath=othala.default\n"
            f"[Profile2]\nIsRelative=0\nPath={box.home}/.librewolf/othala.default\n"
            "[Profile3]\nIsRelative=0\nPath=/tmp/elsewhere\n",
        )
        files = render.render(
            box.paths, box.emitter("librewolf"), box.state().state
        ).files
        self.assertEqual(
            [w.path for w in files],
            [str(box.home / ".librewolf/othala.default/chrome/userChrome.css")] * 2,
        )
        (box.home / ".librewolf/profiles.ini").unlink()
        self.assertEqual(
            render.render(box.paths, box.emitter("librewolf"), box.state().state).files,
            [],
        )


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox(self, fixture=False)
        base = "modules/desktop/kde"
        self.box.repo(
            f"{base}/module.json", '{"label":"x","description":"d","emit":["kde"]}'
        )
        self.box.repo(
            f"{base}/emit/kde/emit.toml",
            '[[output]]\npath = "{{ paths.home }}/.config/kdeglobals"\ntemplate = "k.j2"\nmerge = "kconfig"\n',
        )
        self.box.repo(
            f"{base}/emit/kde/k.j2", "[General]\nColorScheme=Othala-{{ variant }}\n"
        )
        self.target = self.box.home / ".config/kdeglobals"
        self.state = Sandbox(self).state().state

    def written(self):
        return render.render(self.box.paths, self.box.emitter("kde"), self.state).files[
            0
        ]

    def test_a_merged_output_sets_its_keys_keeps_the_others_and_a_second_apply_changes_nothing(
        self,
    ):
        self.box.put(
            self.target,
            "[General]\nColorScheme=Old\nMine = 1\n\n[KDE]\nWidgetStyle=Breeze\n",
        )
        self.target.chmod(0o600)
        first = self.written()
        want = "[General]\nColorScheme=Othala-dark\nMine = 1\n\n[KDE]\nWidgetStyle=Breeze\n"
        self.assertEqual(first.content.decode(), want)
        self.assertEqual(first.mode, 0o600, "the file's own mode stays")
        self.target.write_text(want)
        self.assertEqual(self.written().content.decode(), want)

    def test_a_missing_target_is_built_from_the_fragment_with_the_default_mode(self):
        written = self.written()
        self.assertEqual(written.content, b"[General]\nColorScheme=Othala-dark\n")
        self.assertEqual(written.mode, 0o644)

    def test_a_key_kept_in_local_toml_is_left_alone(self):
        self.box.put(self.target, "[General]\nColorScheme=Mine\n")
        self.box.local(
            '[merge.keep]\n".config/kdeglobals" = ["[General] ColorScheme"]\n'
        )
        self.assertEqual(self.written().content, b"[General]\nColorScheme=Mine\n")

    def test_a_link_is_refused_and_so_is_a_directory(self):
        self.target.parent.mkdir(parents=True)
        os.symlink("/nowhere", self.target)
        with self.assertRaisesRegex(ThemeError, "is a link"):
            self.written()
        self.target.unlink()
        self.target.mkdir()
        with self.assertRaisesRegex(ThemeError, "is not a file"):
            self.written()


class FallbackTests(unittest.TestCase):
    SPEC = (
        '[[output]]\npath = "{{ paths.generated }}/foot.ini"\ntemplate = "t"\n'
        'fallback = "plain.ini"\n\n[[reload]]\nhook = "bat-cache"\n\n'
        '[[reload]]\nhook = "gsettings"\n\n[[reload]]\nhook = "tmux"\n'
    )

    def make(self, spec=SPEC):
        box = Sandbox(self, fixture=False)
        base = "modules/tools/foot"
        box.repo(
            f"{base}/module.json", '{"label":"x","description":"d","emit":["foot"]}'
        )
        box.repo(f"{base}/emit/foot/emit.toml", spec)
        box.repo(f"{base}/emit/foot/plain.ini", "plain\n")
        return box

    def test_a_fallback_is_planned_only_where_the_output_is_missing(self):
        box = self.make()
        emitter = box.emitter("foot")
        planned = render.fallbacks(box.paths, emitter)
        self.assertEqual([w.content for w in planned.files], [b"plain\n"])
        self.assertEqual(
            [h.kind for h in planned.hooks],
            ["bat-cache", "tmux"],
            "gsettings waits for a theme",
        )
        out = box.home / ".local/state/othala/generated/foot.ini"
        box.put(out, "rendered\n")
        again = render.fallbacks(box.paths, emitter)
        self.assertEqual((again.files, again.hooks), ([], []))
        out.unlink()
        os.symlink("/nowhere", out)
        self.assertEqual(
            render.fallbacks(box.paths, emitter).files, [], "a dangling link is there"
        )

    def test_a_missing_fallback_file_is_refused_at_load(self):
        box = self.make(self.SPEC.replace("plain.ini", "nope.ini"))
        with self.assertRaisesRegex(ThemeError, "fallback nope.ini"):
            box.emitter("foot")

    def test_a_fallback_path_cannot_read_the_theme(self):
        box = self.make(
            self.SPEC.replace(
                "{{ paths.generated }}", "{{ paths.generated }}/{{ variant }}"
            )
        )
        with self.assertRaisesRegex(ThemeError, "output path"):
            render.fallbacks(box.paths, box.emitter("foot"))

    def test_the_real_payload_has_a_fallback_for_every_one_it_names(self):
        box = fixture_home(self)
        self.assertEqual(render.fallbacks(box.paths, box.emitter("foot")).files, [])


class CatalogueTests(unittest.TestCase):
    def build(self, box: Sandbox, overrides=None) -> dict:
        index = catalogue.build(box.paths, overrides or {}, generated_at=STAMP)
        self.assertEqual(index.loc.wire(), {"root": "state", "rel": "themes.json"})
        return json.loads(index.content)

    def test_the_fixture_is_listed_whole(self):
        box = Sandbox(self)
        doc = self.build(box)
        self.assertEqual(doc["schema"], 2)
        self.assertEqual(doc["generated_at"], STAMP)
        self.assertEqual(
            list(doc),
            [
                "schema",
                "generated_at",
                "presets",
                "schemes",
                "wallpapers",
                "broken",
                "overrides",
            ],
        )
        self.assertEqual(
            [p["preset"] for p in doc["presets"]], ["daybreak", "ember", "nocturne"]
        )
        first = doc["presets"][0]
        self.assertNotIn("schema", first)
        self.assertNotIn("applied_at", first)
        self.assertEqual(first["shipped"], True)
        self.assertNotIn("thumb", first["wallpaper"])
        self.assertEqual(
            [s["scheme"] for s in doc["schemes"]],
            ["daybreak-light", "ember-dark", "nocturne-dark"],
        )
        self.assertEqual(doc["schemes"][1]["palette"]["ember"], "#f2824c")
        self.assertEqual(
            (doc["wallpapers"], doc["broken"], doc["overrides"]), ([], [], {})
        )
        self.assertNotIn("themes", doc)

    def test_a_broken_shipped_preset_is_listed_and_costs_nothing(self):
        box = Sandbox(self, fixture=False)
        for rel in ("presets", "schemes", "assets"):
            (box.root / rel).mkdir()
        box.repo("assets/wallpapers.json", "{}")
        box.repo(
            "schemes/ember-dark.json", (FIXTURE / "schemes/ember-dark.json").read_text()
        )
        box.repo(
            "presets/good/preset.json",
            (FIXTURE / "presets/ember/preset.json")
            .read_text()
            .replace('"wallpaper": "wallhaven-ml96zk",', ""),
        )
        box.repo("presets/bad/preset.json", '{"scheme": "ember-dark", "shape": 1}')
        doc = self.build(box)
        self.assertEqual([p["preset"] for p in doc["presets"]], ["good"])
        (bad,) = doc["broken"]
        self.assertEqual((bad["preset"], bad["shipped"]), ("bad", True))
        self.assertIn("is missing shape or fonts fields", bad["error"].split(": ")[-1])
        self.assertNotIn(
            "missing shape or fonts fields (config repo SPECS.md §3.1)", ""
        )

    def test_user_presets_and_schemes_are_listed_as_they_would_apply(self):
        box = Sandbox(self)
        box.put(
            box.home / ".config/othala/presets/mine.toml",
            'preset = "ember"\nwallpaper = "/gone/pic.png"\n\n[overrides.shape]\nradius = 3\n',
        )
        box.put(box.home / ".config/othala/presets/lost.toml", 'preset = "nosuch"\n')
        shipped = (FIXTURE / "schemes/ember-dark.json").read_text()
        box.put(box.home / ".config/othala/schemes/ember-dark.json", shipped)
        doc = self.build(box, {"fonts": {"size": 15}})
        mine = next(p for p in doc["presets"] if p.get("shipped") is False)
        self.assertEqual(mine["preset"], "mine")
        self.assertEqual(mine["shape"]["radius"], 3)
        self.assertEqual(
            list(mine)[:2],
            ["preset", "name"],
            "the base's name moves to `preset`, in place",
        )
        self.assertFalse(
            mine["wallpaper"]["override"],
            "the picture is gone: the base's own stands in",
        )
        self.assertEqual(
            [(b["preset"], b["shipped"]) for b in doc["broken"]], [("lost", False)]
        )
        self.assertEqual(doc["broken"][0]["error"], "no preset named nosuch")
        self.assertTrue(
            next(s for s in doc["schemes"] if s["scheme"] == "ember-dark")["user"]
        )
        self.assertEqual(doc["overrides"], {"fonts": {"size": 15}})
        shipped = [p for p in doc["presets"] if p["shipped"]]
        self.assertTrue(all(p["fonts"]["size"] == 15 for p in shipped))

    def test_a_wallpaper_on_this_machine_is_listed(self):
        box = Sandbox(self)
        image = box.put(
            box.home
            / ".local/share/wallpapers/wallhaven-ml96zk/contents/images/1x1.png",
            "x",
        )
        (wallpaper,) = self.build(box)["wallpapers"]
        self.assertEqual(
            (wallpaper["id"], wallpaper["path"]), ("wallhaven-ml96zk", str(image))
        )
        self.assertEqual(wallpaper["themes"], ["ember"])
        self.assertEqual(wallpaper["attribution"], "wallhaven.cc/w/ml96zk")
        self.assertEqual(wallpaper["colors"], [])
        self.assertEqual(wallpaper["color_names"], [])

    def test_the_catalogue_is_stale_until_it_is_newer_than_what_it_derives_from(self):
        box = Sandbox(self, fixture=False)
        for rel in ("presets", "schemes", "assets"):
            (box.root / rel).mkdir()
        wallpapers = box.repo("assets/wallpapers.json", "{}")
        self.assertTrue(catalogue.stale(box.paths), "none yet")
        out = box.put(box.home / ".local/state/othala/themes.json", "{}")
        base = out.stat().st_mtime_ns
        for path in (wallpapers, box.root / "presets", box.root / "schemes"):
            os.utime(path, ns=(base - 10**9, base - 10**9))
        self.assertFalse(catalogue.stale(box.paths))
        local = box.put(box.home / ".config/othala/local.toml", "")
        os.utime(local, ns=(base + 10**9, base + 10**9))
        self.assertTrue(catalogue.stale(box.paths))
        local.unlink()
        self.assertFalse(catalogue.stale(box.paths))
        deep = box.repo("presets/x/preset.json", "{}")
        os.utime(deep, ns=(base + 10**9, base + 10**9))
        self.assertTrue(catalogue.stale(box.paths), "a file below a source counts")


if __name__ == "__main__":
    unittest.main()
