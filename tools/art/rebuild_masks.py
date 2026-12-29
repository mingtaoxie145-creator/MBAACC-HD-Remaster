import aggdraw
import cv2
import numpy as np
from PIL import Image
from scipy.interpolate import PchipInterpolator

from .paths import RAW
from .rebuild_effects import u8
from .rebuild_logos import clamp, rgba
from .rebuild_staff import atlas, layered

S = 4


def files():
    for pat in "gauge_AA/gauge09 ranking_AA/rank_black00 replay/rep_win00 RoundCall_AA/round/rd_black00 system/fade_black00 system/loading_01 vsdemo_AA/vs_black00 win_AA/win_white00 win_AA/win_win01 system/eff00".split():
        yield RAW / "grp" / (pat + ".png")


def field(h, w):
    y, x = np.mgrid[: 4 * h, : 4 * w].astype("float32") / 4 + 0.125
    return y, x


def sweep(A, steps=False):
    # Derive the horizontal position of equal-opacity front lines. Each
    # velocity profile is monotone fitted. Reintegrate at 4x resolution.
    h, w = A.shape
    lv = np.arange(8.5, 255, 17) if steps else np.arange(1, 255, 3)
    lines = np.array([(A >= z).sum(1) for z in lv], dtype=float).T
    xx = np.arange(4 * w) / 4 + 0.125
    yp = (np.arange(4 * h) / 4 + 0.125).clip(0.5, h - 0.5)
    fitted = PchipInterpolator(np.arange(h) + 0.5, lines)(yp)
    out = np.empty((4 * h, 4 * w), "float32")
    for j, p in enumerate(fitted):
        knots = np.maximum.accumulate(w - p + np.arange(len(lv)) * 0.0001)
        if steps:
            out[j] = 17 * np.searchsorted(knots, xx)
        else:
            out[j] = np.interp(xx, np.r_[knots[0] - 0.5, knots, knots[-1] + 0.5], np.r_[0, lv, 255])
    return u8(out)


def screens(a, i):
    h, w = a.shape[:2]
    y, x = field(h, w)
    A = a[:, :, 3]
    if i == 0:
        return meter(
            a
        ), "separate meter frame, text strokes and fracture tracery, fitted sheen and bevel masks"
    if i == 9:
        return (
            effects(a),
            "UI particles, energy bands and slots only. Cat frames explicitly excluded from redraw; see protected.json",
        )
    if i == 1:
        # The low-amplitude dither on a uniform black opacity curve is
        # measured per scanline. Ordered residual quantization avoids bands.
        knots = A.mean(1)
        val = PchipInterpolator(np.arange(h) + 0.5, knots)(y.clip(0.5, h - 0.5))
        val = np.floor(val + np.random.default_rng(518).random(y.shape))
        return rgba(
            [0] * 3, val / 255
        ), "black gradient from monotone row coverage and fractional opacity quantization"
    if i == 2:
        out = np.zeros((*x.shape, 4), "uint8")
        out[:, :, 3] = 255
        out[(y < 1) | (y >= 95), :3] = 200
        return out, "horizontal #c8c8c8 rules on opaque black"
    if i == 5:
        # 3px-high slot, two parallel diagonal walls.
        start = np.where(y < 45, clamp((x + y - 426) * 4 + 0.5), x >= 112)
        end = np.where(y >= 16, clamp((431 - x - y) * 4 + 0.5), 1.0)
        cut = start * end * (y >= 13) * (y < 48)
        alpha = 1 - cut
        alpha[cut == 0.5] = np.where(start[cut == 0.5] == 0.5, 130 / 255, 125 / 255)
        return rgba([0] * 3, alpha), "black loading plate with parallel 45 degree aperture"
    if i == 7:
        out = np.zeros((*x.shape, 4), "uint8")
        out[(x >= 32) & (x < 224) & (y < 480)] = 255
        return out, "opaque white rectangle [32,224) x [0,480) on clear black"
    if i == 6:
        m = np.hstack([sweep(A[:, :256]), sweep(A[:, 256:][:, ::-1])[:, ::-1]])
    else:
        m = sweep(A, i == 4)
    out = np.empty((*x.shape, 4), "uint8")
    out[:, :, :3] = a[0, 0, :3]
    out[:, :, 3] = m
    assert (out[:, :, :3] == a[0, 0, :3]).all()
    if i == 4:
        assert np.all(m % 17 == 0)
    return (
        out,
        "measured opacity front profiles, individual spline trajectories; native matte RGB and bit depth",
    )


def frame():
    plate = Image.new("RGBA", (960, 156), (255, 255, 255, 0))

    def poly(points, ink):
        path = aggdraw.Path()
        for j, (x, y) in enumerate(points):
            (path.lineto if j else path.moveto)(x * 4, (y - 201) * 4)
        path.close()
        layer = Image.new("L", plate.size)
        pen = aggdraw.Draw(layer)
        pen.path(path, None, aggdraw.Brush("white"))
        pen.flush()
        plate.paste(ink, (0, 0, *plate.size), layer)

    poly(
        [
            (32, 208),
            (33, 207),
            (127, 207),
            (133, 201),
            (229, 201),
            (230, 202),
            (230, 221),
            (229, 222),
            (33, 222),
            (32, 221),
        ],
        (255, 255, 255, 255),
    )
    poly([(34, 209), (128.5, 209), (134.5, 203), (228, 203), (228, 220), (34, 220)], (0, 0, 0, 153))
    for points in [
        [(0, 201), (78.8, 201), (84.8, 207), (79.2, 207), (75.2, 203), (0, 203)],
        [(0, 204), (74.6, 204), (77.6, 207), (75.5, 207), (73.5, 205), (0, 205)],
        [
            (90.1, 222),
            (92, 222),
            (103, 233),
            (223.8, 233),
            (230.8, 240),
            (228.9, 240),
            (222.9, 234),
            (102.1, 234),
        ],
        [
            (94.1, 222),
            (99.8, 222),
            (107.8, 230),
            (228.1, 230),
            (238.1, 240),
            (232.3, 240),
            (224.3, 232),
            (104.1, 232),
        ],
    ]:
        poly(points, (255, 255, 255, 255))
    return np.array(plate)


def meter(a):
    out = np.zeros((2048, 2048, 4), "uint8")
    out[:, :, :3] = 255
    f = frame()
    for y, x in [(201, 14), (265, 155)]:
        out[4 * y : 4 * (y + 39), :960] = f if y == 201 else f[:, ::-1]
        g = a[y + 22 : y + 31, x : x + 71]
        out[4 * (y + 22) : 4 * (y + 31), x * 4 : (x + 71) * 4] = layered(g)
    out[313 * 4 : 334 * 4] = layered(a[313:334])
    # Measured horizontal glow repeated for 28 scanlines.
    r = np.arange(288, 497)
    out[338 * 4 : 366 * 4, 288 * 4 : 497 * 4, 3] = u8(
        PchipInterpolator(r, a[338, r, 3])((np.arange(4 * 209) / 4 + 287.625).clip(288, 496))
    )
    for lo, sign in [(380, 1), (412, -1)]:
        y, x = field(15, 192)
        v = clamp((x + y - 99.5) * 4 + 0.5)
        v[y >= 6] = 1
        out[lo * 4 : (lo + 15) * 4, 224 * 4 : 416 * 4, 3] = u8(v[:, ::sign] * 255)
    return atlas(out, a)


PROTECTED = [(208, 0, 256, 256), (128, 128, 208, 192)]


def orb(a):
    y, x = field(32, 32)
    sy, sx = np.mgrid[:32, :32]
    radius = np.hypot(sy - 16, sx - 16).ravel()
    rr, idx = np.unique(radius, return_inverse=True)
    target = np.hypot(x - 16.5, y - 16.5).clip(0, rr[-1])
    out = np.full((128, 128, 4), 255, "uint8")
    for k in range(3):
        profile = np.bincount(idx, a[:, :, k].ravel()) / np.bincount(idx)
        out[:, :, k] = u8(PchipInterpolator(rr, profile)(target))
    return out


def rects(a):
    # Exact horizontal drawing runs preserve palette markers and 1px dividers.
    h, w = a.shape[:2]
    result = np.empty((4 * h, 4 * w, 4), "uint8")
    for j, r in enumerate(a):
        cuts = np.r_[0, np.flatnonzero(np.any(r[1:] != r[:-1], 1)) + 1, w]
        for left, t in zip(cuts, cuts[1:]):
            result[4 * j : 4 * j + 4, 4 * left : 4 * t] = r[left]
    return result


def smooth(a):
    from rebuild_staff import balance, paths

    out = np.full((4 * a.shape[0], 4 * a.shape[1], 4), 255, "uint8")
    for k in range(3):
        m = a[:, :, k] / 255
        z = paths(m, (np.arange(41) + 0.5) / 41, 0.14)
        out[:, :, k] = u8(255 * balance(cv2.GaussianBlur(z, (0, 0), 0.87), m, 2))
    return out


def effects(a):
    out = np.zeros((1024, 1024, 4), "uint8")

    def draw(x, y, w, h, op):
        src = a[y : y + h, x : x + w]
        out[y * 4 : (y + h) * 4, x * 4 : (x + w) * 4] = op(src)

    for y in range(0, 192, 32):
        for x in range(0, 208, 32):
            if y >= 128 and x >= 128:
                continue
            if y == 64 and x < 96:
                continue
            if y == 96 and x < 64:
                continue
            src = a[y : y + 32, x : x + 32]
            fn = rects
            if (x, y) in [(0, 0), (0, 32), (32, 32), (0, 160), (32, 160)]:
                fn = orb
            elif (x, y) in [
                (32, 0),
                (64, 0),
                (96, 0),
                (128, 0),
                (64, 32),
                (96, 64),
                (64, 96),
                (0, 128),
            ]:
                fn = smooth
            draw(x, y, min(32, 208 - x), 32, fn)
    draw(0, 64, 96, 32, rects)
    for x in range(0, 80, 16):
        draw(x, 64, 16, 16, layered)
    draw(0, 96, 64, 32, layered)
    # Soft horizontal light bar.
    v = a[160:192, 80, :3]
    out[160 * 4 : 192 * 4, 66 * 4 : 94 * 4, :3] = u8(
        PchipInterpolator(np.arange(32) + 0.5, v)((np.arange(128) / 4 + 0.125).clip(0.5, 31.5))
    )[:, None, :]
    # High frequency energy peaks in individual spectral cells.
    for x, X in [(0, 32), (32, 64), (64, 128), (128, 160), (160, 192), (192, 208)]:
        draw(x, 192, X - x, 64, layered)
    out = atlas(out, a)
    for x, y, X, Y in PROTECTED:
        src = a[y:Y, x:X].astype("uint8")
        patch = out[y * 4 : Y * 4, x * 4 : X * 4]
        patch[:] = src.repeat(4, 0).repeat(4, 1)
        assert np.all(patch.reshape(Y - y, 4, X - x, 4, 4) == src[:, None, :, None, :])
    return out
