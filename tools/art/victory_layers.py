import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .align_redraw import fit, projected

RES = Image.Resampling
S = 4

COL = Path("grp/win_AA/win_chara")

RED = Path("grp/win_AA/win_chara_red")


def read(p):
    with Image.open(p) as im:
        return im.convert("RGBA")


def validbox(im, threshold=125):
    a = np.array(im.getchannel("A"))
    mask = a >= threshold
    if not mask.any():
        raise ValueError("no pixels")
    return np.array(Image.fromarray(mask).getbbox())


def rgba(im):
    a = np.array(im)
    a[a[:, :, 3] < 6] = 0
    a[:, :, 3][a[:, :, 3] > 251] = 255
    return Image.fromarray(a)


def resize_ratio(raw, hd, n):
    if n == "2300":
        return (1100, 1100)
    g = math.gcd(*raw.size)
    w, h = raw.width // g, raw.height // g
    s = round(hd.height / h)
    return (w * s, h * s)


def place(orig, hd, n):
    size = resize_ratio(orig, hd, n)
    # Reposition the part of the image that is in the original camera crop.
    if n == "2300":
        # Original is a curtsy cut around the knee; earlier full-body image
        # extended well below the intended framing.
        clip = (126, 9, 897, 852)
        ref = (67, 76, 461, 512)
        ob = projected(ref, orig, size)
        return fit(hd, clip, ob, size)
    src = validbox(hd)
    target = validbox(orig)
    dest = np.array(projected(target, orig, size))
    if n in ("2502", "3000", "3010", "5101", "1900", "1901"):
        # Keep the rain, cropped strands, and two companion images registered.
        return hd if hd.size == size else hd.resize(size, RES.LANCZOS)
    if abs(src - dest).max() <= 4 and size == hd.size:
        return hd
    rw = (dest[2] - dest[0]) / (src[2] - src[0])
    rh = (dest[3] - dest[1]) / (src[3] - src[1])
    if rw / rh < 0.94 or rw / rh > 1.06:
        # Avoid compressing facial features if a few loose strands differ.
        new_width = (src[2] - src[0]) * rh * np.clip(rw / rh, 0.94, 1.06)
        center = (dest[0] + dest[2]) * 0.5
        left = max(0, min(size[0] - new_width, round(center - new_width * 0.5)))
        if dest[0] == 0:
            left = 0
        if dest[2] == size[0]:
            left = size[0] - new_width
        dest[0], dest[2] = round(left), round(left + new_width)
    result = fit(hd, src, dest, size)
    return result


def alpha_iou(a, b):
    y = np.array(a.getchannel("A")).astype("float32")
    z = cv2.resize(np.array(b.getchannel("A")).astype("float32"), a.size, interpolation=cv2.INTER_AREA)
    return round(float(np.minimum(y, z).sum() / np.maximum(y, z).sum()), 4)


def match_red(src, orig, reference, n):
    raw = np.array(orig)
    target = np.array(reference)
    if n in ("1900", "1901"):
        assert raw.shape == (512, 640, 4) and target.shape == (512, 512, 4)
        raw = raw[:, 27:539, :]
        assert np.array_equal(raw[:, :465, 3], target[:, :465, 3])
        scale = src.height / 512
        # The red texture window starts at native column 27 and cuts the far edge.
        src = src.resize(
            (src.height, src.height), RES.LANCZOS, box=(27 * scale, 0, 539 * scale, src.height)
        )
        curve = target[:, :, 3].max(0).astype("float32")
        assert np.all(curve[465:] >= 0) and curve[480] == 204 and curve[488] == 122
        curve[:465] = 255
        envelope = np.array(Image.fromarray(curve[None, :]).resize((src.width, 1), RES.BICUBIC))
        src.putalpha(
            Image.fromarray(
                np.rint(
                    np.array(src.getchannel("A")).astype(float) * np.clip(envelope, 0, 255) / 255
                ).astype("uint8")
            )
        )
    else:
        assert np.array_equal(raw[:, :, 3], target[:, :, 3])
    # Only the red channel is used. The game quantises to 52 even levels.
    use = target[:, :, 3] > 0
    vals = raw[use, :3].astype("int32")
    score = vals.max(1) + vals.min(1)
    lut = np.arange(511)
    red = (2 * ((510 - lut + 5) // 10)).astype("uint8")
    # The only ambiguous operation is rounding exact half steps. Where the
    # native file supplies a sample, use its majority rounding rule.
    counts = np.bincount(score * 256 + target[use, 0], minlength=511 * 256).reshape(511, 256)
    observed = counts.max(1) > 0
    red[observed] = counts.argmax(1)[observed]
    delta = np.abs(red[score].astype(int) - target[use, 0])
    assert delta.max() <= 2 and np.all(target[use, 1:3] == 0)
    a = np.array(src)
    m = a[:, :, :3].max(2).astype("uint16") + a[:, :, :3].min(2)
    a[:, :, 0] = red[m]
    a[:, :, 1:3] = 0
    a[a[:, :, 3] == 0] = 0
    assert a[:, :, 0].max() <= 102 and np.all((a[:, :, 0] % 2) == 0)
    return Image.fromarray(a), float(delta.mean())
