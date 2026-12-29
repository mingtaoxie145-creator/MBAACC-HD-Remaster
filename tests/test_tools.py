import argparse
import importlib
import io
import os
import pkgutil
import sys
import tempfile
import unittest
import zlib
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import artwork  # noqa: E402
import formats  # noqa: E402
import movies  # noqa: E402
import package  # noqa: E402


def mbh(data=b"example", pos=160):
    entry = formats.TEXTURE.pack(
        21,
        16,
        8,
        16,
        8,
        64,
        32,
        64,
        32,
        1,
        1,
        pos,
        len(data),
        zlib.crc32(data),
        0,
        0,
        b"stock/test.png",
    )
    return (
        formats.HEADER.pack(b"MBAHD03\0", 3, 1, 128, zlib.crc32(entry), 160 + len(data), 4)
        + entry
        + data
    )


class Catalog(unittest.TestCase):
    def test_catalog(self):
        rows = list(artwork.catalog(formats.ROOT / "data/textures.csv"))
        self.assertEqual(Counter(r["kind"] for r in rows), dict(stock=2710, menu=2, zh=534, mapfix=8))
        self.assertEqual(len({(r["fmt"], r["pw"], r["ph"], r["full"]) for r in rows}), 3115)
        self.assertEqual(len({r["png"] for r in rows if r["kind"] == "stock"}), 2704)
        self.assertFalse(any(s in r["k"] for s in ("ed_chabg11_00", "ed_chabg34_00") for r in rows))
        for row in rows:
            self.assertTrue(row["png"].lower().endswith(".png"))
            self.assertNotIn("..", row["game"].split("/"))
            self.assertEqual(len(row["full"]), 16)
            self.assertTrue(int(row["full"], 16))

    def test_sources(self):
        self.assertEqual(len(formats.LOCK["stock"]), 11)
        self.assertEqual(formats.LOCK["entries"], 9841)
        self.assertEqual(set(movies.SOURCES), set(formats.FRAMES))
        self.assertEqual(sum(formats.FRAMES.values()), 6313)
        self.assertEqual(len(formats.ASSETS), 6)
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / "wrong.zip"
            fake.write_bytes(b"wrong version")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                list(package.archive_rows(fake))

    def test_paths(self):
        for path in (
            "../asset",
            "x//y",
            "x\\y",
            "/temp",
            "Z:/asset",
            "file:stream",
            "con.txt",
            "name./file",
            "bad\nfile",
            "./hello",
            "COM1",
            "file\tname",
            "a/..",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                formats.safe_name(path)
        self.assertEqual(formats.safe_name("a/b.png"), "a/b.png")


class Formats(unittest.TestCase):
    def test_mbh(self):
        data = mbh()
        self.assertEqual(len(list(formats.read_textures(io.BytesIO(data), len(data)))), 1)
        with self.assertRaises(ValueError):
            list(formats.read_textures(io.BytesIO(mbh(pos=159)), len(data)))
        damaged = bytearray(data)
        damaged[62] ^= 1
        with self.assertRaisesRegex(ValueError, "CRC"):
            list(formats.read_textures(io.BytesIO(damaged), len(data)))
        with self.assertRaisesRegex(ValueError, "Bad block"):
            formats.block(io.BytesIO(data[:-1] + b"!"), 160, 7, zlib.crc32(b"example"))

    def test_mbv(self):
        n = formats.FRAMES["vs"]
        jpeg = b"test"
        row = formats.SHOT.pack(32 + n * 312, 4, zlib.crc32(jpeg), bytes(300))
        table = row * n
        size = 32 + len(table) + 4
        head = formats.HEADER.pack(b"MBOP01\0\0", n, 1920, 1440, 312, size, zlib.crc32(table))
        clip = head + table + jpeg
        self.assertEqual(len(list(formats.read_shots(io.BytesIO(clip), size, "vs"))), n)
        for wrong_size, name in [(size - 1, "vs"), (size, "ttl")]:
            with self.assertRaises(ValueError):
                list(formats.read_shots(io.BytesIO(clip), wrong_size, name))


@unittest.skipUnless(os.environ.get("MBAACC_MEDIA_TESTS") == "1", "use -WithMedia")
class Media(unittest.TestCase):
    def test_modules(self):
        import art

        for item in pkgutil.iter_modules(art.__path__):
            importlib.import_module("art." + item.name)

    def test_glyphs(self):
        import numpy as np
        from glyphs import mask_trace

        data = np.zeros((32, 32), dtype=np.uint8)
        data[6:26, 6:26] = 255
        data[11:21, 11:21] = 0
        out, count = mask_trace(data)
        self.assertTrue(count > 0 and out.shape == (128, 128))
        self.assertTrue(out[32, 32] > 240 and out[64, 64] == out[0, 0] == 0)

    @unittest.skipUnless(sys.platform == "win32", "Windows compression API")
    def test_texture_roundtrip(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "grp" / "win_AA" / "win_line00.png"
            src.parent.mkdir(parents=True)
            Image.new("RGBA", (64, 32), (23, 56, 78, 180)).save(src)
            args = argparse.Namespace(
                png=root,
                catalog=formats.ROOT / "data/textures.csv",
                jobs=1,
                originals=None,
                translation=None,
                menu=None,
                strict=False,
                output=root / "artwork.mbh",
            )
            artwork.build(args)
            self.assertEqual(formats.validate_asset(args.output), 1)
            data = args.output.read_bytes()
            args.output.write_bytes(data[:-2] + b"xx")
            with self.assertRaises(ValueError):
                artwork.verify(args.output)


if __name__ == "__main__":
    unittest.main()
