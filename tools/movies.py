"""Create silent MBV overlays from locally supplied video. No original files are changed."""

import argparse
import os
import shutil
import subprocess
import tempfile
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path

from formats import (
    FRAMES,
    HEADER,
    LOCK,
    MAX_BYTES,
    ROOT,
    SHOT,
    block,
    check_zip,
    digest,
    read_shots,
    require,
)

SOURCES = {
    "muji": ("muji_op.mpg", "19f38c3fcb8e1dc44e45c3636872b8323dc95e68bd34241568e881604d15f89a"),
    "mbac": ("mbac_op.mpg", "71d12e8c4737df67f5765a7011613cc12ef2e1cd8f1fccb905a8c8b2226bb4f0"),
    "mbaa": ("Movie/MBAA_OP.mpeg", "d00408dd1bf7b35650a365d33a32dde7a04c67e2eca0293f431b32288263c14c"),
    "ttl": ("dat/dat_m_ttl.d", "55da731fdbdf7ece47074c12840fa26911b81098092af496fe50b306354306fb"),
    "vs": ("dat/dat_m_vs.d", "469d2daf49b14e9150104390e760b2b41cb588bc3a15504ff1d8432014473ac1"),
}


@contextmanager
def clip_source(name, args, temp):
    rel, sha = SOURCES[name]
    if name in ("muji", "mbac"):
        require(args.translation, f"{name} requires --translation")
        check_zip(args.translation)
        src = temp / rel
        with zipfile.ZipFile(args.translation) as z, src.open("wb") as dst:
            with z.open(f"MBAACC_CN/releases/{LOCK['rev']}/common/base/movie/{rel}") as data:
                shutil.copyfileobj(data, dst)
    else:
        require(args.game, f"{name} requires --game")
        src = args.game / rel
    require(digest(src) == sha, f"Unsupported source version for {name}")
    yield src


def samples(frame):
    import numpy as np

    # Match the renderer's 20x15 luma grid on the 640x480 source frame.
    rgb = frame.to_ndarray(format="rgb24")
    require(rgb.shape == (480, 640, 3), "Expected a 640x480 source frame")
    dots = rgb[16::32, 16::32].astype(np.uint32)
    return ((dots @ np.array([77, 150, 29], dtype=np.uint32)) >> 8).astype(np.uint8).tobytes()


def decode(src, raw=None):
    import av
    import cv2

    refs = []
    with av.open(str(src)) as stream:
        for i, frame in enumerate(stream.decode(video=0)):
            refs.append(samples(frame))
            if raw is not None:
                ok, png = cv2.imencode(
                    ".png", frame.to_ndarray(format="bgr24"), [cv2.IMWRITE_PNG_COMPRESSION, 1]
                )
                require(ok, "PNG encoding failed")
                (raw / f"{i:05}.png").write_bytes(png.tobytes())
    return refs


def upscale(src, dest, exe):
    """Use a user-selected Real-ESRGAN installation with its own model directory."""
    exe = exe.resolve(strict=True)
    command = [
        str(exe),
        "-i",
        str(src),
        "-o",
        str(dest),
        "-n",
        "realesr-animevideov3",
        "-s",
        "3",
        "-f",
        "png",
        "-t",
        "640",
        "-j",
        "2:2:4",
    ]
    subprocess.run(command, cwd=exe.parent, check=True)


def encode_frame(path):
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    require(image is not None and image.shape == (1440, 1920, 3), f"Bad 3x frame {path}")
    ok, data = cv2.imencode(
        ".jpg",
        image,
        [
            cv2.IMWRITE_JPEG_QUALITY,
            94,
            cv2.IMWRITE_JPEG_SAMPLING_FACTOR,
            cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444,
        ],
    )
    require(ok and 0 < len(data) <= 8388608, f"Invalid JPEG at {path}")
    return data.tobytes()


def write_video(name, output, refs, sr, jobs):
    from hashlib import sha256

    from artwork import bounded_map

    count = FRAMES[name]
    require(len(refs) == count, "Unexpected frame count")
    rows = bytearray()
    seen = {}
    with output.open("wb") as out:
        out.seek(HEADER.size + count * SHOT.size)
        paths = (sr / f"{i:05}.png" for i in range(count))
        for i, jpeg in enumerate(bounded_map(encode_frame, paths, jobs)):
            h = sha256(jpeg).digest()
            if h not in seen:
                seen[h] = out.tell(), len(jpeg), zlib.crc32(jpeg)
                out.write(jpeg)
            rows.extend(SHOT.pack(*seen[h], refs[i]))
        length = out.tell()
        require(length <= MAX_BYTES, "MBV exceeds the x86 file size limit")
        out.seek(0)
        out.write(HEADER.pack(b"MBOP01\0\0", count, 1920, 1440, 312, length, zlib.crc32(rows)))
        out.write(rows)


def verify(path, name, refs=None):
    import cv2
    import numpy as np
    from artwork import bounded_map

    def check_image(entry):
        index, jpeg = entry
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        require(image is not None and image.shape == (1440, 1920, 3), f"Bad JPEG at {index}")

    seen = set()

    def frames(file):
        for index, row in enumerate(read_shots(file, path.stat().st_size, name)):
            if refs is not None:
                require(row[3] == refs[index], f"Sync samples differ at frame {index}")
            key = row[:3]
            if key not in seen:
                yield index, block(file, *key)
                seen.add(key)

    with path.open("rb") as file:
        for _ in bounded_map(check_image, frames(file), 4):
            pass
    print(
        f"Verified {name}, {FRAMES[name]} frames, {len(seen)} unique, SHA-256 {digest(path)}",
        flush=True,
    )


def run(args):
    import cv2

    cv2.setNumThreads(1)
    if not args.verify:
        args.output.mkdir(parents=True, exist_ok=True)
    for name in args.clips:
        target = args.output / (name + ".mbv")
        print("Checking" if args.verify else "Preparing", name, flush=True)
        if args.verify and not (args.translation or args.game):
            verify(target, name)
            continue
        with tempfile.TemporaryDirectory(dir=None if args.verify else args.output) as dirname:
            temp = Path(dirname).resolve()
            raw = None
            if args.upscaler and not args.verify:
                raw, sr = temp / "raw", temp / "sr"
                raw.mkdir()
                sr.mkdir()
            elif not args.verify:
                require(args.frames, "Pass --upscaler or --frames")
                sr = args.frames / name
            with clip_source(name, args, temp) as movie:
                refs = decode(movie, raw)
            require(len(refs) == FRAMES[name], "Unexpected frame count")
            if args.verify:
                verify(target, name, refs)
                continue
            if raw:
                upscale(raw, sr, args.upscaler)
            tmp = temp / target.name
            write_video(name, tmp, refs, sr, args.jobs)
            verify(tmp, name, refs)
            os.replace(tmp, target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="+", choices=list(FRAMES))
    parser.add_argument("--game", type=Path, help="Steam game folder for mbaa, ttl and vs")
    parser.add_argument("--translation", type=Path, help="External v2.2 Steam ZIP for muji and mbac")
    parser.add_argument("--output", type=Path, default=ROOT / "local" / "assets")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--upscaler", type=Path, help="Local realesrgan-ncnn-vulkan executable")
    mode.add_argument(
        "--frames", type=Path, help="Pre-scaled PNGs in a subfolder named after each clip"
    )
    mode.add_argument("--verify", action="store_true", help="Verify existing .mbv files in --output")
    parser.add_argument("--jobs", type=int, default=3, choices=range(1, 17))
    run(parser.parse_args())
