import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .paths import RAW, font_dir
from .rebuild_logos import rgba, trace
from .rebuild_staff import atlas, balance, contour, normal, paths

S = 4


def files():
    for name in "grp/gauge_AA/gauge01 grp/replay/rep_info00 grp/RoundCall_AA/Ko/Ko_player00 grp/RoundCall_AA/Ko/ko_winf00 grp/RoundCall_AA/Ko/ko_winner00 grp/RoundCall_AA/round/rd_font00_00 grp/RoundCall_AA/round/rd_font00_01 grp/vsdemo_AA/vs_color00 grp/win_AA/win_font00 grp/win_AA/win_font01 grp/win_AA/win_player00 dat/vs_nomovieBG".split():
        yield RAW / (name + ".png")


def ink(m, size="main"):
    if not np.any(m):
        return np.zeros(tuple(4 * x for x in m.shape), "float32")
    if size == "ghost":
        # Integrate the original directional blur profile across 37 opacity bands.
        v = paths(m, (np.arange(37) + 0.5) / 37, 0.14)
        v = balance(cv2.GaussianBlur(v, (0, 0), 0.83), m, 2)
    elif size == "tiny":
        v = trace(m, eps=0.153, levels=(0.44, 0.54))
        v = 0.70 * v + 0.30 * balance(v, m, 2)
    elif size == "line":
        v = trace(m, eps=0.15, levels=(0.42, 0.52))
        v = 0.77 * v + 0.23 * balance(v, m, 2)
    elif size == "micro":
        v = contour(m, "micro")
    else:
        v = trace(m, eps=0.14, levels=(0.44, 0.56))
    return normal(v, m)


def outlined(a, kind):
    A = a[:, :, 3] / 255
    w = a[:, :, 0] * A / 255
    W = ink(w, kind)
    b = ink(A, kind)
    return atlas(rgba(255 * np.minimum(1, W / np.maximum(0.001, b))[:, :, None], np.maximum(b, W)), a)


def textblocks(a, i):
    # Coordinates of each exact printed word, in original pixels. Preserve
    # punctuation strips not included here by marching their native contours.
    if i == 11:
        return [
            (
                239,
                5,
                241,
                388,
                "THE GREATEST TREASURE IS TRAINED BY A PUREBLOOD.",
                [253, 281, 309, 315, 341, 348, 354],
            ),
            (
                248,
                5,
                224,
                405,
                "TIME FILLS LIKE SAND AND SAND FILLS A CONTAINER LIKE POWDER.",
                [239, 254, 267, 283, 297, 313, 328, 333, 367, 380],
            ),
            (258, 5, 250, 381, "IF CHANGING, RETROGRESSION IS ALSO REASON.", [256, 290, 336, 342, 357]),
            (267, 6, 185, 201, "WELL,", []),
            (
                267,
                6,
                207,
                447,
                "I'LL HEAL DEATH OF THE WHOLE CREATION HERE WITH A RED POWDER AND RED LIQUID.",
                [218, 233, 253, 261, 274, 295, 324, 340, 356, 362, 374, 399, 413, 426],
            ),
        ]
    if i in (3, 4):
        return [
            (
                2,
                7,
                109,
                256,
                "The greatest treasure is trained by a pureblood.",
                [124, 150, 177, 184, 208, 218, 223],
            ),
            (
                14,
                7,
                77,
                256,
                "Time fills like sand and sand fills a container like powder.",
                [96, 109, 123, 139, 152, 169, 182, 187, 218, 232],
            ),
            (26, 7, 133, 256, "If changing, retrogression is also reason.", [139, 171, 213, 220, 234]),
            (38, 7, 0, 16, "Well,", []),
            (
                38,
                7,
                26,
                256,
                "I'll heal death of the whole creation here with a red powder and red liquid.",
                [35, 50, 69, 77, 89, 110, 137, 153, 169, 174, 187, 211, 224, 237],
            ),
        ]
    if i == 5:
        return [
            (300, 12, 85, 325, "Point Match, Recaliculated TATARI at the", [118, 162, 239, 293, 307]),
            (
                317,
                7,
                6,
                432,
                "The one gives a list of thirteen books of Hermes about alchemy but in fact some of them are about magic.",
                [
                    25,
                    42,
                    65,
                    73,
                    88,
                    99,
                    134,
                    160,
                    171,
                    204,
                    229,
                    265,
                    281,
                    292,
                    310,
                    333,
                    344,
                    367,
                    382,
                    407,
                ],
            ),
        ]
    return [
        (164, 8, 116, 155, "on the edge.", [126, 139]),
        (180, 8, 2, 103, "Crimson night & Celsian moon.", [31, 50, 58, 83]),
        (180, 8, 109, 239, "missfiction.not save the Player is Prayer,", [157, 173, 186, 209, 216]),
        (196, 8, 40, 199, "yes,Dance Romanesque and unfinished Romance.", [74, 116, 130, 166]),
    ]


def microtype(a, i):
    m = (a[:, :, 0] if i == 11 else a[:, :, 3]) / 255
    dest = np.zeros(tuple(4 * x for x in m.shape), "float32")
    # Directly retain the leader rules and ambiguous microtext.
    if i == 6:
        small = m[160:208, :]
        dest[640:832] = ink(small, "micro")
    if i in (3, 4, 11):
        dest[:] = ink(m, "micro")
    font = ImageFont.truetype(font_dir + ("times.ttf" if i == 11 else "CENTURY.TTF"), 132)
    for y, h, x0, x1, s, stops in textblocks(a, i):
        words = s.split(" ")
        assert len(words) == len(stops) + 1
        for word, lo_value, r in zip(words, [x0] + stops, stops + [x1]):
            tile = m[y : y + h, lo_value:r]
            ys, xs = np.where(tile > 0.045)
            if not len(xs):
                raise ValueError(word)
            xx, XX = xs.min() + lo_value, xs.max() + lo_value + 1
            yy, YY = ys.min() + y, ys.max() + y + 1
            # Native typographic baseline. Avoid promoting weak fringe texels
            # to a full line height, especially beside commas and descenders.
            cap = any(c.isupper() or c in "bdfhklt'" for c in word)
            desc = any(c in "gjpqy," for c in word)
            if i in (3, 4, 5, 6):
                yy = y + (1 if cap else 2)
                YY = y + 6 + int(desc)
            if i == 11:
                yy = y
                YY = y + 5 + int("," in word and h == 6)
            if y == 300:
                yy = y + 1
                YY = y + 10 + int(desc)
            img = Image.new("L", (1800, 230))
            ImageDraw.Draw(img).text((5, 0), word, font=font, fill=255)
            img = img.crop(img.getbbox())
            left = max(4 * xx, 4 * lo_value + (2 if lo_value != x0 else 0))
            right = min(4 * XX, 4 * r - (3 if r != x1 else 0))
            w4 = right - left
            h4 = 4 * (YY - yy)
            patch = np.array(img.resize((w4, h4), Image.Resampling.LANCZOS), dtype="float32") / 255
            dest[y * 4 : (y + h) * 4, lo_value * 4 : r * 4] = 0
            dest[4 * yy : 4 * YY, left:right] = patch
    for top, bottom in {
        11: [(239, 244), (248, 253), (258, 263), (267, 273)],
        3: [(2, 9), (14, 21), (26, 33), (38, 45)],
        4: [(2, 9), (14, 21), (26, 33), (38, 45)],
        5: [(300, 312), (317, 324)],
        6: [(164, 172), (180, 188), (196, 204)],
    }[i]:
        line = dest[4 * top : 4 * bottom]
        ref = m[top:bottom, 85:] if top == 300 else m[top:bottom]
        # Even density across each line. Account for tracking and fitted ascenders.
        for _ in range(3):
            if line.sum() >= 16 * ref.sum():
                break
            line[:] = 0.86 * line + 0.14 * cv2.dilate(line, np.ones((3, 3), "uint8"))
        line[:] = normal(line, ref)
    if i in (3, 4):
        # Three short horizontal dashes remain in their measured 10 px slot.
        dest[152:180, 64:104] = 0
        for x in (65, 78, 91):
            dest[165:167, x : x + 11] = 0.72 if i == 3 else 0.48
    if i == 6:
        dest[656:688, 332:440] = 0
        dest[669:671, 336:440] = 0.72
    if i == 11:
        dest[1068:1092, 804:828] = 0
        dest[1077:1079, 804:828] = 0.74
    return dest


def smallcounts(m):
    # Numerals have thin, lightly antialiased stems. Refit inside each
    # original digit's separate sprite cell without sharing glyph origins.
    out = np.zeros(tuple(4 * s for s in m.shape), "float32")
    for y, Y, x, X, letters, font in [
        (284, 293, 0, 80, "0123456789", "CENTURY.TTF"),
        (284, 293, 80, 160, "0123456789", "arial.ttf"),
        (300, 313, 0, 80, "12345", "CENTURY.TTF"),
    ]:
        face = ImageFont.truetype(font_dir + font, 144)
        step = (X - x) // len(letters)
        for j, ch in enumerate(letters):
            lo_value = x + j * step
            tile = m[y:Y, lo_value : lo_value + step]
            vv, uu = np.where(tile > 0.065)
            left = lo_value + uu.min()
            right = lo_value + uu.max() + 1
            top = y + vv.min()
            bottom = y + vv.max() + 1
            digit = Image.new("L", (200, 224))
            ImageDraw.Draw(digit).text((2, 0), ch, font=face, fill=255)
            p = (
                np.array(
                    digit.crop(digit.getbbox()).resize(
                        (4 * (right - left), 4 * (bottom - top)), Image.Resampling.LANCZOS
                    ),
                    dtype="float32",
                )
                / 255
            )
            for _ in range(3):
                if p.sum() > tile.sum() * 16:
                    break
                p = 0.85 * p + 0.15 * cv2.dilate(p, np.ones((3, 3), "uint8"))
            out[top * 4 : bottom * 4, left * 4 : right * 4] = normal(p, tile)
    return out


def redraw(a, i):
    if i in (0, 7):
        return outlined(a, "tiny"), "small UI faces and dark outlines at native cell anchors"
    if i in (2, 10):
        # Pairs use an identical RGB plate, one on black, one with alpha.
        k = ink(a[:, :, 0] / 255, "line")
        A = np.ones_like(k) if i == 2 else np.maximum(k, ink(a[:, :, 3] / 255, "line"))
        return rgba(
            255 * k[:, :, None] / np.maximum(0.001, A[:, :, None]), A
        ), "shared player lettering, native matte"
    if i == 11:
        y = 204
        v = microtype(a, i)
        v[: 236 * 4] = 0
        v[4 * y : 4 * 228, :] = ink(a[y:228, :, 0] / 255, "main")
        return rgba(
            255 * v[:, :, None], np.ones_like(v)
        ), "VERSUS outlines and word-level fitted small caps"
    if i == 4:
        out = np.zeros((1024, 2048, 4), "uint8")
        out[:320] = outlined(a[:80], "main")
        band = a[80:160]
        A = ink(band[:, :, 3] / 255, "ghost")
        W = ink(band[:, :, 0] * band[:, :, 3] / 65025, "ghost")
        out[320:640] = rgba((255 * W / np.maximum(A, 0.001))[:, :, None], A)
        out[640:, :640] = outlined(a[160:, :160], "tiny")
        patch = a[160:224, 160:416]
        v = microtype(patch, 4)
        out[640:896, 640:1664] = rgba([255] * 3, v)
        return atlas(out, a), "KO contours, shadow, motion blur and matching four-line verse"
    m = a[:, :, 3] / 255
    v = np.zeros(tuple(4 * x for x in m.shape), "float32")

    def box(x, X, y, Y, kind):
        v[4 * y : 4 * Y, 4 * x : 4 * X] = ink(m[y:Y, x:X], kind)

    if i == 1:
        v = ink(m, "tiny")
        v = np.minimum(v, 254 / 255)
    elif i == 3:
        v = microtype(a, i)
    elif i == 5:
        box(0, 512, 0, 112, "main")
        box(0, 50, 112, 168, "main")
        box(50, 512, 112, 168, "ghost")
        box(0, 512, 168, 280, "ghost")
        v += smallcounts(m)
        fine = microtype(a, i)
        v[300 * 4 : 326 * 4, 85 * 4 :] = fine[300 * 4 : 326 * 4, 85 * 4 :]
        v[315 * 4 : 326 * 4, : 85 * 4] = fine[315 * 4 : 326 * 4, : 85 * 4]
        box(0, 512, 326, 360, "main")
        box(0, 512, 360, 456, "micro")
        box(0, 512, 456, 512, "main")
    elif i == 6:
        box(0, 512, 0, 80, "main")
        box(0, 512, 80, 160, "ghost")
        v[640:] = microtype(a, i)[640:]
    elif i == 8:
        box(0, 256, 0, 96, "main")
        box(0, 256, 96, 256, "ghost")
    elif i == 9:
        box(0, 512, 0, 76, "main")
        box(0, 512, 76, 160, "ghost")
        box(0, 189, 160, 256, "main")
        box(189, 512, 160, 256, "ghost")
    return rgba(
        [255] * 3, v
    ), "closed outline lettering, separately integrated soft counterparts and measured small captions"
