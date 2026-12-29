import functools

import aggdraw
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .paths import OUT, RAW, font_dir
from .rebuild_card_ui import byte

RES = Image.Resampling
S = 4


def rules(a):
    return np.flatnonzero(
        ((a[:, :, 0].astype(int) - a[:, :, 1] > 115).sum(1) > 40) & (np.arange(720) > 395)
    )


def locate(b):
    # Infer the arrow silhouette before the first button from components.
    r, g, bl = b.astype("int16").transpose(2, 0, 1)
    bright = (r > 170) & (g - r < 10) & (bl - r < 15)
    regs = cv2.connectedComponentsWithStats(bright.astype("uint8"))[2][1:]
    for x, y, w, h, c in sorted(regs.tolist()):
        if x > 88 or h < 15 or h > 24 or w < 5 or w > 36 or c < 42:
            continue
        if np.count_nonzero((r[y : y + h, x : x + w] - g[y : y + h, x : x + w] > 120)) < 20:
            continue
        if w <= 9:
            if not any(x2 in [x + 11, x + 12, x + 13] and h2 >= 15 for x2, y2, w2, h2, c2 in regs):
                continue
            return ("dd", x, y, w, h)
        if w < 17:
            continue
        q = r[y : y + h, x : x + w] - g[y : y + h, x : x + w]
        if w >= 29:
            typ = "half"
        elif w >= 23:
            typ = "zig"
        else:
            typ = "quarter"
        # The red centre of mass at the lower end of a left-hand curve is on the right.
        if typ == "quarter":
            right = q[:, 0:4].sum() > q[:, -4:].sum()
        elif typ == "zig":
            right = np.argmax(q[-2:].sum(0)) > w // 2
        else:
            right = np.argmax(bright[y : y + 3, x : x + w].sum(0)) > w // 2
        return (typ + ("R" if right else "L"), x, y, w, h)
    return None


@functools.lru_cache(None)
def templates():
    def patch(n, y, x):
        p = RAW / f"apm_com/eng/apm_com_{n}.png"
        return np.asarray(Image.open(p).convert("RGB"))[y - 8 : y + 8, x - 8 : x + 8].copy()

    return {
        "D": patch("51_1p_0", 622, 135),
        "A": patch("00_1p_0", 455, 92),
        "B": patch("00_1p_0", 455, 113),
        "C": patch("00_1p_0", 455, 135),
    }


def buttons(b):
    result = []
    for c, temp in templates().items():
        quality = cv2.matchTemplate(b, temp, cv2.TM_CCOEFF_NORMED)
        val, peak, loc, xy = cv2.minMaxLoc(quality)
        if peak > 0.60:
            result.append((peak, c, xy[0] + 8, xy[1] + 8))
    keep = []
    for item in sorted(result, reverse=True):
        if all(abs(item[2] - x[2]) > 12 for x in keep):
            keep.append(item)
    return sorted(keep, key=lambda k: k[2])


@functools.lru_cache(None)
def lettering(text, width, height, font="arialbi"):
    f = ImageFont.truetype(font_dir + font + ".ttf", 160)
    m = Image.new("L", (5000, 260))
    dr = ImageDraw.Draw(m)
    dr.text((32, 1), text, 255, font=f)
    m = m.crop(m.getbbox()).resize((round(width * S), round(height * S)), Image.Resampling.LANCZOS)
    return np.asarray(m, dtype="float32") / 255


def stamp(out, x, y, mask, fill):
    x, y = round(x * S), round(y * S)
    dest = out[y : y + mask.shape[0], x : x + mask.shape[1]]
    dest[:] = byte(dest + (np.asarray(fill, dtype=float) - dest) * mask[:, :, None])


def label(out, text, x, y, w, h, fill, stroke, thick, font="arialbi"):
    ink = lettering(text, w, h, font)
    b = int(round(thick * S))
    if b:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * b + 1, 2 * b + 1))
        outer = cv2.dilate(np.pad(ink, b), k)
        stamp(out, x - b / S, y - b / S, outer, stroke)
    stamp(out, x, y, ink, fill)


@functools.lru_cache(None)
def key_art(c):
    u = (np.arange(24 * S) + 0.5) / S - 12
    x, y = u[None, :], u[:, None]
    radius = np.hypot(x, y)
    base = np.zeros((24 * S, 24 * S, 3), np.uint8)
    shade = (
        14
        + 48 * np.exp(-((x + 4) ** 2 + (y + 5) ** 2) / 48)
        + 14 * np.exp(-((x - 4) ** 2 + (y - 7) ** 2) / 48)
    )
    ring = np.interp(radius, [0, 7.4, 7.75, 8.45, 9.3, 10.25], [0, 0, 0.35, 1, 1, 0])
    silver = 237 + 18 * np.cos(2 * np.arctan2(y, x))
    base[:] = byte(shade * (1 - ring) + silver * ring)[:, :, None]
    mask = np.clip((11.1 - radius) * S + 0.5, 0, 1)
    colors = {"A": (255, 83, 119), "B": (255, 216, 68), "C": (86, 241, 143), "D": (79, 218, 255)}
    label(base, c, 6.8, 6.7, 10.45, 10.45, colors[c], (0, 0, 0), 0.6, "arialbi")
    return base, mask


@functools.lru_cache(None)
def arrow(kind):
    # Hand-authored silhouettes in the original nominal command units.
    style = kind.rstrip("RL")
    width, height = {"quarter": (20, 21), "half": (34, 20), "dd": (19, 18), "zig": (24, 21)}[style]
    img = Image.new("L", ((width + 4) * S, (height + 4) * S))
    pen = aggdraw.Draw(img)
    shape = aggdraw.Path()

    def pt(x, y):
        return ((width - x if kind.endswith("L") else x) + 2) * S, (y + 2) * S

    def poly(coords):
        shape.moveto(*pt(*coords[0]))
        for p in coords[1:]:
            shape.lineto(*pt(*p))
        shape.close()

    if style == "dd":
        for x in [0, 12]:
            poly(
                [(x + 2, 0), (x + 5, 0), (x + 5, 11), (x + 7, 11), (x + 3.5, 18), (x, 11), (x + 2, 11)]
            )
    if style == "zig":
        poly(
            [
                (2, 0),
                (22, 0),
                (6.5, 16),
                (17, 16),
                (17, 13.8),
                (24, 17.5),
                (17, 21),
                (17, 19),
                (-0.3, 19),
                (15, 3),
                (2, 3),
            ]
        )
    if style == "quarter":
        shape.moveto(*pt(0, 3))
        shape.lineto(*pt(3, 3))
        shape.lineto(*pt(3, 17.9))
        shape.curveto(*pt(9.5, 17.3), *pt(14.3, 12.8), *pt(14.5, 7))
        for p in [(12, 7), (16, 0), (20, 7), (17.6, 7)]:
            shape.lineto(*pt(*p))
        shape.curveto(*pt(16.9, 15.6), *pt(10.6, 21), *pt(0, 21))
        shape.close()
    if style == "half":
        shape.moveto(*pt(0, 2))
        for p in [(17, 2), (17, 5), (3.15, 5)]:
            shape.lineto(*pt(*p))
        shape.curveto(*pt(4, 20.5), *pt(25.8, 20.8), *pt(28.3, 7))
        for p in [(26, 7), (30, 0), (34, 7), (31.5, 7)]:
            shape.lineto(*pt(*p))
        shape.curveto(*pt(28.8, 24.9), *pt(-0.1, 25.35), *pt(0, 2))
        shape.close()
    pen.path(shape, None, aggdraw.Brush("white"))
    pen.flush()
    alpha = np.asarray(img, dtype=np.float32) / 255
    edge = cv2.dilate(alpha, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
    grad = np.zeros((len(alpha), 1, 3), float)
    grad[:, :, 0] = 255
    grad[:, :, 1:] = np.interp(
        (np.arange(len(alpha)) + 0.5) / S - 2, [0, 3, height * 0.72, height], [252, 229, 18, 0]
    )[:, None, None]
    return alpha, edge, grad


def command(out, a, line):
    y = int(line + 1)
    b = a[y : y + 33]
    kind, x, top, w, h = locate(b)
    keys = buttons(b)
    assert keys and len(set(k[3] for k in keys)) == 1
    first = keys[0][2]
    cy = keys[0][3]
    # Locate the thin plus, including compressed variants beside dual-character notes.
    candidates = [
        (xx + ww / 2, yy + hh / 2)
        for xx, yy, ww, hh, _ in cv2.connectedComponentsWithStats((b.min(2) > 138).astype("uint8"))[
            2
        ].tolist()
        if (
            7 <= ww <= 9
            and 6 <= hh <= 10
            and first - 28 < xx < first - 15
            and abs(yy + hh / 2 - cy) < 3
        )
    ]
    px, plus_y = candidates[-1] if candidates else (first - 21, cy + 0.5)
    for lo_value, t, r, bm in [(-4.2, -0.65, 4.2, 0.65), (-0.65, -4.2, 0.65, 4.2)]:
        left = int(round((px + lo_value) * S))
        right = int(round((px + r) * S))
        up = int(round((y + plus_y + t) * S))
        down = int(round((y + plus_y + bm) * S))
        out[up - 4 : down + 4, left - 4 : right + 4] = 0
    for lo_value, t, r, bm in [(-4.2, -0.65, 4.2, 0.65), (-0.65, -4.2, 0.65, 4.2)]:
        out[
            round((y + plus_y + t) * S) : round((y + plus_y + bm) * S),
            round((px + lo_value) * S) : round((px + r) * S),
        ] = [245, 245, 245]
    fill, border, grad = arrow(kind)
    stamp(out, x - 2, y + top - 2, border, 0)
    stamp(out, x - 2, y + top - 2, fill, grad)
    last = None
    for score, c, u, v in keys:
        disk, matte = key_art(c)
        stamp(out, u - 12, y + v - 12, matte, disk)
        if last is not None:
            label(
                out, "or", (u + last) / 2 - 5, y + v + 3, 10, 6.4, (255, 255, 255), 0, 1.05, "arialbd"
            )
        last = u
    return kind, "".join(item[1] for item in keys)


def style(out, a, mode):
    title = ["Crescent-Moon Style", "Full-Moon Style", "Half-Moon Style"][mode]
    width = [113, 88, 92][mode]
    x, y = 128, 378
    # The original style lettering overlaps the moon. Recreate it on a
    # dark blue keyline distinct from the crescent and the white disk.
    # Remove the previous label and moon before drawing the new layers.
    lo_value = 132 - width
    block = out[357 * S : 401 * S, lo_value * S : 150 * S]
    orig = a[357:401, lo_value:150]
    bx = np.arange(lo_value, 150)[None, :]
    by = np.arange(357, 401)[:, None]
    radius = np.hypot(bx + 0.5 - x, by + 0.5 - y)
    erase = (by >= 372) & (by < 386) & (bx <= 140)
    erase |= (radius < 18.3) & (by >= 365) & (bx >= 109) & (by != 369)
    erase |= (
        (by >= 361)
        & (radius < 17.3)
        & (orig[:, :, 2] > orig[:, :, 0].astype(float) + 22)
        & (orig[:, :, 0] < 155)
    )
    sampling = (
        erase | (by == 369) | ((radius < 18.3) & (by >= 360)) | ((by < 369) & (orig[:, :, 0] > 115))
    )
    clean = cv2.inpaint(orig.copy(), sampling.astype(np.uint8) * 255, 3, cv2.INPAINT_NS)
    erase |= (
        (by >= 360) & (radius < 18) & (by < 365) & (orig[:, :, 0] > 165) & (bx >= 125) & (bx <= 138)
    )
    name = out[: 367 * S].copy()
    erase &= ((by >= 372) & (by <= 385)) | (
        ((orig[:, :, 0] > 125) | (orig[:, :, 2].astype(float) > orig[:, :, 0] + 42.0)) & (by != 369)
    )
    gate = cv2.resize(
        erase.astype("float32"), (block.shape[1], block.shape[0]), interpolation=cv2.INTER_NEAREST
    )
    gate = cv2.GaussianBlur(gate, (5, 5), 1.15)
    recolor = cv2.resize(clean, (block.shape[1], block.shape[0]), interpolation=cv2.INTER_CUBIC)
    block[:] = byte(block * (1 - gate[:, :, None]) + recolor * gate[:, :, None])
    if mode == 0:
        out[369 * S : 370 * S, 120 * S : 140 * S] = [238, 0, 0]
    if mode == 2:
        out[369 * S : 370 * S, 120 * S : 137 * S] = [238, 0, 0]
    u = (np.arange(38 * S) + 0.5) / S - 19
    xx, yy = u[None, :], u[:, None]
    d = 16 - np.hypot(xx, yy)
    if mode == 0:
        d = np.minimum(d, np.hypot(xx + 4.7, yy + 4.7) - 14.8)
    if mode == 2:
        d = np.minimum(d, (xx + yy + 2.3) * 0.707)
    border = np.clip((d + 1) * S + 0.5, 0, 1)
    ink = np.clip(d * S + 0.5, 0, 1)
    stamp(out, x - 19, y - 19, border, [16, 12, 117])
    stamp(out, x - 19, y - 19, ink, 255)
    # Keep original name foreground when the letters touch the moon.
    if np.count_nonzero(a[354:361, 118:144, 0] > 175) > 5:
        out[357 * S : 367 * S, 108 * S : 145 * S] = name[357 * S : 367 * S, 108 * S : 145 * S]
    label(out, title, 136 - width, 374.25, width, 9.2, [255] * 3, [9, 6, 128], 1.5)


@functools.lru_cache(None)
def logo(n, default):
    path = OUT / f"grp/title_AA/title_mainlogo0{n}.png"
    im = Image.open(path).convert("RGBA")
    # Use the approved text paths. Map the two ink ramps separately to this card's palette.
    box = [(115, 436, 2424, 772), (417, 798, 2115, 948)][n]
    r, g, b, op = np.array(im.crop(box), dtype=np.float32).transpose(2, 0, 1) / 255
    hi = np.array([127, 122, 207] if default else [77, 70, 186], np.float32)
    lo = np.array([50, 46, 127] if default else [192, 187, 240], np.float32)
    if not n and not default:
        r[:, 1658:1900] = g[:, 1658:1900]
        g[:, 1658:1900] = np.maximum(g[:, 1658:1900], 0)
    rgb = hi * g[:, :, None] + lo * (r - g)[:, :, None]
    if n == 1:
        if not default:
            hi = np.array([165, 158, 238])
        op = np.clip((op - 0.66) / 0.31, 0, 1)
        rgb = hi * g[:, :, None] + lo * 0.38 * (r - g)[:, :, None]
    if not default and not n:
        inn = np.array(im.crop(box), dtype=np.float32)[:, 1658:1900, 0] / 255
        rgb[:, 1658:1900] = hi * g[:, 1658:1900, None] + lo * (inn - g[:, 1658:1900])[:, :, None]
    x, y, w, h = (
        [(161.75, 16.75, 395.5, 56.75), (214, 78.25, 290, 25.75)]
        if default
        else [(17, 32.25, 129, 18.75), (34, 52, 95, 9)]
    )[n]
    size = (round(w * S), round(h * S))
    art = np.dstack((rgb * op[:, :, None], op))
    art = cv2.resize(art, size, interpolation=cv2.INTER_AREA)
    return round(x * S), round(y * S), art


def title(out, default):
    for n in [0, 1]:
        x, y, art = logo(n, default)
        h, w = art.shape[:2]
        zone = out[y - 8 : y + h + 8, x - 8 : x + w + 8]
        mask = np.pad((art[:, :, 3] > 0.55).astype("uint8"), 8)
        mask = cv2.dilate(mask, np.ones((13, 13) if n else (9, 9), np.uint8))
        zone[:] = cv2.inpaint(zone.copy(), mask, 5, cv2.INPAINT_NS)
        dst = zone[8:-8, 8:-8]
        dst[:] = byte(dst * (1 - art[:, :, 3:]) + art[:, :, :3])

    if default:
        for x, y, w, h in [(332, 106, 56, 10), (246, 118, 228, 10), (557, 64, 11, 10)]:
            block = out[(y - 2) * S : (y + h + 2) * S, (x - 2) * S : (x + w + 2) * S]
            matte = np.zeros(block.shape[:2], np.uint8)
            matte[6:-6, 6:-6] = 255
            block[:] = cv2.inpaint(block.copy(), matte, 5, cv2.INPAINT_NS)
        label(out, "TM", 557, 64, 10, 9.5, [102, 94, 171], 0, 0, "arial")
        label(out, "Current Code", 332.5, 106.5, 55, 9, [128, 122, 210], [46, 42, 110], 0.65, "arial")
        label(
            out,
            "Hologram Summer Again, Tri Hermes Black Land.",
            247.5,
            119,
            225,
            8.4,
            [72, 69, 160],
            0,
            1.5,
            "timesbd",
        )
    else:
        for x, y, w, h in [(70, 61.5, 22, 4), (44, 66, 74, 3), (145, 48, 3.5, 3.5)]:
            x, y, w, h = map(lambda v: round(v * S), (x, y, w, h))
            block = out[y - 4 : y + h + 4, x - 4 : x + w + 4]
            matte = np.zeros(block.shape[:2], np.uint8)
            matte[3:-3, 3:-3] = 255
            block[:] = cv2.inpaint(block.copy(), matte, 4, cv2.INPAINT_NS)
        label(out, "TM", 145, 48, 3.5, 3.25, [138, 130, 193], 0, 0.25, "arial")
        label(out, "Current Code", 71, 62, 20, 3.5, [174, 171, 232], [56, 52, 144], 0.35, "arial")
        label(
            out,
            "Hologram Summer Again, Tri Hermes Black Land.",
            45,
            66,
            72,
            2.75,
            [112, 98, 188],
            0,
            0.4,
            "timesbd",
        )
