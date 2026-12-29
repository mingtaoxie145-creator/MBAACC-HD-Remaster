import aggdraw
import cv2
import numpy as np
from glyphs import mask_trace
from PIL import Image, ImageDraw, ImageFont
from scipy.optimize import minimize

from .paths import font_dir

RES = Image.Resampling
S = 4


def traced(a, dx, dy, kind=""):
    h, w = a.shape
    out = np.zeros((h * S, w * S), np.uint8)
    count = 0
    for y in range(0, h, dy):
        for x in range(0, w, dx):
            tile = a[y : y + dy, x : x + dx]
            if tile.max() == 0:
                continue
            patch, n = mask_trace(tile, tiny=kind == "small", soft=kind == "glow")
            count += n
            out[y * S : y * S + patch.shape[0], x * S : x * S + patch.shape[1]] = patch
    return out, count


def rgba(mask, face):
    o = np.empty((*mask.shape, 4), np.uint8)
    o[:, :, :3] = face
    o[:, :, 3] = mask
    return o


def hidden(a, o):
    y, x = np.where(o[:, :, 3] == 0)
    o[y, x, :3] = a[y // S, x // S, :3]
    return o


def signed_ink(a, dx, dy, color, c, kind=""):
    alpha, n = traced(a[:, :, 3], dx, dy, kind)
    ink = np.clip((a[:, :, c].astype(float) - color[c]) / (255 - color[c]), 0, 1)
    ink[a[:, :, 3] == 0] = 0
    face, m = traced(ink * 255, dx, dy, kind)
    color = np.array(color, dtype=float)
    rgb = np.rint(color + (255 - color) * (face[:, :, None] / 255.0))
    return hidden(a, rgba(alpha, rgb)), n + m


def debug_opaque(a):
    h, w = a.shape[:2]
    o = np.zeros((h * S, w * S, 4), np.uint8)
    o[:, :, 3] = 255
    ink = np.clip((a[:96, :, 1].astype(float) - 29) / 226, 0, 1)
    face, n = traced(ink * 255, 16, 16)
    color = np.array([18, 29, 255])
    rgb = np.rint(color + (255 - color) * (face[:, :, None] / 255.0))
    o[: 96 * S, :, :3] = rgb
    o[80 * S : 96 * S, 80 * S :, :3] = 0
    # Micro-font uses three hard keyed colours. Its cell rhythm is 5 by 7.
    for x, y, w in [(6, 121, 74), (0, 128, 50), (85, 128, 130)]:
        o[y * S : (y + 7) * S, x * S : (x + w) * S, :3] = [156, 0, 156]
        for j in range(y, y + 7):
            bit = a[j, x : x + w, 1] == 255
            for left, r in zip(
                np.flatnonzero(bit & ~np.r_[False, bit[:-1]]),
                np.flatnonzero(bit & ~np.r_[bit[1:], False]) + 1,
            ):
                o[j * S : (j + 1) * S, (x + left) * S : (x + r) * S, :3] = 255
                n += 1
    assert np.array_equal(o[96 * S + 2 :: 4, 2::4], a[96:])
    return o, n


def plate(a, eng):
    o = np.zeros((512, 512, 4), np.uint8)
    text = (
        ["HISUI", "MECH-HISUI", "KOHAKU", "NECO-ARC", "RIES"]
        if eng
        else ["翡翠", "メカヒスイ", "琥珀", "ネコアルク", "リーズ"]
    )
    # Per-glyph measurements in the original 46 x 14 interior.
    boxes = (
        [
            [(2, 10), (12, 16), (19, 27), (28, 36), (39, 43)],
            [
                (2, 6),
                (7, 10),
                (11, 15),
                (16, 20),
                (20, 24),
                (24, 28),
                (30, 32),
                (33, 37),
                (37, 41),
                (42, 44),
            ],
            [(2, 8), (9, 15), (16, 22), (22, 29), (30, 36), (37, 43)],
            [(2, 6), (7, 12), (12, 17), (18, 23), (23, 27), (27, 33), (34, 39), (40, 45)],
            [(2, 11), (16, 20), (24, 32), (35, 43)],
        ]
        if eng
        else [
            [(6, 20), (26, 40)],
            [(1, 9), (10, 18), (19, 27), (27, 36), (37, 45)],
            [(6, 20), (26, 39)],
            [(0, 9), (10, 18), (19, 27), (28, 36), (36, 45)],
            [(6, 14), (16, 28), (29, 41)],
        ]
    )
    fonts = [
        ImageFont.truetype(font_dir + f, 180)
        for f in (
            ["consolab.ttf", "consola.ttf", "arial.ttf", "arialbd.ttf", "ARIALNB.TTF"]
            if eng
            else ["msgothic.ttc", "YuGothM.ttc", "BIZ-UDGothicR.ttc", "meiryo.ttc"]
        )
    ]
    for num, (x, y) in enumerate([(8, 8), (72, 8), (8, 40), (72, 40), (72, 72)]):
        # Preserve the original shadow and white inset frame as four straight rules.
        src = a[y + 1 : y + 15, x + 1 : x + 47, 0].astype(float)
        layer = Image.new("L", (48 * S, 16 * S))
        for ch, (left, r) in zip(text[num], boxes[num]):
            g = src[:, left:r]
            rows = np.where(g.max(axis=1) > 65)[0]
            t, b = rows[0], rows[-1] + 1
            if eng and ch != "-":
                t, b = 1, 13
            if ch == "-":
                t, b = 6, 8
            if ch == "ー":
                t, b = 6, 8
            if ch in ("翡", "翠", "琥", "珀"):
                t, b = 1, 13
            if not eng:
                t, b = max(t, 1), min(b, 13)
            best = None
            for font in fonts:
                if ch == "I" and font not in fonts[:2]:
                    continue
                raw = Image.new("L", (300, 300))
                ImageDraw.Draw(raw).text((0, 0), ch, fill=255, font=font, anchor="lt")
                glyph = raw.crop(raw.getbbox()).resize(((r - left) * S - 1, (b - t) * S), RES.LANCZOS)
                d = np.asarray(glyph.resize((r - left, b - t), RES.BOX)) - g[t:b]
                score = np.mean(d * d)
                if best is None or score < best[0]:
                    best = (score, glyph)
            p = np.array(best[1])
            w, h = best[1].size

            def offset(z):
                dx, dy, sx, sy = z
                tx = dx + (1 - sx) * w / 2
                ty = dy + (1 - sy) * h / 2
                return cv2.warpAffine(
                    p, np.array([[sx, 0, tx], [0, sy, ty]]), (w + 1, h), flags=cv2.INTER_CUBIC
                )

            def residual(z):
                ink = cv2.resize(offset(z), (r - left, b - t), interpolation=cv2.INTER_AREA)
                return np.mean((ink - g[t:b]) ** 2)

            sol = minimize(
                residual,
                [0.0, 0.0, 1.0, 1.0],
                method="Powell",
                bounds=[(-2.0, 2.0), (-2.0, 2.0), (0.92, 1.08), (0.95, 1.05)],
                options={"maxiter": 3, "xtol": 0.03},
            )
            pos = ((left + 1) * S, (t + 1) * S)
            p = offset(sol.x)
            if not eng and ch in ("ネ", "イ"):
                p = np.pad(p[:, 1:-1], ((0, 0), (1, 1)))
            if not eng and ch == "ズ":
                p = np.pad(p[1:-1, :], ((1, 1), (0, 0)))
            if not eng or num in (1, 3):
                p[:, 0] = np.uint8(p[:, 0] * 0.5)
                p[:, -1] = np.uint8(p[:, -1] * 0.5)
            layer.paste(Image.fromarray(p), pos)
        d = ImageDraw.Draw(layer)
        d.rectangle((0, 0, 48 * S - 1, 16 * S - 1), outline=255, width=S)
        p = np.asarray(layer)
        if eng:
            p = cv2.addWeighted(p, 0.82, cv2.dilate(p, None), 0.18, 0)
        sub = o[y * S : y * S + 17 * S, x * S : x * S + 49 * S]
        sub[S:, S:, 3] = p
        sh = sub[:-S, :-S, 3].astype(float)
        if eng:
            shadow, _ = mask_trace(a[y : y + 16, x : x + 48, 3])
            sh = np.maximum(sh * 0.78, shadow)
        A = p + (1 - p / 255) * sh
        sub[:-S, :-S, 3] = np.rint(A)
        sub[:-S, :-S, :3] = np.rint(p.astype(float) * 255 / np.maximum(A, 1))[:, :, None]
    # Reconstruct the common heart from a closed pair of cubic lobes.
    h = Image.new("L", (128, 128))
    d = aggdraw.Draw(h)
    q = aggdraw.Path()
    q.moveto(60, 24)
    q.curveto(42, -12, 2, 6, 5, 44)
    q.curveto(6, 72, 42, 75, 60, 111)
    q.curveto(78, 75, 114, 72, 115, 44)
    q.curveto(118, 6, 78, -12, 60, 24)
    q.close()
    d.path(q, aggdraw.Brush("white"))
    d.flush()
    p = np.array(h)
    o[260:388, 4:132, 3] = p
    sub = o[256:384, :128]
    A = p + (1 - p / 255) * sub[:, :, 3]
    sub[:, :, 3] = np.rint(A)
    sub[:, :, :3] = np.rint(p.astype(float) * 255 / np.maximum(A, 1))[:, :, None]
    return o, 12 + sum(map(len, text))


def make(i, a):
    if i in (0, 1):
        return plate(a, i == 0)
    if i == 2:
        return debug_opaque(a)
    if i == 3:
        blue, n = signed_ink(a[:256], 32, 32, [18, 29, 255], 1)
        red, m = signed_ink(a[256:], 32, 32, [255, 38, 18], 1)
        assert np.array_equal(red[:, :, 3], blue[:, :, 3])
        return np.vstack((blue, red)), n + m
    if i == 4:
        return signed_ink(a, 32, 32, [0, 24, 255], 0)
    if i == 5:
        alpha, n = traced(a[:, :, 3], 16, 16)
        return hidden(a, rgba(alpha, 254)), n
    if i == 6:
        return signed_ink(a, 272, 48, [62, 31, 160], 1)
    if i == 7:
        alpha, n = traced(a[:, :, 3], 16, 18, "small")
        return hidden(a, rgba(alpha, 255)), n
    if i == 8:
        title, n = traced(a[:64, :, 3], 256, 64)
        blur, m = traced(a[64:, :, 3], 256, 64, "glow")
        blur = cv2.GaussianBlur(blur, (11, 11), 1.65)
        return hidden(a, rgba(np.vstack((title, blur)), 255)), n + m
    if i in (9, 10):
        face, n = traced(a[:, :, 0], 18, 24)
        return rgba(np.full_like(face, 255), face[:, :, None]), n
    if i == 11:
        alpha, n = traced(a[:, :, 3], 128, 32, "small")
        red, m = traced(a[:, :, 3].astype(float) * a[:, :, 0] / 255, 128, 32, "small")
        alpha = np.maximum(alpha, red)
        o = rgba(alpha, 0)
        o[:, :, 0] = np.rint(red.astype(float) * 255 / np.maximum(alpha, 1))
        return hidden(a, o), n + m
