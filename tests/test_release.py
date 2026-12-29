"""Test the public archive builder without requiring any game or translation files."""

import hashlib
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import formats  # noqa: E402
import release  # noqa: E402


def tiny_png(extra=b""):
    def chunk(key, data):
        return struct.pack(">I", len(data)) + key + data + struct.pack(">I", zlib.crc32(key + data))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    return (
        release.PNG_SIGNATURE
        + chunk(b"IHDR", header)
        + extra
        + chunk(b"IDAT", zlib.compress(bytes(5)))
        + chunk(b"IEND", b"")
    )


def tiny_mbh(label=b"stock/test.png", flags=0, trailer=b""):
    data = b"placeholder"
    entry = formats.TEXTURE.pack(
        21, 16, 8, 16, 8, 64, 32, 64, 32, 1, 1, 160, len(data), zlib.crc32(data), flags, 0, label
    )
    length = 160 + len(data) + len(trailer)
    header = formats.HEADER.pack(b"MBAHD03\0", 3, 1, 128, zlib.crc32(entry), length, 4)
    return header + entry + data + trailer


class ReleaseTests(unittest.TestCase):
    def test_public_catalog(self):
        files, rows = release.stock_files()
        self.assertEqual((len(files), len(rows)), (2704, 2591))
        self.assertEqual(len({n.casefold() for n in files}), len(files))
        self.assertTrue(all(row["kind"] == "stock" for row in rows))

    def test_archive_is_repeatable_and_selective(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            png = tiny_png()
            (root / "art").mkdir()
            (root / "art/image.png").write_bytes(png)
            (root / "extra.png").write_bytes(png)
            (root / "save.dat").write_bytes(b"private")
            path = root / "first.zip"
            first = release.write_zip(path, release.images(root, ["art/image.png"]))
            second = release.write_zip(root / "second.zip", release.images(root, ["art/image.png"]))
            self.assertEqual(first, second)
            key = "MBAACC_HD/art/image.png"
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(
                    archive.namelist(), [key, "Images.md", "NOTICE.md", "SHA256SUMS-PNG.txt"]
                )
                self.assertEqual(archive.read(key), png)
                self.assertEqual(
                    archive.read("SHA256SUMS-PNG.txt").decode(),
                    f"{hashlib.sha256(png).hexdigest()}  {key}\n",
                )
                self.assertIn(b"Cloud2333", archive.read("NOTICE.md"))
            with self.assertRaisesRegex(ValueError, "already exists"):
                release.write_zip(path, [("second", b"change")])
            self.assertEqual(formats.digest(path), first)

    def test_png_metadata_and_truncation(self):
        text = b"tEXtkey\0value"
        chunk = struct.pack(">I", len(text) - 4) + text + struct.pack(">I", zlib.crc32(text))
        for data in (tiny_png()[:-1], tiny_png() + b"extra", tiny_png(chunk), b"wrong"):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                release.check_png(data, "test.png")

    def test_public_play_omits_unrelated_files(self):
        expected = [dict(k="test.png", fmt=21, pw=16, ph=8, w=16, h=8, full="1", key="1")]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in (*release.RENDERER, "MBAACC_HD/mbaa.mbv", "dinput8.dll", "MBAA.exe"):
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_bytes(b"placeholder")
            mbh = root / "artwork.mbh"
            mbh.write_bytes(tiny_mbh())
            path = root / "play.zip"
            release.write_zip(path, release.play(root, mbh, expected))
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(
                    archive.namelist(),
                    [*release.RENDERER, "Play.md", "NOTICE.md", "MBAACC_HD/artwork.mbh"],
                )
            for data in (
                tiny_mbh(b"zh/test.png"),
                tiny_mbh(flags=4),
                tiny_mbh(flags=8),
                tiny_mbh(trailer=b"unlisted"),
                tiny_mbh()[:-1] + b"!",
            ):
                mbh.write_bytes(data)
                dest = root / "bad.zip"
                with self.assertRaises(ValueError):
                    release.write_zip(dest, release.play(root, mbh, expected))
                self.assertFalse(dest.exists())


if __name__ == "__main__":
    unittest.main()
