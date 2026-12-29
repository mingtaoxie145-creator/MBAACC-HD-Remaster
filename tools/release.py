"""Build the optional Images and Play archives from a reviewed stock replacement set."""

import argparse
import hashlib
import os
import struct
import tempfile
import zipfile
import zlib
from pathlib import Path

from artwork import catalog
from formats import ROOT, block, child, digest, read_textures, require, safe_name

IMAGES = "MBAACC-HD-Images-v2.0.1.zip"
PLAY = "MBAACC-HD-Play-v2.0.1-win32.zip"
RENDERER = (
    "d3d9.dll",
    "MBAACC_HD/settings.ini",
    "LICENSE",
    "Zig-LICENSE.txt",
    "MinGW-w64-COPYING.txt",
)
TIMESTAMP = (2026, 12, 29, 0, 0, 0)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def stock_files():
    """Mirror artwork.select's first-match rule for shared texture identifiers."""
    files = set()
    textures = {}
    for row in catalog(ROOT / "data/textures.csv"):
        if row["kind"] != "stock":
            continue
        files.add(row["png"])
        key = row["fmt"], row["pw"], row["ph"], int(row["full"], 16)
        textures.setdefault(key, row)
    require((len(files), len(textures)) == (2704, 2591), "Unexpected v2.0.1 catalog")
    return sorted(files), [textures[k] for k in sorted(textures)]


def check_artwork(path, expected):
    """Reject other builds, unlisted entries, gaps and trailing data."""
    size = path.stat().st_size
    with path.open("rb") as source:
        rows = list(read_textures(source, size))
        require(len(rows) == len(expected), "Expected a complete stock-only MBH")
        end = source.tell()
        seen = set()
        for row, item in zip(rows, expected):
            label = ("stock/" + item["k"]).encode("ascii")
            require(
                row[:5] == (item["fmt"], item["pw"], item["ph"], item["w"], item["h"])
                and row[9:11] == (int(item["full"], 16), int(item["key"], 16))
                and row[14] & ~3 == 0
                and row[-1] == label.ljust(72, b"\0"),
                f"Not the expected stock mapping at entry {row[15]}",
            )
            span = row[11:14]
            if span not in seen:
                require(span[0] == end, "Unexpected gap or overlap in texture data")
                block(source, *span)
                end += span[1]
                seen.add(span)
        require(end == size, "Unexpected trailing MBH data")


def check_png(data, name):
    """Keep original bytes, including provenance. Flag extra metadata for review."""
    require(data.startswith(PNG_SIGNATURE), f"Not a PNG: {name}")
    pos = len(PNG_SIGNATURE)
    pixels = False
    while pos + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 8 + length
        require(end + 4 <= len(data), f"Truncated chunk: {name}")
        checksum = struct.unpack_from(">I", data, end)[0]
        require(zlib.crc32(data[pos + 4 : end]) == checksum, f"PNG CRC error: {name}")
        if pos == 8:
            require(kind == b"IHDR" and length == 13, f"Missing PNG header: {name}")
        else:
            require(kind in (b"caBX", b"IDAT", b"IEND"), f"Review PNG chunk {kind!r}: {name}")
        pos = end + 4
        if kind == b"IEND":
            require(pixels and not length and pos == len(data), f"Invalid PNG end: {name}")
            return
        pixels |= kind == b"IDAT"
    raise ValueError(f"Incomplete PNG: {name}")


def images(png, names):
    report = []
    for name in names:
        path = child(png, name)
        require(path.stat().st_size <= 64 * 1024**2, f"Oversized image: {name}")
        data = path.read_bytes()
        check_png(data, name)
        key = "MBAACC_HD/" + name
        report.append(f"{hashlib.sha256(data).hexdigest()}  {key}\n")
        yield key, data
    yield "Images.md", ROOT / "docs/Images.md"
    yield "NOTICE.md", ROOT / "NOTICE.md"
    yield "SHA256SUMS-PNG.txt", "".join(report).encode("utf-8")


def play(renderer, artwork, expected):
    check_artwork(artwork, expected)
    for name in RENDERER:
        yield name, child(renderer, name)
    yield "Play.md", ROOT / "docs/Play.md"
    yield "NOTICE.md", ROOT / "NOTICE.md"
    yield "MBAACC_HD/artwork.mbh", artwork


def write_zip(path, entries):
    """Stream large files and check every entry before publishing the local result."""
    require(not path.exists(), f"Output already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as scratch:
        tmp = Path(scratch) / path.name
        hashes = {}
        with zipfile.ZipFile(tmp, "x", allowZip64=False) as archive:
            for name, src in entries:
                info = zipfile.ZipInfo(safe_name(name), TIMESTAMP)
                info.create_system = 0
                require(name not in hashes, f"Duplicate ZIP member: {name}")
                sha = hashlib.sha256()
                with archive.open(info, "w") as dest:
                    if isinstance(src, bytes):
                        dest.write(src)
                        sha.update(src)
                    else:
                        with src.open("rb") as fp:
                            while chunk := fp.read(1024 * 1024):
                                sha.update(chunk)
                                dest.write(chunk)
                hashes[name] = sha.hexdigest()
        with zipfile.ZipFile(tmp) as archive:
            require(archive.namelist() == list(hashes), "Unexpected ZIP contents")
            for name, expected in hashes.items():
                with archive.open(name) as fp:
                    actual = hashlib.file_digest(fp, "sha256").hexdigest()
                    require(actual == expected, f"ZIP readback failed for {name}")
        result = digest(tmp)
        # Preserve existing files even if a second build finished during readback.
        if os.name == "nt":
            tmp.rename(path)
        else:
            path.hardlink_to(tmp)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--png", type=Path, help="Folder containing the 2,704 reviewed PNGs")
    parser.add_argument("--artwork", type=Path, help="Stock-only artwork.mbh for the Play archive")
    parser.add_argument("--renderer", type=Path, default=ROOT / "dist/renderer")
    parser.add_argument("--output", type=Path, default=ROOT / "dist/downloads")
    args = parser.parse_args()
    if not args.png and not args.artwork:
        parser.error("Provide --png, --artwork or both")
    names, textures = stock_files()
    jobs = {}
    if args.png:
        jobs[IMAGES] = images(args.png, names)
    if args.artwork:
        jobs[PLAY] = play(args.renderer, args.artwork, textures)
    for name in jobs:
        require(not (args.output / name).exists(), f"Output already exists: {name}")
    for name, entries in jobs.items():
        print(f"{write_zip(args.output / name, entries)}  {name}", flush=True)


if __name__ == "__main__":
    main()
