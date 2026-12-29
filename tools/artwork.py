"""Pack a selection of replacement PNG files into a verified MBAHD03 texture stream."""

import argparse
import csv
import hashlib
import json
import os
import tempfile
import zipfile
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from formats import (
    HEADER,
    LOCK,
    MAX_BYTES,
    ROOT,
    TEXTURE,
    block,
    check_zip,
    child,
    digest,
    read_textures,
    require,
    safe_name,
)


def catalog(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        for record in csv.DictReader(file):
            kind = record["source"]
            require(kind in ("stock", "zh", "mapfix", "menu"), f"Invalid source {kind}")
            w, h = int(record["width"]), int(record["height"])
            require(0 < w <= 2048 and 0 < h <= 2048, "Invalid source dimensions")
            yield dict(
                kind=kind,
                k=safe_name(record["game"]).lower(),
                game=record["game"],
                png=safe_name(record["png"]),
                w=w,
                h=h,
                fmt=int(record["format"]),
                pw=1 << (w - 1).bit_length(),
                ph=1 << (h - 1).bit_length(),
                key=record["crop"],
                full=record["full"],
                amin=int(record["min_alpha"]),
                alpha=int(record["partial_alpha"]),
            )


def select(args, archive):
    routes = {}
    if archive:
        prefix = f"MBAACC_CN/releases/{LOCK['rev']}/"
        routes = json.loads(archive.read(prefix + "manifest.json"))["routes"]["base"]
        require(
            args.originals and args.originals.is_dir(),
            "--translation also needs --originals for localized overlays",
        )
    if args.originals:
        require(args.originals.is_dir(), "Missing originals directory")
    groups = {}
    missing = []
    for row in catalog(args.catalog):
        k, kind = row["k"], row["kind"]
        if kind in ("zh", "mapfix") and not archive:
            continue
        file = (
            child(args.menu, Path(row["png"]).name)
            if kind == "menu" and args.menu
            else child(args.png, row["png"])
        )
        if not file.is_file():
            if args.strict and (kind != "menu" or args.menu):
                missing.append(row["png"])
            continue
        row["file"] = file
        row["original"] = child(args.originals, row["game"]) if args.originals else None
        if row["original"] and not row["original"].is_file():
            if args.strict or kind in ("zh", "mapfix"):
                missing.append(row["game"])
                continue
            row["original"] = None
        if kind in ("zh", "mapfix"):
            language = "zh" if kind == "zh" else "common"
            row["member"] = prefix + safe_name(routes[language][k]["file_id"])
        key = (row["fmt"], row["pw"], row["ph"], int(row["full"], 16))
        groups.setdefault(key, row)
    require(not missing, f"{len(missing)} required paths missing, first few {missing[:4]}")
    require(0 < len(groups) <= 8192, "No matching replacement files, or too many textures")
    return [groups[k] for k in sorted(groups)]


def encode(row, archive):
    import numpy as np
    from blend import flags, render
    from compression import coder

    try:
        if "member" in row:
            row = dict(row, translated=archive.read(row["member"]))
        image, canvas = render(row)
        w, h = image.size
        pixels = image.tobytes("raw", "BGRA")
        a = np.frombuffer(pixels, np.uint8).reshape(h, w, 4)
        delta = a.copy()
        delta[1:] -= a[:-1]
        raw = delta.tobytes()
        compressed = coder().compress(raw)
        require(coder().decompress(compressed, len(raw)) == raw, "Compression check failed")
        return image.size, canvas, compressed, hashlib.sha256(pixels).digest(), flags(row)
    except Exception as exc:
        raise ValueError(f"Cannot encode {row['kind']} / {row['game']}: {exc}") from exc


def bounded_map(work, rows, jobs):
    """Keep only a small number of large BGRA results in memory, in file order."""
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        active = deque()
        for item in rows:
            active.append(pool.submit(work, item))
            if len(active) >= jobs * 2:
                yield active.popleft().result()
        while active:
            yield active.popleft().result()


def write_pack(file, rows, archive, jobs):
    from functools import partial

    count = len(rows)
    table = bytearray()
    stored = {}
    checks = []
    with file.open("wb") as output:
        output.seek(HEADER.size + count * TEXTURE.size)
        for i, result in enumerate(bounded_map(partial(encode, archive=archive), rows, jobs)):
            row = rows[i]
            (w, h), (tw, th), data, sha, flags = result
            key = (sha, len(data))
            if key not in stored:
                stored[key] = output.tell()
                output.write(data)
            label = (row["kind"] + "/" + row["k"]).encode("ascii")
            require(len(label) < 72, "Texture label too long")
            table.extend(
                TEXTURE.pack(
                    row["fmt"],
                    row["pw"],
                    row["ph"],
                    row["w"],
                    row["h"],
                    w,
                    h,
                    tw,
                    th,
                    int(row["full"], 16),
                    int(row["key"], 16),
                    stored[key],
                    len(data),
                    zlib.crc32(data),
                    flags,
                    i,
                    label,
                )
            )
            checks.append(sha)
            if (i + 1) % 250 == 0:
                print(f"Encoded {i + 1}/{count} textures", flush=True)
        size = output.tell()
        require(size <= MAX_BYTES, "MBH exceeds the x86 file size limit")
        output.seek(0)
        output.write(HEADER.pack(b"MBAHD03\0", 3, count, 128, zlib.crc32(table), size, 4))
        output.write(table)
    return checks


def verify(file, expected=None):
    import numpy as np
    from compression import coder

    with file.open("rb") as source:
        table = list(read_textures(source, file.stat().st_size))
        if expected is not None:
            require(len(table) == len(expected), "Entry count mismatch")
        for i, row in enumerate(table):
            w, h = row[5:7]
            raw = coder().decompress(block(source, *row[11:14]), w * h * 4)
            a = np.frombuffer(raw, np.uint8).reshape(h, w, 4)
            pixels = np.add.accumulate(a, axis=0, dtype=np.uint8)
            if expected is not None:
                require(hashlib.sha256(pixels).digest() == expected[i], f"Pixel mismatch at {i}")
            if row[0] == 22:
                require(pixels[:, :, 3].min() == 255, "X8R8G8B8 must be opaque")
            if row[14] & 2:
                require(np.all(pixels[:, :, :3] <= pixels[:, :, 3:]), "Invalid premultiplied alpha")
    print(f"Verified {len(table)} entries, SHA-256 {digest(file)}", flush=True)


def build(args):
    from contextlib import nullcontext

    require(args.png.is_dir(), "--png must be a directory")
    require(args.output.suffix.lower() == ".mbh", "Output must be an .mbh file")
    if args.translation:
        check_zip(args.translation)
    with zipfile.ZipFile(args.translation) if args.translation else nullcontext() as archive:
        rows = select(args, archive)
        print(f"Packing {len(rows)} textures", flush=True)
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
            tmp = Path(temp) / "artwork.mbh"
            hashes = write_pack(tmp, rows, archive, args.jobs)
            verify(tmp, hashes)
            os.replace(tmp, args.output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--png", type=Path, help="Local replacement PNG tree")
    choice.add_argument("--verify", type=Path, help="Check an existing MBH file instead of building")
    p.add_argument("--catalog", type=Path, default=ROOT / "data" / "textures.csv")
    p.add_argument(
        "--originals", type=Path, help="Local BMP, DDS and PNG tree for source alpha and overlays"
    )
    p.add_argument(
        "--translation", type=Path, help="Also prepare localized variants from the external ZIP"
    )
    p.add_argument("--menu", type=Path, help="Directory containing menu_bg.png and opt_bg.png")
    p.add_argument("--strict", action="store_true", help="Reject incomplete input trees")
    p.add_argument("--jobs", type=int, default=3, choices=range(1, 17))
    p.add_argument("--output", type=Path, default=ROOT / "local" / "assets" / "artwork.mbh")
    options = p.parse_args()
    if options.verify:
        verify(options.verify)
    else:
        build(options)
