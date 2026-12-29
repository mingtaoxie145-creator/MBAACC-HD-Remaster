import aggdraw
import contourpy
import cv2
import numpy as np
from PIL import Image

from .align_cards import BOTTOM, TOP

RES = Image.Resampling
S = 4


def byte(x):
    return np.clip(x + 0.5, 0, 255).astype(np.uint8)


def cut_paths(field, level):
    paths = field.lines(level)
    compound = aggdraw.Path()
    for p in paths:
        # Fit closed polygons in original pixel corner coordinates.
        if len(p) < 4:
            continue
        p = cv2.approxPolyDP(p.astype(np.float32), 0.102, True).reshape(-1, 2)
        if len(p) < 3:
            continue
        poly = ((p - 3.5) * 2).tolist()
        compound.moveto(*poly[0])
        for x, y in poly[1:]:
            compound.lineto(x, y)
        compound.close()
    return compound


def ink(v, levels):
    # Estimate the local foreground/background pair and trace the ink
    # transition through the midpoint of each locally contrasting edge.
    h, w = v.shape
    plane = cv2.resize(np.pad(v, 1, "edge"), None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    lo = cv2.erode(plane, k).clip(0, 255)
    hi = cv2.dilate(plane, k).clip(0, 255)
    c = np.clip((hi - lo - 26) / 96, 0, 1)
    plane = np.clip(plane + (plane - (hi + lo) * 0.5) * c * 1.1, lo, hi)
    contours = contourpy.contour_generator(z=np.pad(plane, 2, constant_values=-2))
    output = np.zeros((h * S, w * S), np.float32)
    for level in levels:
        layer = Image.new("L", (w * S, h * S))
        pen = aggdraw.Draw(layer)
        pen.path(cut_paths(contours, level), None, aggdraw.Brush("white"))
        pen.flush()
        output += np.asarray(layer) / float(len(levels))
    # Compensate gradual light and colour changes between optical layers.
    error = v - cv2.resize(output, (w, h), interpolation=cv2.INTER_AREA)
    error = cv2.GaussianBlur(error, (5, 5), 0.65)
    output += cv2.resize(error, (w * S, h * S), interpolation=cv2.INTER_LINEAR)
    return output


def panel(a, old, emblem=False):
    h, w = a.shape[:2]
    # Suppress scan noise when finding the lettering, retaining the
    # original textured backing beneath untouched dark gaps.
    levels = (
        (11, 32, 53, 74, 96, 117, 138, 159, 181, 202, 223, 244)
        if emblem
        else (25, 54, 84, 112, 142, 170, 200, 229)
    )
    hard = np.max(a.astype(np.int16), axis=2)
    high = cv2.dilate(hard, np.ones((5, 5), np.uint8))
    low = cv2.erode(hard, np.ones((5, 5), np.uint8))
    k = np.clip((high - low - (29 if emblem else 54)) / (60 if emblem else 84), 0, 1)
    if not emblem:
        k *= np.clip((high - 125) / 70, 0, 1)
    matte = cv2.resize(k.astype(np.float32), None, fx=S, fy=S, interpolation=cv2.INTER_LINEAR)
    matte = cv2.GaussianBlur(matte, (5, 5), 1.0)
    result = old.copy()
    for c in range(3):
        v = a[:, :, c].astype(np.float32)
        traced = ink(v, levels)
        z = old[:, :, c].astype(np.float32)
        # Remove false bands inside gradual highlights and halos by using
        # vector corrections only on the high-contrast parts of each ink.
        detail = cv2.dilate(v, None) - cv2.erode(v, None)
        wgt = cv2.resize(np.clip((detail - 10) / 80, 0, 1), None, fx=S, fy=S) * matte
        wgt = cv2.GaussianBlur(wgt, (5, 5), 1.0)
        result[:, :, c] = byte(traced * wgt + z * (1 - wgt))
    return result


def ruler(a):
    # A single opaque hairline, optionally with a colour fade.
    x = np.arange(len(a))
    return byte(
        np.stack(
            [np.interp((np.arange(len(a) * S) + 0.5) / S - 0.5, x, channel) for channel in a.T], axis=-1
        )
    )


def compose(a, previous, default):
    out = previous.copy()
    if default:
        spans = [(140, 580, True)]
    else:
        spans = [(26, 78, True), (342, 713, False)]
    for t, b, emblem in spans:
        x0, x1 = 7, 153
        block = a[t:b, x0:x1].copy()
        key = (block[:, :, 0].astype(int) - block[:, :, 1] > 115).sum(1) > 40
        rules = np.flatnonzero(key)
        if len(rules):
            # Remove the separators from the contours to prevent them
            # intersecting adjacent letters; repaint as single ruled bands.
            for y in rules:
                if 0 < y < len(block) - 1:
                    use = (block[y, :, 0] > block[y, :, 1].astype(int) + 12) & (block[y, :, 1] < 115)
                    block[y, use] = ((block[y - 1, use].astype(int) + block[y + 1, use]) / 2).astype(
                        "uint8"
                    )
        region = previous[t * S : b * S, x0 * S : x1 * S]
        out[t * S : b * S, x0 * S : x1 * S] = panel(block, region, emblem)
        for y in rules:
            out[(t + y) * S : (t + y + 1) * S, x0 * S : x1 * S] = ruler(a[t + y, x0:x1])
    for pad in (2, 6):
        for y in (pad, 719 - pad):
            out[y * S : (y + 1) * S, pad * S : (160 - pad) * S] = ruler(a[y, pad : 160 - pad])
        for x in (pad, 159 - pad):
            for t, b in [(pad, 720 - pad)] if default else [(pad, TOP), (BOTTOM, 720 - pad)]:
                out[t * S : b * S, x * S : (x + 1) * S] = ruler(a[t:b, x])[:, None, :]
    if not default:
        assert np.array_equal(out[TOP * S : BOTTOM * S], previous[TOP * S : BOTTOM * S])
    return out
