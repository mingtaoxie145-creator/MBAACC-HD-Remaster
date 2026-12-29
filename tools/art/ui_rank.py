import aggdraw
import cv2
import numpy as np
from glyphs import mask_trace
from PIL import Image
from scipy.optimize import least_squares

from .paths import RAW

RES = Image.Resampling
S = 4


def letter_fit(src):
    a = src[:, :, 3].astype(np.float32) * np.median(src[:, :, :3], 2).astype(np.float32) / 255
    z = np.asarray(Image.open(RAW / "grp/nextstage_AA/nextstage03.png").convert("RGBA"))[
        :64, :, 3
    ].astype(np.float32)
    n, lo_value, s, c = cv2.connectedComponentsWithStats(np.uint8(z > 80))
    dst = np.zeros((64, 512), np.float32)
    transforms = []
    for k in np.argsort(c[1:, 0]) + 1:
        x, y, w, h, area = s[k]
        roi = z[:, x - 1 : x + w + 1]
        first = round((8.44 + x * 0.97) / 4)
        last = round((8.44 + (x + w) * 0.97) / 4)
        origin = (x - 1) * 0.97 + 8.44

        def fit(v):
            tx, ty, sx, sy = v
            return cv2.warpAffine(
                roi,
                np.array([[sx, 0, origin + tx], [0, sy, ty]], float),
                (512, 64),
                flags=cv2.INTER_CUBIC,
            )

        def obj(v):
            return (cv2.resize(fit(v), (128, 16), interpolation=cv2.INTER_AREA) - a)[
                :, first:last
            ].ravel()

        sol = least_squares(
            obj,
            [0.1, 0.2, 0.97, 0.955],
            bounds=([-2.0, -2.0, 0.91, 0.90], [2.0, 2.0, 1.04, 1.04]),
            diff_step=[0.4, 0.2, 0.002, 0.002],
        )
        transforms.append(sol.x)
        dst = np.maximum(dst, fit(sol.x))
    dst = np.clip(dst, 0, 255)
    print(
        np.abs(cv2.resize(dst, (128, 16), interpolation=cv2.INTER_AREA) - a).mean(),
        dst.sum() / (16 * a.sum()),
    )
    o = np.full((64, 512, 4), 255, np.uint8)
    small = cv2.resize(dst, (128, 16), interpolation=cv2.INTER_AREA)
    gain = cv2.GaussianBlur((a + 24) / (small + 24), (3, 3), 0.58)
    dst = np.minimum(
        255, dst * np.clip(cv2.resize(gain, (512, 64), interpolation=cv2.INTER_CUBIC), 0.58, 1.14)
    )
    o[:, :, 3] = np.rint(np.minimum(255, dst * (a.sum() * 16 / dst.sum())))
    return o


def draw_microtext(a):
    h, w = a.shape[:2]
    o = np.full((h * S, w * S, 4), 255, np.uint8)
    o[:, :, 3] = 0
    ink = np.median(a[:, :, :3], 2) * a[:, :, 3] / 255
    n = 0
    for top in range(0, h, 24):
        for left in range(0, w, 100):
            y = max(0, top - 3)
            x = max(0, left - 3)
            field = ink[y : top + 27, x : left + 103]
            if not field.any():
                continue
            patch, m = mask_trace(field, tiny=True)
            n += m
            tile = o[top * S : (top + 24) * S, left * S : (left + 100) * S, 3]
            ty = (top - y) * S
            tx = (left - x) * S
            tile[:] = patch[ty : ty + tile.shape[0], tx : tx + tile.shape[1]]
    clear = o[:, :, 3] == 0
    o[clear, :3] = np.repeat(np.repeat(a[:, :, :3], S, 0), S, 1)[clear]
    return o, f"{n} overlapping subpixel script contours, opaque white ink in source coverage"


def draw_type(a, name):
    if name == "nextstage02":
        return letter_fit(
            a
        ), "Fit nine matching title glyphs individually from nextstage03 to fine lettering"
    if name.startswith("rd_"):
        return draw_microtext(a)

    h, w = a.shape[:2]
    o = np.zeros((h * S, w * S, 4), np.uint8)
    if name.startswith("rank_title01"):
        o[:, :, :3] = 255
        start = 0 if name.endswith("1") else 55
        o[5 * S : 7 * S, start * S :, 3] = 36
        o[36 * S : 38 * S, start * S :, 3] = 36
        o[44 * S : 46 * S, :, 3] = 255
        n = 0
        if start:
            alpha, n = mask_trace(np.minimum(a[:40, :55, 3].astype(float) * 255 / 36, 255))
            o[: 40 * S, : 55 * S, 3] = np.rint(alpha.astype(float) * 36 / 255)
        return o, f"3 measured vector rules with matching seam opacity, {n} ornament paths"
    thin = name.startswith("rd_") or name == "nextstage02"
    soft = name in ("nextstage01", "nextstage03")
    net = name.startswith("net_")
    alpha = a[:, :, 3].astype(np.float32)
    A, n = mask_trace(alpha, tiny=thin, soft=soft or net)
    if net:
        ink, m = mask_trace(a[:, :, 0].astype(float) * 255 / 230)
        f = ink.astype(float) / 255
        o[:, :, 0] = np.rint(230 * f)
        o[:, :, 1] = np.rint(40 + 190 * f)
        o[:, :, 2] = 230
    elif name.startswith(("rank_", "map_")):
        ink, m = mask_trace(np.median(a[:, :, :3], axis=2) * alpha / 255.0)
        A = np.maximum(A, ink)
        o[:, :, :3] = np.rint(255.0 * ink.astype(float) / np.maximum(A, 1))[:, :, None]
    else:
        m = 0
        o[:, :, :3] = 255
        if soft:
            A = np.uint8(np.rint(cv2.GaussianBlur(A.astype(float), (13, 13), 1.7)))
        if name == "nextstage03":
            A[: 64 * S], m = mask_trace(alpha[:64])
        if thin:
            # Low intensity flecks of the scripted symbols still have visible strokes.
            p = alpha * np.median(a[:, :, :3], axis=2) / 255
            A, m = mask_trace(p, tiny=True)
    o[:, :, 3] = A
    clear = A == 0
    o[clear, :3] = np.repeat(np.repeat(a[:, :, :3], S, 0), S, 1)[clear]
    return o, f"{n + m} cubic outline and face paths, measured source palette"


points = np.array(
    [
        (305, 126),
        (209, 148),
        (371, 163),
        (300, 176),
        (205, 194),
        (146, 198),
        (251, 202),
        (357, 218),
        (248, 256),
        (308, 254),
        (164, 260),
        (97, 274),
        (205, 293),
        (99, 301),
        (347, 308),
        (270, 311),
        (101, 352),
        (190, 347),
        (306, 353),
        (254, 405),
        (434, 225),
    ],
    float,
)

links = [
    (2, 0),
    (6, 3),
    (7, 2),
    (7, 3),
    (7, 6),
    (8, 5),
    (8, 6),
    (9, 6),
    (9, 7),
    (9, 8),
    (10, 5),
    (10, 6),
    (10, 8),
    (12, 8),
    (12, 10),
    (13, 10),
    (13, 11),
    (14, 7),
    (14, 8),
    (14, 9),
    (15, 8),
    (15, 12),
    (15, 14),
    (17, 10),
    (17, 12),
    (17, 15),
    (18, 15),
    (19, 15),
]


def draw_map(a):
    # Recover just the original aerial backdrop underneath the antialiased route edges.
    mask = np.zeros(a.shape[:2], np.uint8)
    for i, j in links:
        cv2.line(mask, tuple(points[i].astype(int)), tuple(points[j].astype(int)), 255, 8)
    for pt in points:
        cv2.circle(mask, tuple(pt.astype(int)), 11, 255, -1)
    base = cv2.inpaint(a[:, :, :3], mask, 3, cv2.INPAINT_NS)
    o = Image.fromarray(base).resize((2048, 2048), RES.BICUBIC)
    d = aggdraw.Draw(o)
    for color, width in [((0, 0, 0), 6.6), ((132, 134, 132), 3.15)]:
        for i, j in links:
            coords = tuple(np.r_[points[i], points[j]] * S)
            d.line(coords, aggdraw.Pen(color, width * S))
    for x, y in points:
        for color, r in [((0, 0, 0), 9.55), ((57, 60, 57), 7.48)]:
            d.ellipse(tuple(np.array([x - r, y - r, x + r, y + r]) * S), aggdraw.Brush(color))
    d.flush()
    alpha, n = mask_trace(a[:, :, 3], rigid=True)
    o.putalpha(Image.fromarray(alpha))
    return (
        np.array(o),
        f"21 concentric markers, 28 dual-stroke route links, {n} silhouette paths over retained aerial ground",
    )
