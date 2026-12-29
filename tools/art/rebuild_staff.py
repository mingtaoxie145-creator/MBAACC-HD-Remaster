import aggdraw
import contourpy
import cv2
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from .paths import RAW
from .rebuild_effects import u8
from .rebuild_logos import blend, clamp, rgba, trace

S = 4


def files():
    for pat in (
        "ending/ed_staff*",
        "challenger_AA/cha_font0[0-3]",
        "c_sel_AA/_mapsel_n00*",
        "c_sel_AA/csel_Eg00",
        "c_sel_AA/csel_name0[01]_[01]",
        "c_sel_AA/csel_style00*",
    ):
        yield from sorted((RAW / "grp").glob(pat + ".png"))


def paths(mask, levels, blur):
    # March each coverage isophote and fit a continuous path with limited
    # corner smoothing. Winding preserves every nested glyph counter.
    h, w = mask.shape
    gen = contourpy.contour_generator(z=np.pad(mask, 1))
    result = np.zeros((4 * h, 4 * w), "float32")
    for k in levels:
        tile = Image.new("L", (4 * w, 4 * h))
        canvas = aggdraw.Draw(tile)
        path = aggdraw.Path()
        for curve in gen.lines(k):
            if len(curve) < 4:
                continue
            p = (curve[:-1] - 0.5) * S
            last = np.roll(p, 1, axis=0)
            nxt = np.roll(p, -1, axis=0)
            if blur:
                delta = (last + nxt - 2 * p) * blur
                p += delta / np.maximum(1, np.linalg.norm(delta, axis=1, keepdims=True) / 0.68)
            path.moveto(*p[0])
            for x, y in p[1:]:
                path.lineto(x, y)
            path.close()
        canvas.path(path, None, aggdraw.Brush("white"))
        canvas.flush()
        result += np.asarray(tile, dtype="float32") / (255 * len(levels))
    return result


def balance(v, mask, n=2):
    # Conserve optical stroke coverage. Adjust contour edge pixels, keeping
    # each solid interior and the clear texels of adjacent slots untouched.
    h, w = mask.shape
    for i in range(n):
        area = cv2.resize(v, (w, h), interpolation=cv2.INTER_AREA)
        err = mask - area
        change = cv2.resize(err, (4 * w, 4 * h), interpolation=cv2.INTER_CUBIC)
        v = clamp(v + change * (0.64 + 2.3 * v * (1 - v)))
    return v


def contour(mask, kind="fine"):
    # Detect the occupied patch and zero-pad its perimeter before tracing.
    mask = clamp(mask.astype("float32"))
    h, w = mask.shape
    x, y, b, c = cv2.boundingRect((mask > 0.0001).astype("uint8"))
    out = np.zeros((4 * h, 4 * w), "float32")
    if not b or not c:
        return out
    x0 = max(x - 1, 0)
    y0 = max(y - 1, 0)
    x1 = min(x + b + 1, w)
    y1 = min(y + c + 1, h)
    patch = mask[y0:y1, x0:x1]
    if kind == "glow":
        v = paths(patch, (np.arange(11) + 0.5) / 11, 0.20)
        v = cv2.GaussianBlur(v, (0, 0), 1.24)
        v = balance(v, patch, 2)
    elif kind == "micro":
        v = paths(patch, (np.arange(7) + 0.5) / 7, 0.14)
        v = cv2.GaussianBlur(v, (0, 0), 0.52)
        v = balance(v, patch, 3)
    elif kind == "large":
        v = trace(patch, eps=0.15, levels=(0.38, 0.56))
        v = v * 0.81 + balance(v, patch, 1) * 0.19
    else:
        v = trace(
            patch,
            eps=0.175 if kind == "small" else 0.145,
            levels=(0.38, 0.62) if kind == "small" else (0.35, 0.55),
        )
        if kind == "small":
            v = 0.64 * v + 0.36 * paths(patch, (0.2, 0.4, 0.6, 0.8), 0.2)
            v = 0.65 * v + 0.35 * balance(v, patch, 2)
        else:
            v = 0.71 * v + 0.29 * balance(v, patch, 2)
    out[4 * y0 : 4 * y1, 4 * x0 : 4 * x1] = v
    return out


def normal(v, A):
    for _ in range(3):
        v = clamp(v * A.sum() * 16 / max(v.sum(), 1))
    return v


def atlas(out, source):
    # Keep the hidden fallback colors and key-color rectangles of each atlas.
    mask = out[:, :, 3] == 0
    if mask.any():
        reference = np.repeat(np.repeat(source.astype("uint8"), 4, axis=0), 4, axis=1)
        hidden = mask & (reference[:, :, 3] == 0)
        out[hidden] = reference[hidden]
    return out


def layered(a, kind="micro"):
    A = a[:, :, 3] / 255
    cov = contour(A, "glow" if kind == "micro" else "fine")
    pre = np.stack([contour(c * A / 255, kind) for c in a[:, :, :3].transpose(2, 0, 1)], axis=2)
    return rgba(255 * pre / np.maximum(0.001, cov[:, :, None]), cov)


def credits(a, i):
    if i == 7:
        # Opaque credits sheet. The green/orange swatches at bottom right
        # are real atlas content, preserve all their internal boundaries.
        out = np.zeros((2048, 2048, 4), "uint8")
        out[:, :, 3] = 255
        out[:1280, :, :3] = u8(contour(a[:320, :, 0] / 255)[:, :, None] * 255)
        for x0, x1, y0, y1 in ((0, 176, 320, 448), (176, 448, 320, 400)):
            sub = a[y0:y1, x0:x1]
            out[4 * y0 : 4 * y1, 4 * x0 : 4 * x1] = layered(sub)
        out[:, :, 3] = 255
        return out, "monochrome credit strokes and separate chromatic atlas plates"
    colboxes = {
        2: [(235, 96, 317, 144)],
        4: [(234, 175, 316, 258)],
        5: [(233, 381, 331, 419), (233, 447, 379, 482)],
        6: [(233, 29, 380, 67)],
    }
    boxes = colboxes.get(i, [])
    base = a.copy()
    for x0, y0, x1, y1 in boxes:
        base[y0:y1, x0:x1] = 0
    A = base[:, :, 3] / 255
    face = contour(base[:, :, 0] / 255 * A)
    alpha = contour(A)
    face = normal(face, base[:, :, 0] / 255 * A)
    alpha = normal(alpha, A)
    out = rgba((255 * face / np.maximum(alpha, 0.0001))[:, :, None], alpha)
    for x0, y0, x1, y1 in boxes:
        patch = a[y0:y1, x0:x1]
        out[4 * y0 : 4 * y1, 4 * x0 : 4 * x1] = layered(patch)
    return atlas(out, a), "credit glyph outlines, dark keylines, separate partner logo contours"


def sheets(a, i):
    if i < 8:
        return credits(a, i)
    if i < 12:
        return atlas(layered(a), a), "mirrored calligraphy and feathered pink/white glow contours"
    A = a[:, :, 3] / 255
    if i == 14:
        return atlas(
            rgba(
                [187, 139, 141],
                normal(
                    0.77 * contour(A, "micro") + 0.23 * trace(A, eps=0.13, levels=(0.31, 0.42, 0.54)), A
                ),
            ),
            a,
        ), "fine rose serif strokes, preserved mixed opacity"
    if i < 19:
        # White face on blue or purple. The first Japanese map page has a
        # green color key in its transparent cell gutters.
        mapped = i < 14
        face = contour(a[:, :, 0 if mapped else 1] * A / 255, "large" if i in (15, 16) else "small")
        alpha = contour(A, "glow")
        rgb = blend([0, 84, 255] if mapped else [126, 0, 255], [255] * 3, face)
        if i == 13:
            rgb[:, :, 1] = np.interp(
                face, [0, 0.259, 0.42, 0.612, 0.82, 0.957, 1], [84, 115, 142, 177, 218, 246, 255]
            )
        return atlas(
            rgba(rgb, np.maximum(face, alpha)), a
        ), "traced white glyphs and independent blue/violet outline coverage"
    return style(a, i)


def panel(src):
    # In local coordinates the open end always faces right. Regress
    # its cut from fractional row coverage, then inset the fill.
    h, w = src.shape[:2]
    y, x = np.mgrid[: 4 * h, : 4 * w].astype("float32") / 4 + 0.125
    m, b = np.polyfit(np.arange(1, h - 1) + 0.5, src[1:-1, :, 3].sum(1) / 255, 1)
    edge = m * y + b - x
    alpha = clamp(0.5 + 4 * edge) * ((y >= 1) & (y < h - 1))
    fill = clamp(0.5 + 4 * (edge - 2.24)) * ((y >= 3) & (y < h - 3) & (x >= 2))
    border = src[1, 0, :3]
    strip = src[3 : h - 3, 2:, :3].copy()
    # Darkest scanline at each x eliminates the slanted white frame.
    ramp = strip.min(axis=0)
    stop = int(max(m * 3 + b, m * (h - 3) + b) - 5)
    ramp[stop:] = ramp[stop - 1]
    from scipy.interpolate import CubicSpline

    rgb = CubicSpline(np.arange(len(ramp)) + 2.5, ndi.gaussian_filter1d(ramp, 0.82, axis=0))(
        x[0].clip(2.5, w - 0.5)
    ).astype("float32")
    rgb = np.broadcast_to(rgb, (4 * h, 4 * w, 3)).copy()
    if h == 32:
        lo = src[3, 3, 0]
        hi = src[19, 3, 0]
        rgb[76:84] = hi + rgb[76:84] * (1 - (hi - lo) / border[0])
    return rgba(border + (rgb - border) * fill[:, :, None], alpha)


def style(a, i):
    out = np.zeros((2048, 2048, 4), "uint8")
    for y, h, w in [(0, 32, 256), (32, 32, 256), (64, 64, 272), (128, 64, 272)]:
        s = slice(4 * y, 4 * (y + h))
        patch = a[y : y + h, :w]
        out[s, : 4 * w] = panel(patch) if y < 128 else panel(patch[:, ::-1])[:, ::-1]
        if h == 32:
            out[s, 4 * w :] = panel(a[y : y + h, w:][:, ::-1])[:, ::-1]
    for x, X, y, Y in [
        (272, 512, 64, 160),
        (272, 288, 160, 192),
        (288, 512, 160, 368),
        (288, 512, 368, 512),
        (0, 288, 192, 384),
        (0, 288, 384, 512),
    ]:
        patch = a[y:Y, x:X]
        out[4 * y : 4 * Y, 4 * x : 4 * X] = layered(patch)
    return (
        atlas(out, a),
        "fitted slant cuts, inset gradient ramps and gloss stripe, contour-integrated localized text atlas",
    )
