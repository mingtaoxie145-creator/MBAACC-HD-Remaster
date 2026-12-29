from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .align_redraw import bbox
from .paths import OUT, RAW
from .rebuild_logos import trace

RES = Image.Resampling
S = 4


def pair(p):
    return np.array(Image.open(RAW / p).convert("RGBA")), np.array(Image.open(OUT / p).convert("RGBA"))


def face(f):
    return str(Path("story/st_face/st_face" + f + ".png"))


def hood(dark=True):
    p = face("06_06")
    base = face("06_02")
    target, _ = pair(p)
    ref, source = pair(base)
    assert np.array_equal(ref[:, :, 3], target[:, :, 3])
    w = source.shape[1]
    start = Image.fromarray(source)
    left, t, r, b = bbox(start)
    scale = (235 - 21) * w / (r - left) / 256
    xy = (round(w / 2 - (left + r) * scale / 2), round(w * 56 / 256 - t * scale))
    aligner = Image.new("RGBA", start.size)
    aligner.paste(start.resize((round(w * scale),) * 2, RES.LANCZOS), xy)
    source = np.array(aligner)
    source[source[:, :, 3] < 4] = 0
    source[:, :, 3][source[:, :, 3] > 250] = 255
    if not dark:
        return (
            base,
            OUT / base,
            Image.fromarray(source),
            "Original hood width and top alignment restored. Matching 06_06 dark variant derived from this image.",
            None,
        )
    # Recover the exact original black-to-color blend at each scanline.
    a = ref[:, :, :3].astype("float32") - 10
    b = target[:, :, :3].astype("float32") - 10
    wt = (ref[:, :, 3:] > 160) & (np.abs(a) > 35)
    z = np.where(wt, a, 0)
    r = (z * b).sum((1, 2)) / np.maximum(1, (z * z).sum((1, 2)))
    r = np.maximum.accumulate(np.clip(r, 0, 1))
    print(
        "dark fit",
        np.percentile(np.abs(b - a * r[:, None, None])[ref[:, :, 3] == 255], [50, 95, 99, 100]),
        "end",
        r[-1],
    )
    yy = (np.arange(source.shape[0]) + 0.5) * len(r) / source.shape[0] - 0.5
    curve = np.interp(yy, np.arange(len(r)), r)
    dest = source.copy()
    dest[:, :, :3] = (
        np.rint(10 + (source[:, :, :3].astype(float) - 10) * curve[:, None, None])
        .clip(0, 255)
        .astype("uint8")
    )
    dest[dest[:, :, 3] == 0] = 0
    return (
        p,
        OUT / base,
        Image.fromarray(dest),
        "Raw alpha matches 06_02 exactly. Registered to its updated width. Original dark blend recovered at each scanline.",
        None,
    )


def black_matte():
    p = str(Path("grp/vsdemo_AA/vs_cut/vs_cut16.png"))
    ref, old = pair(p)
    h, w = old.shape[:2]
    # The original top is completely black. Solid black was incorrectly removed by
    # early matting. Restore the silhouette using the original contour, including
    # holes, the wispy tufts, and the separate, very low-alpha horizontal vapour.
    A = np.pad(ref[:, :, 3] / 255, 2, mode="edge")
    contour = trace(A.astype("float32"), eps=0.11, levels=(0.42, 0.58))[8:-8, 8:-8]
    hd = cv2.resize(contour, (w, h), interpolation=cv2.INTER_AREA)
    opacity = np.clip(
        cv2.resize(ref[:, :, 3].astype("float32") / 255, (w, h), interpolation=cv2.INTER_CUBIC), 0, 1
    )
    # Restrict the soft matte to the original unoccluded vapor.
    x, y = (np.arange(w) + 0.5) * 256 / w, (np.arange(h) + 0.5) * 512 / h
    vapor = np.clip((x[None, :] - 195) / 8, 0, 1) * np.clip((y[:, None] - 133) / 24, 0, 1)
    alpha = np.maximum(hd, vapor * opacity * (1 - hd))
    # Keep accepted ribbons, strands, and mist. Composite the erroneously
    # semi-transparent interior over the original black.
    arr = old[:, :, :3].astype("float32")
    cover = old[:, :, 3].astype("float32") / 255
    shade = np.clip((y[:, None] - 137) / 25, 0, 1)
    interior = arr * cover[:, :, None] * shade[:, :, None]
    # Right mist has a distinct low alpha. Its solid portion is behind the hair.
    tint = (
        np.clip((arr.mean(2) - 72) / 117, 0, 1)
        * np.clip((x[None, :] - 184) / 18, 0, 1)
        * np.clip((320 - y[:, None]) / 28, 0, 1)
    )
    interior *= 1 - 0.926 * tint[:, :, None]
    dark = np.clip((y[:, None] - 227) / 145, 0, 1)
    interior *= 0.86 + 0.04 * dark[:, :, None]
    col = interior * hd[:, :, None] + arr * (1 - hd[:, :, None])
    out = np.dstack((np.clip(np.rint(col), 0, 255), np.rint(alpha * 255))).astype("uint8")
    out[out[:, :, 3] == 0] = 0
    print(
        "16",
        out.shape,
        Image.fromarray(out).getbbox(),
        abs(
            cv2.resize(out[:, :, 3], (256, 512), interpolation=cv2.INTER_AREA).astype(float)
            - ref[:, :, 3]
        ).mean(),
    )
    assert out[140:420, 50:650, 3].mean() > 241 and out[300:400, 80:620, :3].max() == 0
    return (
        p,
        OUT / p,
        Image.fromarray(out),
        "Reinstated alpha on missing solid black head, recovered the low-opacity tail of the separate mist, retained HD lower art.",
        None,
    )
