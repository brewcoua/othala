"""Standalone wallpaper commands; network replies are served from memory."""

import hashlib
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from _twin import Machine, Side, Twins, needs_twin

from othala.commands import wallpaper as cmd_wallpaper
from othala.context import Options
from othala.paths import PathError, Paths
from othala.sysio import net as _net
from othala.txn import engine as txn
from othala.txn.op import TxnError
from othala.ui.caps import PLAIN, Caps
from othala.ui.log import forward_logs

_MANIFEST = "assets/wallpapers.json"
_STATE = ".local/state/othala"
_PACKAGES = ".local/share/wallpapers"
_CACHE = ".cache/othala/thumbs"
_DIRECT = "https://example.test/Red-Bird.PNG"
_WALLHAVEN = "https://wallhaven.cc/api/v1/w/abc123"
_IMAGE = "https://w.wallhaven.cc/full/ab/wallpaper-abc123.png"


def png() -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"
        + (8).to_bytes(4)
        + (4).to_bytes(4)
        + b"\x08\x02\0\0\0"
    )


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
            False, True, True, PLAIN, lambda *v, **_: self.logs.append(v)
        )
        self.enterContext(forward_logs(self.options.log))
        self.replies = {}
        self.opened = self.enterContext(
            patch.object(
                _net, "_open", side_effect=lambda url, _: io.BytesIO(self.replies[url])
            )
        )
        self.store = txn.JournalStore(self.paths.state)

    def listed(self, *words):
        self.output.seek(0)
        self.output.truncate()
        self.assertEqual(
            cmd_wallpaper.listing(self.paths, words, as_json=True, caps=PLAIN), 0
        )
        return json.loads(self.output.getvalue())

    def test_add_wallhaven_installs_package_lists_it_and_can_be_undone(self):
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
        (row,) = self.listed()
        self.assertEqual(row["path"], str(image))
        self.assertFalse((self.side.home / _CACHE).exists())
        (journal,) = self.store.all()
        self.assertEqual(
            [e["op"]["op"] for e in journal["entries"]], ["write_file"] * 3
        )
        txn.rollback(self.paths, journal["id"])
        self.assertFalse(package.exists())
        self.assertEqual(
            list(json.loads((self.side.repo / _MANIFEST).read_text())),
            ["wallhaven-abc123"],
        )

    def test_add_rejects_a_non_image_before_any_write(self):
        self.replies[_DIRECT] = b"<html>not a picture</html>"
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

    def test_list_shows_installed_manifest_entries_by_prefix(self):
        document = {
            "wallhaven-abc123": meta(tags=["Night sky"], themes=["nocturne"]),
            "other": meta(tags=["colored stars"]),
            "absent": meta(tags=["night"]),
        }
        self.side.put(f"repo/{_MANIFEST}", json.dumps(document))
        for id_ in ("wallhaven-abc123", "other"):
            self.side.put(f"home/{_PACKAGES}/{id_}/contents/images/8x4.png", "x")
        path = f"{self.side.home}/{_PACKAGES}/wallhaven-abc123/contents/images/8x4.png"
        self.assertEqual(
            self.listed("NIGHT", "sk"),
            [
                {
                    "id": "wallhaven-abc123",
                    "path": path,
                    "themes": ["nocturne"],
                    "attribution": "",
                    "tags": ["Night sky"],
                }
            ],
        )
        self.assertEqual(
            [row["id"] for row in self.listed()], ["other", "wallhaven-abc123"]
        )
        self.output.seek(0)
        self.output.truncate()
        self.assertEqual(
            cmd_wallpaper.listing(self.paths, ["star"], as_json=False, caps=PLAIN), 0
        )
        self.assertEqual(self.output.getvalue(), f"{'other':<20} colored stars\n")
        self.output.seek(0)
        self.output.truncate()
        cmd_wallpaper.listing(
            self.paths, ["star"], as_json=False, caps=Caps(True, True)
        )
        self.assertEqual(
            self.output.getvalue(),
            f"\x1b[1mother\x1b[0m{' ' * 15} \x1b[2mcolored stars\x1b[0m\n",
        )
        with self.assertRaisesRegex(TxnError, "no wallpaper matches red stars"):
            cmd_wallpaper.listing(
                self.paths, ["red", "stars"], as_json=False, caps=PLAIN
            )
        self.opened.assert_not_called()

    def test_rm_refuses_what_plasma_shows_or_cannot_be_checked(self):
        command = "othala wallpaper rm wallhaven-abc123"
        before = (self.side.repo / _MANIFEST).read_bytes()
        image = f"{self.side.home}/{_PACKAGES}/wallhaven-abc123/contents/images/8x4.png"
        desktop = self.side.put(
            "home/.config/plasma-org.kde.plasma.desktop-appletsrc",
            "[Containments][1][Wallpaper][org.kde.image][General]\nImage=file://"
            + image
            + "\n",
        )
        with self.assertRaisesRegex(TxnError, "is the current wallpaper"):
            cmd_wallpaper.rm(self.paths, ["wallhaven-abc123"], command, self.options)
        desktop.unlink()
        Path(self.paths.config_home, "kscreenlockerrc").mkdir()
        with self.assertRaisesRegex(PathError, "kscreenlockerrc"):
            cmd_wallpaper.rm(self.paths, ["wallhaven-abc123"], command, self.options)
        self.assertEqual((self.side.repo / _MANIFEST).read_bytes(), before)
        self.assertEqual(self.store.all(), [])
        self.opened.assert_not_called()

    def test_rm_refuses_a_theme_wallpaper_and_removes_a_spare(self):
        document = {"used": meta(themes=["nocturne"]), "spare": meta()}
        self.side.put(f"repo/{_MANIFEST}", json.dumps(document))
        self.side.put(f"home/{_PACKAGES}/spare/metadata.json", "{}")
        self.side.put(f"home/{_PACKAGES}/spare/contents/images/1x1.png", "x")
        command = "othala wallpaper rm"
        with self.assertRaisesRegex(TxnError, "^used is the wallpaper of nocturne$"):
            cmd_wallpaper.rm(self.paths, ["used"], command, self.options)
        self.assertEqual(
            cmd_wallpaper.rm(self.paths, ["spare"], command, self.options), 0
        )
        self.assertFalse((self.side.home / _PACKAGES / "spare").exists())
        self.assertEqual(
            list(json.loads((self.side.repo / _MANIFEST).read_text())), ["used"]
        )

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
        self.assertEqual(self.listed(), [])
        self.assertFalse((self.side.home / entry).exists())
        self.assertEqual(cached.read_text(), "sentinel")
        (journal,) = self.store.all()
        txn.rollback(self.paths, journal["id"])
        self.assertEqual(image.read_bytes(), png())
        self.assertEqual(metadata.read_text(), "{}")
        self.assertEqual((self.side.repo / _MANIFEST).read_bytes(), before)
        self.opened.assert_not_called()


def _fail_network() -> io.BytesIO:
    raise _net.NetError("fixture has no response")


@needs_twin
class WallpaperParity(unittest.TestCase):
    def test_add_direct_dry_run_and_tag_direct_without_network(self):
        twins = Twins(self, manifest({"direct": meta()}))
        for args in (
            ("--dry-run", "wallpaper", "add", _DIRECT),
            ("wallpaper", "tag", "direct"),
        ):
            recorded = twins.recorded.run(*args)
            py = twins.python.run(*args)
            self.assertEqual(
                (recorded.stdout, recorded.stderr, recorded.calls),
                (py.stdout, py.stderr, py.calls),
            )
            self.assertEqual(twins.recorded.tree(), twins.python.tree())
