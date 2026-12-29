"""Shared, dependency-free readers for the MBH and MBV tables used by the renderer."""

import json
import re
import struct
import zlib
from collections import defaultdict
from hashlib import file_digest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "data" / "steam.json").read_bytes())
HEADER = struct.Struct("<8s6I")
TEXTURE = struct.Struct("<I8HQQ5I72s")
SHOT = struct.Struct("<III300s")
FRAMES = {"muji": 2592, "mbac": 1050, "mbaa": 1951, "ttl": 420, "vs": 300}
ASSETS = ("artwork.mbh", *(name + ".mbv" for name in FRAMES))
MAX_BYTES = 0x7FFFFFFF


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    with Path(path).open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def check_zip(path):
    require(
        digest(path) == LOCK["sha256"],
        f"Expected {LOCK['archive']} from {LOCK['upstream']} (SHA-256 mismatch)",
    )


def safe_name(name):
    require(name and not re.search(r'[\0-\x1f\\:*?"<>|]', name), "Invalid file name")
    for part in name.split("/"):
        require(part and part.strip() == part and not part.endswith("."), f"Invalid path {name!r}")
        require(
            not re.fullmatch(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part, re.I),
            f"Reserved file name {name!r}",
        )
    return name


def child(root, name):
    root = root.resolve()
    path = (root / safe_name(name)).resolve()
    require(path.is_relative_to(root), "Path escaped input directory")
    return path


def read_table(source, count, stride, file_size, crc):
    require(32 + count * stride <= file_size, "Truncated index")
    data = source.read(count * stride)
    require(len(data) == count * stride and zlib.crc32(data) == crc, "Index CRC mismatch")
    return data


def read_textures(source, size):
    magic, version, count, stride, crc, length, algorithm = HEADER.unpack(source.read(32))
    require(
        (magic, version, stride, length, algorithm) == (b"MBAHD03\0", 3, 128, size, 4)
        and 0 < count <= 8192
        and size <= MAX_BYTES,
        "Invalid MBH header",
    )
    table = read_table(source, count, stride, size, crc)
    previous = None
    buckets = defaultdict(set)
    for i, row in enumerate(TEXTURE.iter_unpack(table)):
        fmt, pw, ph, w, h, dw, dh, tw, th, full, crop, pos, n, checksum, flags, idx, label = row
        key = (fmt, pw, ph, full)
        require(
            idx == i and full and crop and label[-1] == 0 and (previous is None or previous < key),
            f"Invalid or duplicate texture ID {i}",
        )
        require(
            0 < w <= 2048
            and 0 < h <= 2048
            and (pw, ph) == (1 << (w - 1).bit_length(), 1 << (h - 1).bit_length())
            and w <= dw <= tw <= 4096
            and h <= dh <= th <= 4096
            and tw * th <= 6144 * 1024
            and dw * h == dh * w
            and abs(dw * pw - w * tw) <= pw
            and abs(dh * ph - h * th) <= ph,
            f"Bad dimensions at texture {i}",
        )
        require(
            0 < n <= 20 * 1048576 and pos >= 32 + len(table) and pos + n <= size,
            f"Invalid block range at texture {i}",
        )
        crops = buckets[key[:3]]
        if (w, h) != (pw, ph):
            crops.add((w, h))
        require(len(buckets) <= 256 and len(crops) <= 12, "Too many texture lookup groups")
        previous = key
        yield row


def read_shots(source, size, name):
    magic, count, w, h, stride, length, crc = HEADER.unpack(source.read(32))
    require(
        (magic, count, w, h, stride, length) == (b"MBOP01\0\0", FRAMES[name], 1920, 1440, 312, size)
        and size <= MAX_BYTES,
        f"Invalid header for {name}.mbv",
    )
    table = read_table(source, count, stride, size, crc)
    for i, row in enumerate(SHOT.iter_unpack(table)):
        pos, n, checksum, samples = row
        require(
            0 < n <= 8 * 1048576 and pos >= 32 + len(table) and pos + n <= size,
            f"Invalid frame range at {i}",
        )
        yield row


def block(source, pos, n, crc):
    source.seek(pos)
    data = source.read(n)
    require(len(data) == n and zlib.crc32(data) == crc, f"Bad block at offset {pos}")
    return data


def validate_asset(path, name=None):
    name = name or path.name
    require(name in ASSETS, "Unknown asset type")
    size = path.stat().st_size
    seen = set()
    with path.open("rb") as source:
        art = name == "artwork.mbh"
        table = read_textures(source, size) if art else read_shots(source, size, Path(name).stem)
        for row in table:
            key = row[11:14] if art else row[:3]
            if key not in seen:
                block(source, *key)
                seen.add(key)
    return len(seen)
