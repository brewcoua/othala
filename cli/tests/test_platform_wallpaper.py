"""Standalone wallpaper commands; network replies are served from memory."""

import hashlib
import io
import json
import os
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from _twin import Machine, Side, Twins, needs_twin
from PIL import Image

from othala import _net, cmd_wallpaper, txn
from othala._txn_op import TxnError
from othala.cmd_txn import Options, forward_logs
from othala.paths import Paths

_MANIFEST = "assets/wallpapers.json"
_STATE = ".local/state/othala"
_PACKAGES = ".local/share/wallpapers"
_CACHE = ".cache/othala/thumbs"
_DIRECT = "https://example.test/Red-Bird.PNG"
_WALLHAVEN = "https://wallhaven.cc/api/v1/w/abc123"
_IMAGE = "https://w.wallhaven.cc/full/ab/wallpaper-abc123.png"


def png() -> bytes:
    stream = io.BytesIO()
    Image.new("RGB", (8, 4), "#ff0000").save(stream, format="PNG")
    return stream.getvalue()


def manifest(files: dict) -> Machine:
    return Machine(files={f"repo/{_MANIFEST}": json.dumps(files)})


def meta(**fields: object) -> dict[str, object]:
    return {"source_url": _DIRECT, "sha256": "00", "bytes": 3, **fields}


class WallpaperOps(unittest.TestCase):
    def setUp(self):
        self.side = Side(self, [], manifest({"wallhaven-abc123": meta(tags=["old"])}))
        self.enterContext(patch.dict("os.environ", self.side.env, clear=True))
        self.paths = Paths.from_env()
        self.output = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.logs = []
        self.options = Options(
            False, True, True, "never", lambda *v, **_: self.logs.append(v)
        )
        self.enterContext(forward_logs(self.options.log))
        self.replies = {}
        self.opened = self.enterContext(
            patch.object(
                _net, "_open", side_effect=lambda url, _: io.BytesIO(self.replies[url])
            )
        )
        self.store = txn.JournalStore(self.paths.state)

    def catalogue(self):
        return json.loads((Path(self.paths.state) / "themes.json").read_text())

    def test_add_wallhaven_installs_package_rebuilds_catalogue_and_can_be_undone(self):
        self.replies[_WALLHAVEN] = json.dumps(
            {
                "data": {
                    "path": _IMAGE,
                    "tags": [{"name": "Red Leaves"}, {"name": "Night"}],
                },
            }
        ).encode()
        data = self.replies[_IMAGE] = png()
        command = "othala wallpaper add https://whvn.cc/abc123 --id autumn"
        self.assertEqual(
            cmd_wallpaper.add(
                self.paths,
                "https://www.whvn.cc/abc123?from=search",
                "autumn",
                command,
                self.options,
            ),
            0,
        )
        self.assertEqual(
            [call.args for call in self.opened.call_args_list],
            [(_WALLHAVEN, 30), (_IMAGE, 120)],
        )
        stored = json.loads((self.side.repo / _MANIFEST).read_text())
        self.assertEqual(list(stored), ["autumn", "wallhaven-abc123"])
        self.assertEqual(
            stored["autumn"],
            {
                "source_url": _IMAGE,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "themes": [],
                "attribution": "wallhaven.cc/w/abc123",
                "tags": ["red leaves", "night"],
            },
        )
        package = self.side.home / _PACKAGES / "autumn"
        image = package / "contents/images/8x4.png"
        self.assertEqual(image.read_bytes(), data)
        self.assertEqual(
            json.loads((package / "metadata.json").read_text())["KPlugin"]["Name"],
            "Red Leaves, Night",
        )
        (row,) = self.catalogue()["wallpapers"]
        self.assertEqual((row["path"], row["color_names"]), (str(image), ["red"]))
        self.assertNotIn("thumb", row)
        self.assertFalse((self.side.home / _CACHE).exists())
        journals = {j["scope"]: j for j in self.store.all()}
        self.assertEqual(
            [e["op"]["op"] for e in journals["wallpaper"]["entries"]],
            ["write_file"] * 3,
        )
        txn.rollback(self.paths, journals["theme"]["id"])
        txn.rollback(self.paths, journals["wallpaper"]["id"])
        self.assertFalse(package.exists())
        self.assertEqual(
            list(json.loads((self.side.repo / _MANIFEST).read_text())),
            ["wallhaven-abc123"],
        )

    def test_add_rejects_truncated_image_before_any_write(self):
        self.replies[_DIRECT] = png()[:45]
        before = (self.side.repo / _MANIFEST).read_bytes()
        with self.assertRaisesRegex(TxnError, "is not an image othala can read"):
            cmd_wallpaper.add(
                self.paths, _DIRECT, None, "othala wallpaper add", self.options
            )
        self.assertEqual((self.side.repo / _MANIFEST).read_bytes(), before)
        self.assertEqual(self.store.all(), [])
        self.assertFalse((self.side.home / _PACKAGES).exists())

    def test_tag_refreshes_changed_tags_and_preserves_cache(self):
        absent = "https://wallhaven.cc/api/v1/w/absent"
        document = {
            "wallhaven-abc123": meta(tags=["old"]),
            "wallhaven-absent": meta(tags=["keep"]),
            "direct": meta(),
        }
        self.side.put(f"repo/{_MANIFEST}", json.dumps(document))
        cached = self.side.put(f"home/{_CACHE}/wallhaven-abc123.png", "sentinel")
        self.replies[_WALLHAVEN] = (
            b'{"data":{"path":"https://example.test/current.png","tags":[{"name":"Forest"}]}}'
        )
        # A provider failure warns and leaves the corresponding entry intact.
        self.opened.side_effect = lambda url, _: (
            io.BytesIO(self.replies[url]) if url != absent else _fail_network()
        )
        ids = ["wallhaven-abc123", "wallhaven-absent", "direct"]
        command = "othala wallpaper tag"
        self.assertEqual(cmd_wallpaper.tag(self.paths, ids, command, self.options), 0)
        stored = json.loads((self.side.repo / _MANIFEST).read_text())
        self.assertEqual(stored["wallhaven-abc123"]["tags"], ["forest"])
        self.assertEqual(stored["wallhaven-abc123"]["source_url"], _DIRECT)
        self.assertEqual(stored["wallhaven-absent"]["tags"], ["keep"])
        self.assertTrue(
            any(
                entry[0] == "warn" and "not from wallhaven" in entry[1]
                for entry in self.logs
            )
        )
        self.assertEqual(cached.read_text(), "sentinel")
        count = len(self.store.all())
        self.assertEqual(cmd_wallpaper.tag(self.paths, ids, command, self.options), 0)
        self.assertEqual(len(self.store.all()), count)

    def test_stale_list_rebuilds_without_touching_thumb_and_dry_run_reads_old(self):
        path = f"{self.side.home}/{_PACKAGES}/wallhaven-abc123/contents/images/8x4.png"
        cached = self.side.put(f"home/{_CACHE}/wallhaven-abc123.png", "sentinel")
        self.side.put(
            f"home/{_STATE}/themes.json",
            json.dumps(
                {
                    "wallpapers": [
                        {
                            "id": "wallhaven-abc123",
                            "path": path,
                            "color_names": ["blue"],
                            "colors": ["#0000ff"],
                            "thumb": str(cached),
                        },
                    ]
                }
            ),
        )
        self.side.put(
            f"home/{_PACKAGES}/wallhaven-abc123/contents/images/8x4.png", ""
        ).write_bytes(png())
        command = "othala wallpaper list"
        dry = replace(self.options, dry_run=True)
        self.assertEqual(
            cmd_wallpaper.listing(self.paths, ["blu"], command, dry, as_json=True), 0
        )
        (row,) = json.loads(self.output.getvalue())
        self.assertEqual(row["colors"], ["#0000ff"])
        self.assertNotIn("thumb", row)
        self.output.seek(0)
        self.output.truncate()
        self.assertEqual(
            cmd_wallpaper.listing(
                self.paths, ["RED"], command, self.options, as_json=True
            ),
            0,
        )
        (row,) = json.loads(self.output.getvalue())
        self.assertEqual(row["color_names"], ["red"])
        self.assertEqual(cached.read_text(), "sentinel")
        self.opened.assert_not_called()

    def test_rm_refuses_current_wallpaper_and_preserves_manifest(self):
        command = "othala wallpaper rm wallhaven-abc123"
        active = {"wallpaper": {"id": "wallhaven-abc123"}}
        with (
            patch.object(cmd_wallpaper.resolve, "read_state", return_value=active),
            self.assertRaisesRegex(TxnError, "is the current wallpaper"),
        ):
            cmd_wallpaper.rm(self.paths, ["wallhaven-abc123"], command, self.options)
        self.assertEqual(self.store.all(), [])
        self.opened.assert_not_called()

    def test_rm_leaves_legacy_thumbnail_and_rollback_restores_package(self):
        entry = f"{_PACKAGES}/wallhaven-abc123"
        image = self.side.put(f"home/{entry}/contents/images/8x4.png", "")
        image.write_bytes(png())
        metadata = self.side.put(f"home/{entry}/metadata.json", "{}")
        cached = self.side.put(f"home/{_CACHE}/wallhaven-abc123.png", "sentinel")
        before = (self.side.repo / _MANIFEST).read_bytes()
        command = "othala wallpaper rm wallhaven-abc123"
        self.assertEqual(
            cmd_wallpaper.rm(self.paths, ["wallhaven-abc123"], command, self.options), 0
        )
        self.assertEqual(self.catalogue()["wallpapers"], [])
        self.assertFalse((self.side.home / entry).exists())
        self.assertEqual(cached.read_text(), "sentinel")
        journals = {j["scope"]: j for j in self.store.all()}
        txn.rollback(self.paths, journals["theme"]["id"])
        txn.rollback(self.paths, journals["wallpaper"]["id"])
        self.assertEqual(image.read_bytes(), png())
        self.assertEqual(metadata.read_text(), "{}")
        self.assertEqual((self.side.repo / _MANIFEST).read_bytes(), before)
        self.opened.assert_not_called()


def _fail_network() -> io.BytesIO:
    raise _net.NetError("fixture has no response")


@needs_twin
class WallpaperParity(unittest.TestCase):
    def test_list_output_prefixes_no_matches_and_legacy_json(self):
        twins = Twins(self)
        for side in twins.sides:
            index = side.put(
                f"home/{_STATE}/themes.json",
                json.dumps(
                    {
                        "wallpapers": [
                            {
                                "id": "wallhaven-abc",
                                "path": "/red.png",
                                "tags": ["Night sky"],
                                "colors": ["#ff0000"],
                                "color_names": ["red"],
                                "thumb": "/legacy.png",
                            },
                            {
                                "id": "other",
                                "path": "/blue.png",
                                "tags": ["colored stars"],
                                "color_names": ["blue"],
                            },
                        ]
                    }
                ),
            )
            os.utime(index, (1, 1))  # Dry runs read the stored rows even when stale.
        for words, code in ((["Night", "Re"], 0), (["red", "stars"], 1), ([], 0)):
            args = ("--dry-run", "wallpaper", "list", *words)
            rust = twins.rust.run(*args, code=code)
            py = twins.python.platform(
                "cmd_wallpaper",
                "cmd_wallpaper.listing(paths, args[3:], command, options, as_json=False)",
                *args,
                code=code,
            )
            self.assertEqual((rust.stdout, rust.stderr), (py.stdout, py.stderr))
        args = ("--dry-run", "wallpaper", "list", "--json", "wallhav")
        rust = twins.rust.run(*args)
        py = twins.python.platform(
            "cmd_wallpaper",
            "cmd_wallpaper.listing(paths, args[4:], command, options, as_json=True)",
            *args,
        )
        rows = json.loads(rust.stdout)
        rows[0].pop("thumb")
        self.assertEqual(json.loads(py.stdout), rows)

    def test_add_direct_dry_run_and_tag_direct_without_network(self):
        twins = Twins(self, manifest({"direct": meta()}))
        for entry, args in (
            (
                "cmd_wallpaper.add(paths, args[-1], None, command, options)",
                ("--dry-run", "wallpaper", "add", _DIRECT),
            ),
            (
                "cmd_wallpaper.tag(paths, args[2:], command, options)",
                ("wallpaper", "tag", "direct"),
            ),
        ):
            rust = twins.rust.run(*args)
            py = twins.python.platform("cmd_wallpaper", entry, *args)
            self.assertEqual(
                (rust.stdout, rust.stderr, rust.calls), (py.stdout, py.stderr, py.calls)
            )
            self.assertEqual(twins.rust.tree(), twins.python.tree())

    def test_rm_installed_package_and_refuses_preset_reference(self):
        twins = Twins(
            self, manifest({"used": meta(themes=["dusk"]), "spare": meta(tags=["old"])})
        )
        for side in twins.sides:
            side.put(f"home/{_PACKAGES}/spare/metadata.json", "{}")
            side.put(f"home/{_PACKAGES}/spare/contents/images/1x1.png", "x")
        entry = "cmd_wallpaper.rm(paths, args[2:], command, options)"
        for id_, code in (("used", 1), ("spare", 0)):
            args = ("wallpaper", "rm", id_)
            rust = twins.rust.run(*args, code=code)
            py = twins.python.platform("cmd_wallpaper", entry, *args, code=code)
            self.assertEqual((rust.stdout, rust.calls), (py.stdout, py.calls))
            if code:
                self.assertEqual(rust.stderr, py.stderr)
        for side in twins.sides:
            self.assertFalse((side.home / _PACKAGES / "spare").exists())
            self.assertEqual(
                list(json.loads((side.repo / _MANIFEST).read_text())), ["used"]
            )
            self.assertEqual(
                json.loads((side.home / _STATE / "themes.json").read_text())[
                    "wallpapers"
                ],
                [],
            )
        self.assertEqual(
            (twins.rust.repo / _MANIFEST).read_bytes(),
            (twins.python.repo / _MANIFEST).read_bytes(),
        )
