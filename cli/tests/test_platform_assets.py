"""Asset journals and rollback using only sandbox files or in-memory replies."""

import hashlib
import io
import json
import sys
import unittest
from unittest.mock import patch

from _twin import Machine, Side, Twins, needs_twin

from othala import _net, assets, txn
from othala._txn_op import TxnError
from othala.cmd_txn import Options
from othala.paths import Paths

_ID = "example"
_URL = "https://example.test/example.png"
_PKG = ".local/share/wallpapers/example"
_LEGACY = ".local/share/othala/wallpapers"
_CACHE = ".cache/othala/thumbs"
_LOG = Options(False, True, True, "never", lambda *args, **kwargs: None)


def png() -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"
        + (7).to_bytes(4)
        + (2).to_bytes(4)
        + b"\x08\x02\0\0\0"
    )


def meta(data: bytes) -> dict[str, object]:
    return {
        "source_url": _URL,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest().upper(),
        "tags": ["digital art", "a  bird"],
        "attribution": "author",
    }


def machine(distro: str = "arch") -> Machine:
    return Machine(
        os_id=distro,
        fonts=("Rubik", "Inter", "JetBrainsMono Nerd Font Mono"),
        files={"repo/assets/wallpapers.json": json.dumps({_ID: meta(png())})},
    )


class FetchOp(unittest.TestCase):
    def setUp(self):
        self.side = Side(self, [], machine())
        self.enterContext(patch.dict("os.environ", self.side.env, clear=True))
        self.paths = Paths.from_env()
        self.body = png()
        self.opened = self.enterContext(
            patch.object(_net, "_open", side_effect=lambda *_: io.BytesIO(self.body))
        )
        self.store = txn.JournalStore(self.paths.state)

    def test_fetch_wire_and_revert(self):
        self.assertEqual(assets.fetch(self.paths, [], "othala assets fetch", _LOG), 0)
        self.opened.assert_called_once_with(_URL, 120)
        pkg = self.side.home / _PKG
        self.assertEqual((pkg / "contents/images/7x2.png").read_bytes(), self.body)
        self.assertEqual(
            json.loads((pkg / "metadata.json").read_text()),
            {
                "KPlugin": {
                    "Id": _ID,
                    "Name": "Digital Art, A  Bird",
                    "Authors": [{"Name": "author"}],
                }
            },
        )
        (record,) = self.store.all()
        (fetch,) = record["entries"]
        self.assertEqual(fetch["op"], assets.fetch_op(_ID, meta(self.body)))
        self.assertEqual(fetch["undo"]["prev"], {"was": "absent"})
        self.assertEqual(
            fetch["undo"]["made"][-1],
            {"root": "home", "rel": f"{_PKG}/contents/images"},
        )
        self.assertEqual(assets.verify(self.paths, [], _LOG), 0)
        txn.rollback(self.paths, record["id"])
        self.assertFalse(pkg.exists())
        self.assertEqual(self.store.load(record["id"])["status"], "rolled-back")

    def test_corrupt_transfer_or_nonimage_rolls_back(self):
        for body, expected in (
            (b"not the recording", "download failed"),
            (b"this is not an image", "not an image"),
        ):
            with self.subTest(expected=expected):
                recorded = body if expected == "not an image" else png()
                self.body = body
                with self.assertRaisesRegex(TxnError, expected):
                    txn.run(
                        self.paths,
                        "assets",
                        "othala assets fetch",
                        [assets.fetch_op(_ID, meta(recorded))],
                    )
                self.assertFalse((self.side.home / _PKG).exists())
        self.assertEqual([j["status"] for j in self.store.all()], ["rolled-back"] * 2)

    def test_prune_keeps_legacy_thumbnails_and_rollback_restores_orphan(self):
        kept = self.side.put(f"home/{_CACHE}/orphan.png", "thumb")
        orphan = self.side.put(f"home/{_LEGACY}/orphan.png", "old")
        with patch("sys.stderr", new_callable=io.StringIO):
            with self.assertRaisesRegex(TxnError, "needs confirmation"):
                assets.prune(
                    self.paths,
                    "othala assets prune",
                    Options(False, False, True, "never", _LOG.log),
                )
            self.assertTrue(orphan.exists())
            self.assertEqual(assets.prune(self.paths, "othala assets prune", _LOG), 0)
        self.assertEqual(kept.read_text(), "thumb")
        self.assertFalse(orphan.exists())
        (record,) = self.store.all()
        txn.rollback(self.paths, record["id"])
        self.assertEqual(orphan.read_text(), "old")
        self.opened.assert_not_called()


@needs_twin
class AssetParity(unittest.TestCase):
    def test_setup_downloads_via_registered_fetch_and_reverts_it(self):
        twins = Twins(self, machine())
        side = twins.python
        reply = side.root / "reply.png"
        reply.write_bytes(png())
        fake = f"""\
import sys
from pathlib import Path
from othala import _net, cli

def open_reply(url, timeout):
    assert (url, timeout) == ({_URL!r}, 120)
    return Path({str(reply)!r}).open("rb")

_net._open = open_reply
sys.exit(cli.main())
"""
        result = side.run(
            "setup", "--only", "assets", launcher=[sys.executable, "-c", fake]
        )
        self.assertIn("0 already installed, 0 moved, 1 fetched", result.stderr)
        self.assertEqual(
            json.loads((side.state / "setup.json").read_text())["done"], ["assets"]
        )
        image = side.home / _PKG / "contents/images/7x2.png"
        self.assertEqual(image.read_bytes(), reply.read_bytes())
        (journal,) = side.journals()
        self.assertEqual(journal["scope"], "assets")
        self.assertEqual(journal["entries"][0]["op"]["op"], "fetch")
        (ident,) = side.txn_ids()
        side.run("--yes", "txn", "rollback", ident)
        self.assertFalse(image.exists())
        self.assertEqual(side.journals()[0]["status"], "rolled-back")

    def check(self, twins: Twins, *args: str, code: int = 0) -> None:
        recorded = twins.recorded.run(*args, code=code)
        py = twins.python.run(*args, code=code)
        self.assertEqual(
            (recorded.stdout, recorded.stderr, recorded.calls),
            (py.stdout, py.stderr, py.calls),
        )
        self.assertEqual(twins.recorded.tree(), twins.python.tree())
        self.assertEqual(twins.recorded.journals(), twins.python.journals())

    def test_arch_legacy_migration_and_verify(self):
        twins = Twins(self, machine())
        for side in twins.sides:
            old = side.put(f"home/{_LEGACY}/{_ID}.png", "")
            old.write_bytes(png())
        self.check(twins, "assets", "fetch")
        self.assertFalse((twins.python.home / _LEGACY).exists())
        self.check(twins, "assets")

    def test_fedora_missing_then_corrupt_wallpaper(self):
        twins = Twins(self, machine("fedora"))
        self.check(twins, "assets", "verify", code=1)
        for side in twins.sides:
            side.put(f"home/{_PKG}/contents/images/7x2.png", "corrupt")
        self.check(twins, "assets", "verify", code=1)
        self.check(
            twins,
            "assets",
            "fetch",
            code=1,
        )
