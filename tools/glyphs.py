"""Antialiased contour tracing and coverage fitting for 4x type."""

import aggdraw
import contourpy
import cv2
import numpy as np
from PIL import Image

S = 4


def contours(field, level, sz, ratio, roundness=0.14):
    paths = contourpy.contour_generator(z=field, line_type="Separate").lines(level)
    # A single compound path uses contour orientation to cut the counters in letters.
    ink = Image.new("L", sz, 0)
    pen = aggdraw.Draw(ink)
    path = aggdraw.Path()
    count = 0
    for p in paths:
        if len(p) < 4:
            continue
        p = cv2.approxPolyDP(p.astype("float32"), 0.064 * ratio, True).reshape(-1, 2)
        if len(p) < 3:
            continue
        count += 1
        p = ((p + 0.5) / ratio - 1) * S
        # Shorten handles at genuine corners and long straight edges.
        delta = np.roll(p, -1, axis=0) - p
        length = np.sqrt((delta * delta).sum(axis=1)) + 0.00001
        outgoing = delta / length[:, None]
        incoming = np.roll(outgoing, 1, axis=0)
        angle = np.clip((incoming * outgoing).sum(axis=1), 0, 1)
        width = np.minimum(length, np.roll(length, 1))
        handles = (incoming + outgoing) * (angle * width * roundness)[:, None]
        path.moveto(*p[0])
        for a, b, q in zip(
            (p + handles).tolist(),
            np.roll(p - handles, -1, axis=0).tolist(),
            np.roll(p, -1, axis=0).tolist(),
        ):
            path.curveto(*a, *b, *q)
        path.close()
    if count:
        pen.path(path, aggdraw.Brush("white"))
    pen.flush()
    return np.asarray(ink), count


def mask_trace(src, tiny=False, soft=False, edge=0, rigid=False):
    src = np.array(src, dtype=np.float32)
    h, w = src.shape
    if src.max() == src.min():
        return np.full((h * S, w * S), round(src[0, 0]), dtype="uint8"), 0
    comp = np.pad(src, 1, mode="constant", constant_values=edge)
    ratio = 2
    # This field is measured on a doubled grid to estimate junctions at a half-pixel
    # offset. It is used to recover vector paths, never placed into the output.
    m = cv2.resize(comp, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_CUBIC)
    m = np.clip(m, 0, 255)
    if rigid:
        levels = (100, 158)
    elif soft:
        levels = (18, 45, 78, 110, 143, 175, 207, 237)
    elif tiny:
        levels = (22, 56, 88, 121, 152, 180, 214, 236)
    else:
        levels = (68, 112, 151, 196)
    amounts = np.floor(np.linspace(0, 255, len(levels) + 1) + 0.5).astype("int32")
    out = np.zeros((h * S, w * S), dtype=np.uint16)
    count = 0
    for level, weight in zip(levels, np.diff(amounts)):
        if level >= m.max():
            continue
        layer, n = contours(m, level, (w * S, h * S), ratio, 0.07 if rigid else 0.155)
        out += layer.astype("uint16") * int(weight)
        count += n
    out = ((out.astype("uint32") + 127) // 255).astype("uint8")
    # Fit the coverage of the supersampled paths to the measured ink per source
    # pixel. Iterate only along outlines, and integrate at pixel centres. Dense
    # kanji and very fine italics need aperture preservation on both sides.
    mat = out.astype("float32") / 255
    coverage = src / 255
    for _ in range(2 if tiny else 1):
        avg = cv2.resize(mat, (w, h), interpolation=cv2.INTER_AREA)
        error = coverage - avg
        gain = mat * (1 - mat)
        norm = cv2.resize(gain, (w, h), interpolation=cv2.INTER_AREA)
        correction = np.clip(error / np.maximum(0.06, norm), -1.6, 1.6)
        change = cv2.resize(
            cv2.GaussianBlur(correction, (3, 3), 0.61), (w * S, h * S), interpolation=cv2.INTER_CUBIC
        )
        mat = np.clip(mat + change * gain * 0.60, 0, 1)
    # Regularize the tangent along continuous strokes without thickening isolated dots.
    if not tiny and not soft:
        for _ in range(2):
            blur = cv2.GaussianBlur(mat, (7, 7), 0.88)
            dx = cv2.Sobel(blur, cv2.CV_32F, 1, 0, ksize=3)
            dy = cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3)
            dxx = cv2.Sobel(mat, cv2.CV_32F, 2, 0, ksize=3)
            dyy = cv2.Sobel(mat, cv2.CV_32F, 0, 2, ksize=3)
            dxy = cv2.Sobel(mat, cv2.CV_32F, 1, 1, ksize=3)
            tang = (dy * dy * dxx - 2 * dx * dy * dxy + dx * dx * dyy) / (dx * dx + dy * dy + 0.12)
            mat = np.clip(mat + 0.046 * tang, 0, 1)
        mat = np.clip((mat - 0.5) * 1.34 + 0.5, 0, 1)
    # A single, smooth scalar correction controls total stroke weight.
    for _ in range(2):
        aperture = mat * (1 - mat)
        scale = np.clip((coverage.sum() * S * S - mat.sum()) / max(1, aperture.sum()), -0.42, 0.42)
        mat = np.clip(mat + aperture * scale, 0, 1)
    return np.rint(mat * 255).astype("uint8"), count
