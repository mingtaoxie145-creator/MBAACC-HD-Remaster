from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .rebuild_logos import trace
from .restore_var import pair

RES = Image.Resampling
S = 4


tones = {
    0: [(16, 6), (55, 43), (94, 73), (132, 102), (158, 106)],
    2: [(14, 5), (65, 61), (125, 102), (176, 106)],
    3: [(24, 10), (39, 36), (99, 96), (112, 101), (146, 105)],
    4: [(15, 5), (48, 35), (82, 59), (120, 85), (130, 102), (168, 106)],
    5: [(16, 6), (44, 34), (87, 82), (165, 101), (198, 106)],
    6: [(22, 8), (45, 37), (91, 85), (124, 104), (180, 106)],
    7: [(18, 7), (44, 37), (71, 61), (118, 99)],
    9: [(13, 4), (31, 28), (102, 96), (110, 102)],
    10: [(31, 31), (85, 74), (116, 101)],
    11: [(16, 5), (57, 38), (104, 74), (146, 103), (180, 107)],
    12: [(5, 2), (109, 98), (115, 102)],
    13: [(8, 3), (86, 79), (109, 104)],
    14: [(22, 7), (52, 33), (83, 68), (115, 73), (145, 80), (178, 101), (190, 105)],
    15: [(13, 5), (46, 37), (74, 55), (127, 101)],
    17: [(30, 13), (78, 73), (116, 103), (142, 105)],
    18: [(13, 6), (34, 28), (98, 92), (113, 104), (134, 106)],
    19: [(16, 9), (84, 62), (147, 102), (158, 106)],
    20: [(6, 3), (98, 96), (116, 104)],
    22: [(14, 5), (98, 89), (148, 103)],
    23: [(8, 4), (102, 99), (125, 104), (134, 106)],
    25: [(5, 2), (38, 33), (68, 67), (122, 102)],
    29: [(12, 4), (46, 38), (86, 59), (118, 103), (128, 106)],
    30: [(17, 6), (34, 30), (101, 97), (118, 103), (130, 106)],
    31: [(8, 3), (35, 31), (143, 100), (151, 104)],
    32: [(10, 5), (70, 41), (132, 68), (181, 95), (196, 106)],
    33: [(6, 3), (42, 38), (83, 64), (101, 72), (149, 104)],
    34: [(24, 7), (58, 33), (112, 72), (150, 97), (168, 105)],
    35: [(16, 5), (69, 54), (84, 69), (103, 86), (164, 102), (172, 105)],
    51: [(28, 12), (118, 99), (149, 105)],
}

zones = {
    0: [(0, 64, 256, 512)],
    2: [(0, 268, 256, 512)],
    3: [(122, 0, 256, 512)],
    4: [(0, 0, 256, 512)],
    6: [(0, 0, 256, 512)],
    7: [(0, 0, 256, 297)],
    9: [(130, 198, 256, 427)],
    10: [(0, 0, 256, 512)],
    11: [(103, 213, 256, 480)],
    12: [(0, 379, 256, 512)],
    14: [(0, 176, 256, 512)],
    15: [(180, 38, 256, 275)],
    17: [(162, 0, 256, 155)],
    18: [(180, 0, 256, 316)],
    19: [(180, 0, 256, 292), (0, 443, 256, 512)],
    22: [(0, 310, 256, 512)],
    23: [(0, 318, 256, 512)],
    25: [(226, 186, 256, 349)],
    30: [(0, 0, 256, 512)],
    31: [(0, 0, 256, 512)],
    32: [(0, 0, 256, 512)],
    33: [(160, 0, 256, 255)],
    34: [(0, 0, 256, 512)],
    35: [(0, 0, 256, 512)],
    51: [(69, 127, 256, 344)],
}


def alpha_from_raw(a, w, h):
    r = np.pad(a[:, :, 3].astype("float32") / 255, 2, mode="edge")
    s = trace(r, eps=0.13, levels=(0.41, 0.59))[8:-8, 8:-8]
    return cv2.resize(s, (w, h), interpolation=cv2.INTER_AREA).clip(0, 1)


def matte(j, a, b):
    old = b[:, :, 3].astype("float32") / 255
    old[old < 0.016] = 0
    old[old > 0.98] = 1
    if j not in zones:
        return old, old
    h, w = old.shape
    x = (np.arange(w, dtype="float32")[None, :] + 0.5) * 256 / w
    y = (np.arange(h, dtype="float32")[:, None] + 0.5) * 512 / h
    native = alpha_from_raw(a, w, h)
    low = cv2.resize(old, (256, 512), interpolation=cv2.INTER_AREA)
    gap = (a[:, :, 3] >= 90) & (low < 0.62)
    count, parts, stats, ctr = cv2.connectedComponentsWithStats(gap.astype("uint8"))
    gate = np.zeros((512, 256), bool)
    for left, t, r, d in zones[j]:
        gate[t:d, left:r] = True
    take = gate.copy() & False
    for k in range(1, count):
        m = parts == k
        if stats[k, 4] < 95 or (m & gate).sum() < stats[k, 4] * 0.39:
            continue
        values = a[m, :3].max(1)
        if np.median(values) > 12 and not (j == 19 and np.median(values) < 28):
            continue
        if j == 0 and stats[k, 4] < 350:
            continue
        if j == 23 and stats[k, 4] < 1600:
            continue
        take[m] = True
    # A small expansion catches the two antialiased edges, then their actual
    # subpixel coverage is taken from the corresponding high-resolution matte.
    take = cv2.dilate(take.astype("float32"), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    take = cv2.resize(take, (w, h))
    if j in (31, 32, 4, 6):
        take.fill(1.0)
    if j == 23:
        # Bring the black underlay in under the new jawline. Feather the horizontal
        # offset to zero well before the lower taper, keeping the strand untouched.
        X = x + np.clip((378.0 - y) / 38.0, 0, 1) * 7
        yy = np.broadcast_to(y, (h, w))
        native = cv2.remap(native, X * w / 256 - 0.5, yy * h / 512 - 0.5, cv2.INTER_LINEAR)
        take *= y > 331
    if j == 30:
        # Align the mobile outer edge of the thin strand with the existing ink
        # using the measured displacement under the eye. Do not move any HD pixels.
        from scipy.interpolate import PchipInterpolator

        displ = PchipInterpolator(
            [0, 218, 244, 258, 276, 289, 304, 328, 354, 512], [0, 0, 5, 8, 8, 6, 3, 1, 0, 0]
        )(y[:, 0]).astype("float32")
        shift = displ[:, None] * np.clip((x - 124) / 26, 0, 1)
        native = cv2.remap(
            native,
            (x + shift) * w / 256 - 0.5,
            np.broadcast_to(y * h / 512 - 0.5, (h, w)),
            cv2.INTER_LINEAR,
        )
        take = np.maximum(take, (shift > 0).astype("float32"))
    if j == 51:
        take *= x < 141
    add = take * native
    new = np.maximum(old, add)
    if j in (12, 18, 22, 31, 32):
        # Remove only the spurious dark or black fill in the original air gaps.
        # 12 has a slightly displaced amber tuft, start inside the black region.
        clip = (y > 386) if j == 12 else np.ones_like(old, dtype=bool)
        if j == 12:
            clip = clip & ((x < 165) | (y > 403))
        if j == 18:
            clip = (y > 305) & (x > 203)
        if j == 22:
            # Protect the floating HD lock on the right together with its own contour.
            # The new gaps on the left are entirely enclosed by outlined hair.
            # Pick the central and inner gaps in the original mask by connectivity.
            _, labs, stats, _ = cv2.connectedComponentsWithStats((native < 0.5).astype("uint8"))
            keep = [
                k
                for k, (left, u, r, d, count) in enumerate(stats)
                if k
                and u > 300 * h / 512
                and left < 138 * w / 256
                and left + r < 155 * w / 256
                and count > 700
            ]
            clip = cv2.dilate(np.isin(labs, keep).astype("uint8"), np.ones((3, 3), "uint8")).astype(
                bool
            )
            # The large exterior shape loops back to form an isolated strand at its tip.
            under = (y > 388) & (
                x
                < np.interp(
                    y, [388, 413, 425, 445, 460, 471, 481, 512], [98, 100, 103, 108, 101, 96, 96, 96]
                )
            )
            clip |= under
            # Extend the original fine black strand separately where the HD plate ends.
            new = np.where((x > 143) & (y > 435), np.maximum(old, native), new)
        if j == 31:
            clip = y > 180
        if j == 32:
            clip = (y > 129) & (x > 173)
        new = np.where(clip, native, new)
        if j == 12:
            # The hand-inked amber tip has a finer outer contour than the native one.
            # Keep its existing opaque pixels including the HD ink margin.
            tip = (x > 209) & (y > 393) & (y < 451) & (b[:, :, :3].max(2) > 34) & (old > 0.08)
            protect = cv2.dilate(
                tip.astype("float32"), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
            )
            # Vary the final few pixels of alpha on the tapered black end.
            protect *= np.clip((451.0 - y) / 12.0, 0, 1)
            new = np.maximum(new, old * protect)
    # Fine air gaps from stray alpha in the original HD cutouts are visible when
    # the texture is placed over the blue stage transition.
    if j in (0, 14, 19, 33):
        count, parts, stats, ctr = cv2.connectedComponentsWithStats((new < 0.5).astype("uint8"))
        selected = parts == 0
        selected[:] = False
        for k in range(1, count):
            left, u, r, d, area = stats[k]
            if left < 1 or u < 1 or left + r >= w or u + d >= h or area > 3500:
                continue
            m = parts == k
            if np.mean(native[m]) > 0.98:
                selected[m] = True
        new = np.maximum(new, native * cv2.dilate(selected.astype("float32"), np.ones((7, 7), "uint8")))
    # Suppress the grey dust left by the old export, retain the true soft contours.
    new[new < 0.008] = 0
    new[new > 0.992] = 1
    return old, new


def eye_strength(j, a, b):
    # Exempt only existing iris light and saturated pupils. Vanilla VS faces
    # use a much darker palette than the colour in the eyes.
    h, w = b.shape[:2]
    emi = (a[:, :, :3].max(2) > 125) & (a[:, :, 3] > 140)
    if emi.sum() == 0:
        return np.zeros((h, w), "float32")
    dist = cv2.distanceTransform((~emi).astype("uint8"), cv2.DIST_L2, 5)
    spot = cv2.resize(np.clip((22.0 - dist) / 13.0, 0, 1), (w, h))
    R, G, B = b[:, :, :3].astype("float32").transpose(2, 0, 1)
    cmin = np.minimum(R, np.minimum(G, B))
    cmax = np.maximum(R, np.maximum(G, B))
    sat = cmax - cmin
    # Exclude matte skin and cloth using both the location and chroma.
    if j in (2, 3, 5, 7, 14, 15, 19, 22, 29, 30):
        sat = np.maximum(B, G) - R
    if j in (11, 17, 18, 20, 23, 51):
        sat = R - np.maximum(G, B)
    if j in (0,):
        sat = B - G
    if j in (4, 6, 34, 35):
        sat = np.maximum(B - R, R - B)
    chrom = np.clip((sat - 26.0) / 32, 0, 1)
    light = np.clip((cmax - 100) / 38, 0, 1)
    white = np.clip((cmin - 177) / 46, 0, 1)
    val = (1.0 - (1.0 - light * chrom) * (1.0 - white)) * spot
    return val


def grade(j, a, b):
    rgb = b[:, :, :3].astype("float32")
    m = b[:, :, :3].max(2)
    crv = [(0, 0)] + tones[j]
    crv += [(255, crv[-1][1] + (255 - crv[-1][0]) * 0.18)]
    q = np.arange(256)
    curve = np.interp(q, *zip(*crv)) / np.maximum(1, q)
    v = curve.astype("float32")[m]
    iris = eye_strength(j, a, b)
    weight = {12: 0.84, 14: 0.78, 34: 0.78, 35: 0.88}.get(j, 1.0)
    v += iris * (weight - v)
    return rgb * v[:, :, None]


def metric(a, b):
    f = cv2.resize(b, (256, 512), interpolation=cv2.INTER_AREA)
    err = np.abs(a.astype("float32") - f)
    ma = (a[:, :, 3] > 225) & (f[:, :, 3] > 225) & (a[:, :, :3].max(2) < 122)
    return [
        round(float(err[:, :, 3].mean()), 2),
        round(float(err[ma, :3].mean()), 2),
        round(float(np.percentile(f[ma, :3].max(1), 93)), 2),
    ]


def render(j):
    p = str(Path("grp/vsdemo_AA/vs_cut") / f"vs_cut{j:02d}.png")
    a, b = pair(p)
    assert a.shape == (512, 256, 4) and b.shape[0] == b.shape[1] * 2
    c, d = matte(j, a, b)
    rgb = grade(j, a, b)
    rgb *= np.minimum(1.0, c / np.maximum(d, 0.0001))[:, :, None]
    out = np.rint(np.dstack((rgb, d * 255))).clip(0, 255).astype("uint8")
    out[out[:, :, 3] == 0] = 0
    assert out[:, :, 3].max() == 255 and out[:, :, 3].min() == 0
    return p, a, b, out
