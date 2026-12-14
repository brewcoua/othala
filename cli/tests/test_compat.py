import tempfile
import unittest
from pathlib import Path

from othala.compat import CompatError, VersionRequirement, check_manifest, read, require
from othala.paths import Paths


class ManifestTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory, "config")
        self.paths = Paths.from_env({"HOME": directory, "OTHALA_ROOT": str(self.root)})
        self.manifest = self.root / "othala.toml"
        self.root.mkdir()

    def test_missing_manifest_is_accepted_but_missing_checkout_is_not(self):
        self.assertIsNone(read(self.paths))
        require(self.paths)
        self.root.rmdir()
        with self.assertRaisesRegex(CompatError, r"opening .*config: .*os error 2"):
            require(self.paths)

    def test_schema_and_version_mismatches_point_to_the_side_to_update(self):
        for cli, schema, message, hint in [
            (">=0.23.0", 11, None, None),
            (
                " >= 0.23.0+build , < 1 ",
                12,
                "the config checkout needs othala >=0.23.0, <1; this is 0.24.0",
                "run othala self update",
            ),
            (
                "999",
                7,
                "the config checkout needs othala ^999; this is 0.24.0",
                "run othala self update",
            ),
            (
                "x",
                7,
                "the config checkout is at schema 7, and othala 0.24.0 reads schema 11",
                "run othala repo pull",
            ),
        ]:
            with self.subTest(cli=cli, schema=schema):
                self.manifest.write_text(f'cli = "{cli}"\nschema = {schema}\n')
                manifest = read(self.paths)
                assert manifest is not None
                mismatch = check_manifest(manifest)
                if message is None:
                    self.assertIsNone(mismatch)
                    require(self.paths)
                else:
                    assert mismatch is not None
                    self.assertEqual(str(mismatch), message)
                    self.assertEqual(mismatch.hint, hint)
                    with self.assertRaises(CompatError) as error:
                        require(self.paths)
                    self.assertEqual(str(error.exception), message)
                    self.assertEqual(error.exception.hint, hint)

    def test_manifest_fields_are_strict(self):
        for text, reason in [
            ("cli = [\n", "Invalid value"),
            ("schema = 8\n", "missing field `cli`"),
            ('cli = "*"\n', "missing field `schema`"),
            ('cli = "*"\nschema = 8\nother = 0\n', "unknown field `other`"),
            ("cli = 3\nschema = 8\n", "expected a semver requirement string"),
            ('cli = "v0.23.0"\nschema = 8\n', "invalid semver requirement"),
            ('cli = "*"\nschema = true\n', "expected u32"),
            ('cli = "*"\nschema = 8.0\n', "expected u32"),
            ('cli = "*"\nschema = -1\n', "expected u32"),
            ('cli = "*"\nschema = 4294967296\n', "expected u32"),
        ]:
            with self.subTest(text=text):
                self.manifest.write_text(text)
                with self.assertRaises(CompatError) as error:
                    require(self.paths)
                self.assertTrue(
                    str(error.exception).startswith("reading ~/config/othala.toml:")
                )
                self.assertIn(reason, str(error.exception))
                self.assertIsNone(error.exception.hint)

    def test_utf8_bom_is_accepted_and_bad_utf8_is_reported(self):
        self.manifest.write_bytes(b'\xef\xbb\xbfcli = "*"\nschema = 11\n')
        require(self.paths)
        self.manifest.write_bytes(b"\xff")
        with self.assertRaises(CompatError) as error:
            require(self.paths)
        self.assertEqual(
            str(error.exception),
            f"decoding UTF-8 in {self.manifest}: invalid utf-8 sequence of 1 bytes from index 0",
        )

    def test_manifest_symlinks_are_confined_to_the_checkout(self):
        content = 'cli = "*"\nschema = 11\n'
        target = self.root / "subdir" / "manifest.toml"
        target.parent.mkdir()
        target.write_text(content)
        self.manifest.symlink_to("subdir/manifest.toml")
        require(self.paths)
        self.manifest.unlink()
        self.manifest.symlink_to("missing.toml")
        self.assertIsNone(read(self.paths))
        self.manifest.unlink()
        (self.root.parent / "manifest.toml").write_text(content)
        for link in (target, "subdir/./../../manifest.toml"):
            with self.subTest(link=link):
                self.manifest.symlink_to(link)
                with self.assertRaisesRegex(
                    CompatError, "a path led outside of the filesystem"
                ):
                    require(self.paths)
                self.manifest.unlink()


class VersionRequirementTests(unittest.TestCase):
    def test_matches_rust_comparators(self):
        for text, normalized, version, matches in [
            ("0.23.0", "^0.23.0", "0.23.9", True),
            ("^0.23", "^0.23", "0.24.0", False),
            ("^0.0.3", "^0.0.3", "0.0.4", False),
            ("~1.2.3", "~1.2.3", "1.3.0", False),
            ("1.X.x", "1.*", "1.9.0", True),
            (">1.X", ">1", "1.9.0", False),
            ("<=1.2", "<=1.2", "1.2.100", True),
            ("=1.2", "=1.2", "1.2.42", True),
            (" >= 1.2.3+01 , < 2 ", ">=1.2.3, <2", "1.9.0+b", True),
            (" >= 1.2.3+01 , < 2 ", ">=1.2.3, <2", "2.0.0", False),
            ("X", "*", "1.2.3-rc.1", False),
            (">=1.2.3-rc.2", ">=1.2.3-rc.2", "1.2.3-rc.10", True),
            (">=1.2.3-rc.2", ">=1.2.3-rc.2", "1.2.4-rc.10", False),
            ("^1, >=1.2.3-beta", "^1, >=1.2.3-beta", "1.2.3-beta.1", True),
        ]:
            with self.subTest(requirement=text, version=version):
                requirement = VersionRequirement.parse(text)
                self.assertEqual(str(requirement), normalized)
                self.assertEqual(requirement.matches(version), matches)

    def test_rejects_syntax_outside_rust_requirements(self):
        for text in [
            "",
            "1 || 2",
            "1.2.3 2.0.0",
            "v1.2.3",
            "01",
            "\t>=1",
            ">=\t1",
            ">=*",
            "*, <1",
            "1.*.3",
            "1.2-alpha",
            "1.2.3-01",
            "1.2.3+",
            "18446744073709551616",
            "1,",
            ",".join(["1"] * 33),
        ]:
            with self.subTest(requirement=text), self.assertRaises(ValueError):
                VersionRequirement.parse(text)
        self.assertTrue(VersionRequirement.parse(",".join(["1"] * 32)).matches("1.0.0"))
