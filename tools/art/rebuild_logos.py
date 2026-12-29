import aggdraw
import contourpy
import cv2
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from scipy.interpolate import PchipInterpolator

from .paths import RAW
from .rebuild_effects import coords, layer, u8

S = 4


def files():
    for pat in (
        "logo/*",
        "title_AA/title_mainlogo0[01]",
        "system/P00dem40",
        "RoundCall_AA/Ko/ko_logo0[0-3]",
        "continue_AA/continue_logo00",
        "gameover_AA/gameover_logo00",
        "challenger_AA/cha_title0[0-3]",
        "continue_AA/continue_count00",
    ):
        yield from sorted((RAW / "grp").glob(pat + ".png"))


def clamp(x):
    return np.clip(x, 0, 1)


def blend(bg, fg, mask):
    t = clamp(mask)[:, :, None]
    return bg * (1 - t) + t * np.array(fg, dtype="float32")


def rgba(color, alpha):
    out = np.empty((*alpha.shape, 4), "uint8")
    out[:, :, :3] = u8(color)
    out[:, :, 3] = u8(alpha * 255)
    return out


def fit_loop(c, eps):
    angular = eps < 0
    eps = abs(eps)
    if len(c) > 10 and not angular:
        v = c[:-1]
        # Arc smoothing retains angular terminals where a large turn is local.
        m = 1.45 if eps >= 0.2 else 0.7
        sm = ndi.gaussian_filter1d(v, m, axis=0, mode="wrap")
        diff = sm - v
        diff *= np.exp(
            -((np.linalg.norm(diff, axis=1, keepdims=True) / (0.40 if eps >= 0.2 else 0.26)) ** 4)
        )
        c = np.vstack([v + diff, (v + diff)[:1]])

    # Preserve sharp serif cusps, while fitting a smooth tangent to curved runs.
    poly = cv2.approxPolyDP(c.astype("float32"), eps, True).reshape(-1, 2).astype(float)
    if len(poly) < 3:
        poly = c[:-1]
    if len(poly) < 3:
        return None

    # Merge the short diagonal bridge produced by marching squares at a corner
    # into an exact intersection of its incoming and outgoing straight edges.
    def cross(a, b):
        return a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]

    d = np.roll(poly, -1, axis=0) - poly
    length = np.linalg.norm(d, axis=1)
    u = d / np.maximum(length[:, None], 1e-5)
    prev = np.roll(u, 1, axis=0)
    nxt = np.roll(u, -1, axis=0)
    determinant = cross(prev, nxt)
    t = cross(d, nxt) / np.where(abs(determinant) > 0.1, determinant, 1.0)
    corner = (
        (length < (1.6 if angular else 1.28))
        & (np.roll(length, 1) > (1.1 if angular else 2.2))
        & (np.roll(length, -1) > (1.1 if angular else 2.2))
        & (abs(determinant) > 0.48)
        & (abs(t) < 1.25)
    )
    if len(poly) - corner.sum() >= 3:
        poly[corner] += prev[corner] * t[corner, None]
        poly = poly[~np.roll(corner, 1)]
    d = np.roll(poly, -1, axis=0) - poly
    length = np.linalg.norm(d, axis=1)
    u = d / np.maximum(length[:, None], 1.0e-5)
    prev = np.roll(u, 1, axis=0)
    cos = (u * prev).sum(axis=1)
    tangent = prev + u
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 0.0001)
    smooth = cos > (0.79 if angular else 0.62)
    outgoing = np.where(smooth[:, None], tangent, u)
    incoming = np.where(smooth[:, None], tangent, prev)
    step = length[:, None] / 3

    def handle(t):
        deviation = (t - u) * step
        amount = np.linalg.norm(deviation, axis=1, keepdims=True)
        # Keep long stems and straight diagonals rigid while smoothing ovals.
        allowance = np.where(length[:, None] > 19, 0.035, 0.55)
        if angular:
            allowance = np.where(
                (abs(u).min(axis=1, keepdims=True) < 0.045) & (length[:, None] > 1.8), 0.012, allowance
            )
        return d / 3 + deviation * np.minimum(1, allowance / np.maximum(amount, 0.001))

    return (
        poly,
        poly + handle(outgoing),
        np.roll(poly, -1, axis=0) - handle(np.roll(incoming, -1, axis=0)),
    )


def trace(mask, eps=0.21, levels=(0.50,), scale=S, xy=(0, 0), shape=None):
    # ContourPy preserves the opposite winding of the counters of each glyph.
    h, w = mask.shape
    if shape is None:
        shape = (h * S, w * S)
    cg = contourpy.contour_generator(z=np.pad(clamp(mask), 1))
    buf = np.zeros(shape, "float32")
    for level in levels:
        image = Image.new("L", shape[::-1], 0)
        canvas = aggdraw.Draw(image)
        path = aggdraw.Path()
        for c in cg.lines(level):
            loop = fit_loop(c - 0.5, eps)
            if loop is None:
                continue
            p, left, r = [v * scale + xy for v in loop]
            path.moveto(*p[0])
            for a, b, q in zip(left, r, np.roll(p, -1, axis=0)):
                path.curveto(*a, *b, *q)
            path.close()
        canvas.path(path, None, aggdraw.Brush("white"))
        canvas.flush()
        buf += np.asarray(image, dtype="float32") / (255 * len(levels))
    return buf


def soft(field, sigma=0.8):
    # Integrate measured opacity isophotes with antialiasing. Preserve the
    # blur of the original layer separately from the crisp vector strokes.
    v = layer(field * 255, "soft") / 255
    return ndi.gaussian_filter(v, sigma) if np.any(sigma) else v


def profile(data, valid, axis=1, step=8, blur=1):
    """Fit color stops in areas with reliable coverage."""
    if axis == 1:
        data, valid = data.swapaxes(0, 1), valid.T
    n = data.shape[0]
    pts = []
    for i in range(0, n, step):
        j = min(n, i + step)
        sel = valid[i:j]
        if np.any(sel):
            pix = data[i:j][sel]
            pts.append([i + np.where(sel)[0].mean(), *np.median(pix, axis=0)])
    knots = np.array(pts)
    col = ndi.gaussian_filter1d(knots[:, 1:], blur, axis=0) if blur else knots[:, 1:]
    v = PchipInterpolator(knots[:, 0], col, axis=0)(coords(n).clip(knots[0, 0], knots[-1, 0]))
    return v[None, :, :] if axis == 1 else v[:, None, :]


def tiny(mask, cut=0.31):
    # Trace the connected ink envelope first, then calibrate the keyline's
    # inward offset against original total ink while protecting thin bridges.
    m = trace(mask, eps=0.135, levels=(cut,))
    erosion = cv2.erode(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    diff = m - erosion
    d = np.clip((m.sum() - mask.sum() * 16) / max(diff.sum(), 0.01), 0, 0.92)
    return m - d * diff


def ui(a, i):
    A = a[:, :, 3] / 255
    C = a[:, :, :3]
    R, G, B = C.transpose(2, 0, 1)
    if i in (10, 12):
        m = trace(A, eps=0.26, levels=(0.51, 0.55))
        return rgba(253, m), "cubic serif and counter paths in original sprite slots"
    if i in (11, 13):
        # These are a directionally blurred atlas. The horizontal exposure
        # changes by row; avoid any vertical bleed between adjacent letters.
        k = soft(A, (0.23, 1.7))
        k *= A.sum() * S * S / k.sum()
        return rgba(248, k), "integrated motion-exposure contours, horizontal filter"
    if i in (17, 19):
        k = soft(A, 1.45)
        return rgba(253, k), "integrated soft white halo contours"
    if i in (16, 18):
        col = profile(C, A > 0.90, step=18, blur=0.60)
        k = tiny(A, 0.356 if i == 18 else 0.375)
        return rgba(col, k), "cubic type contours, horizontal pink-to-crimson color stops"
    if i in (14, 20):
        # The red edge, black keyline and white face are separate shapes.
        inner = trace(A * G / 255, eps=0.18, levels=(0.44, 0.56))
        edge = trace(A * np.maximum(G / 255, 1 - R / 255), eps=0.18, levels=(0.44, 0.56))
        alpha = soft(A, 0.95)
        rgb = blend(blend(np.array([255, 0, 0]), [0, 0, 0], edge), [255] * 3, inner)
        return rgba(
            rgb, np.maximum(alpha, edge)
        ), "independent numeral faces, black keylines, red feathered outline"
    if i == 15:
        face = trace(A * (1 - G / 255), eps=0.2, levels=(0.44, 0.57))
        col = profile(C, G < 8, axis=0, step=2, blur=0.6)
        return rgba(
            blend(255, col, face), np.maximum(soft(A, 0.86), face)
        ), "serif curves, measured red vertical fill, white glow"
    raise ValueError(i)


def marks(src, i):
    # Work only on the original mark extent, with generous room for shadows.
    regions = {
        0: (190, 140, 450, 340),
        1: (90, 175, 550, 310),
        2: (245, 160, 393, 324),
        4: (92, 180, 550, 314),
        5: (35, 180, 606, 298),
        6: (35, 180, 606, 298),
    }
    left, t, r, b = regions[i]
    if i == 6:
        # Both brands use the same outline. Fit the warning variant to its
        # own baseline and pixel centers rather than tracing its stair-steps.
        src = np.asarray(Image.open(list(files())[5]).convert("RGBA"), dtype="float32")
    C = src[t:b, left:r, :3]
    R, G, B = C.transpose(2, 0, 1)
    y = np.arange(t, b)[:, None]
    x = np.arange(left, r)[None, :]
    canvas = np.full((src.shape[0] * 4, src.shape[1] * 4, 4), 255, "uint8")
    if i == 0:
        ink = trace(1 - C.min(axis=2) / 255, eps=-0.29)
        blue = trace((B - R) / 131, eps=0.22)
        yellow = trace((R - B) / 224, eps=0.20)
        col = blend(blend(blend(255, [0] * 3, ink), [25, 71, 156], blue), [255, 201, 31], yellow)
        method = "TYPE-MOON black silhouette and drawn blue/gold insets"
    if i == 1:
        palette = np.array([[135, 172, 81], [243, 154, 65]], "float32")
        weights = (255 - C) @ np.linalg.pinv(255 - palette)
        col = 255.0
        for j in range(2):
            col = blend(col, palette[j], trace(weights[:, :, j], eps=-0.19))
        method = "ECOLE two-ink coverage separation and cubic lettering"
    if i == 2:
        box = (y >= 173) & (y < 298) & (x >= 257) & (x < 381)
        ink = np.where(box, G / 255, 0)
        red = np.array([229, 0, 31])
        col = blend(255, red, np.kron(box, np.ones((4, 4), "float32")))
        # Inverted thin capitals and tiny URL need independent ink budgets.
        col = blend(col, [255] * 3, tiny(ink, 0.32))
        col = blend(col, red, arc_microtype(len(C), C.shape[1]))
        method = "ARC exact red field, inverse signature, capitals and URL paths"
    if i == 4:
        # White cutline separates the brand gradient from the gray drop shadow.
        main = y < 272
        gray = clamp(1 - R / 255)
        gray[np.abs(R - B) > 10] = 0
        col = np.repeat((255 * (1 - soft(gray, 1.15)))[:, :, None], 3, axis=2)
        top = clamp((R - B) / 199) * main
        col = blend(col, profile(C, top > 0.88, axis=0, step=2, blur=0.6), trace(top, eps=0.225))
        cap = (~main) & (R - B > 55)
        stops = []
        for j in range(len(R)):
            if cap[j].any():
                v = C[j][cap[j]]
                stops.append(
                    (
                        j,
                        *np.median(
                            v[(v[:, 0] - v[:, 2]) >= np.percentile(v[:, 0] - v[:, 2], 86)], axis=0
                        ),
                    )
                )
        stops = np.array(stops)
        ramp = PchipInterpolator(stops[:, 0], stops[:, 1:], axis=0)
        raw = ramp(np.arange(len(C)).clip(stops[0, 0], stops[-1, 0]))
        m = (R - B) / np.maximum(120, raw[:, 0] - raw[:, 2])[:, None] * (~main)
        col = blend(
            col,
            ramp(coords(len(C)).clip(stops[0, 0], stops[-1, 0]))[:, None, :],
            trace(m, eps=0.14, levels=(0.52, 0.63)),
        )
        method = (
            "FRENCH-BREAD two vertical gradients, white cutlines and independent gray shadow contours"
        )
    if i in (5, 6):
        # Restore the cyan medallion in stacked chromatic relief, then
        # independently trace its white monogram and dark-blue type.
        stop = 145 - left
        word = trace((1 - R / 255) * (x >= 145), eps=-0.27, levels=(0.405, 0.57))
        col = blend(255, [0, 5, 27], word)
        sub = C[:, :stop]
        # Stabilise the circle edge by using concentric arc geometry.
        dx = coords(stop)[None, :] + left - 91.55
        dy = coords(len(C))[:, None] + t - 239.42
        dist = np.hypot(dx, dy)
        interior = np.stack([soft(sub[:, :, c] / 255, 0.60) for c in range(3)], axis=2) * 255
        emblem = blend(255, [0, 5, 27], clamp((47.05 - dist) * S + 0.5))
        emblem = blend(emblem, interior, clamp((43.8 - dist) * S + 0.5))
        white = clamp((sub[:, :, 0] - 127) / 128) * (np.hypot(x[:, :stop] - 91.55, y - 239.42) < 43.3)
        emblem = blend(emblem, [255] * 3, trace(white, eps=0.205))
        col[:, : stop * S] = emblem
        method = "RINGWIDE concentric medallion, multichannel contours, monogram and navy type"
        if i == 6:
            # Least-squares registration parameters from the two original rasters.
            for j, (sx, sy, dx, dy) in enumerate(
                ((0.870155, 0.869620, 24.2371, 28.6559), (0.873424, 0.871076, 23.5998, 28.4624))
            ):
                xx = 0 if not j else stop * S
                region = col[:, : stop * S] if not j else col[:, stop * S :]
                tx = (left * S + xx) * sx + dx * S + (1 - sx) * (S - 1) / 2
                ty = t * S * sy + dy * S + (1 - sy) * (S - 1) / 2
                M = np.array([[sx, 0, tx], [0, sy, ty]])
                v = cv2.warpAffine(
                    u8(region),
                    M,
                    canvas.shape[1::-1],
                    flags=cv2.INTER_CUBIC,
                    borderValue=(255, 255, 255),
                )
                canvas[:, :, :3] = np.minimum(canvas[:, :, :3], v)
            return canvas, method + " registered to warning screen"
    canvas[t * S : b * S, left * S : r * S, :3] = u8(col)
    return canvas, method


def arc_microtype(height, width):
    # The tiny lowercase URL is only seven source pixels high. Stroke the
    # measured centerlines in local letter coordinates, including descenders.
    image = Image.new("L", (width * 4, height * 4), 0)
    canvas = aggdraw.Draw(image)
    paths = {
        "a": "M1 2 C1.2 .25 5 .2 5 2.3 L5 6.55 M5 2.7 C4 3.6 .6 2.6 .6 4.9 C.6 7.3 4.3 6.6 5 5",
        "r": "M.7 .3 L.7 6.8 M.7 3 Q1 .1 3.75 .8",
        "c": "M5.35 2.1 C4 -1 1 .5 .75 3 C.4 6.8 4 7.5 5.45 5",
        "s": "M5 2 C4.6 .1 .8 .1 .8 2 C.8 4 5.15 3 5.15 5 C5.15 7 .8 7 .65 5",
        "y": "M.45 .25 L3 6.25 M5.6 .25 L2.7 7.5 Q2 9.5 .4 9.1",
        "t": "M1.6 -1.9 L1.6 5 Q1.6 6.8 3.9 6.15 M.15 .8 L3.65 .8",
        "e": "M1 3.35 L5.9 3.35 C5.9 -.25 .8 -.55 .8 3.5 C.8 7.1 4.6 7.2 5.7 5.1",
        "m": "M.5 .4 L.5 6.8 M.5 2 C.5 .3 3.5 -.4 3.5 2 L3.5 6.8 M3.5 2 C3.5 .2 6.5 -.2 6.5 2 L6.5 6.8",
        "w": "M.45 .25 L2.3 6.35 L4 .35 L5.85 6.35 L7.65 .25",
        "o": "M3.45 .6 C-.3 .6 -.3 6.4 3.45 6.4 C7.15 6.4 7.15 .6 3.45 .6 Z",
        "k": "M1.35 -2.4 L1.35 6.8 M5.7 .35 L1.35 4.1 M3.2 2.7 L6.2 6.6",
        ".": "M1.1 5.55 L1.1 6.85",
        "j": "M2 .4 L2 7.35 Q2 9.5 .1 9 M2 -2.15 L2 -.9",
        "p": "M1.1 .4 L1.1 9.1 M1.1 2 C3.1 -.8 6 .8 6 3.45 C6 6.3 3.1 7.6 1.1 5",
    }
    starts = [0, 9, 14, 22, 29, 36, 44, 50, 58, 66, 75, 83, 88, 96, 105, 112, 117]
    for label, start in zip("arcsystemworks.jp", starts, strict=True):
        import re

        def transform(m):
            return str(float(m[0]) * 4)

        scaled = re.sub(r"-?(?:\d+\.?\d*|\.\d+)", transform, paths[label])
        canvas.symbol(((12 + start) * 4, 142 * 4), aggdraw.Symbol(scaled), aggdraw.Pen("white", 4.55))
    canvas.flush()
    return np.asarray(image, dtype="float32") / 255


def masthead(a):
    h, w = a.shape[:2]
    A = a[:, :, 3] / 255
    R, G, B = a[:, :, :3].transpose(2, 0, 1)
    y = np.arange(h)[:, None]
    x = np.arange(w)[None, :]
    yy = coords(h)[:, None]
    xx = coords(w)[None, :]
    # Infer each gradient from the darkest opaque part of a full-size stem.
    m0 = (x < 438) & (A > 0.999)
    ink = []
    for j in range(122, 181):
        samples = a[j, m0[j], :3]
        ink.append(np.percentile(samples, 3, axis=0))
    knots = np.arange(122, 181)
    gradient = PchipInterpolator(knots, ndi.gaussian_filter1d(np.array(ink), 1.0, axis=0))
    c = gradient(np.arange(h).clip(122, 180))
    panel = (x > 438) & (x < 508)
    core = clamp((255 - G) / (255 - c[:, 1:2])) * (A > 0.994) * (~panel)
    shape = clamp(A * G / 255 + core)
    shape = np.where(panel, ((x >= 443) & (x <= 503) & (y >= 109) & (y <= 192)).astype(float), shape)
    # Keep the hairline frame and its reverse-gradient O independent.
    face = trace(shape, eps=-0.22, levels=(0.43, 0.57))
    key = trace(core, eps=-0.205, levels=(0.415, 0.54))
    fill = gradient(coords(h).clip(122, 180))[:, None, :]
    rgb = blend(255, fill, key)
    interior = (xx > 444.88) & (xx < 501.87) & (yy > 110.89) & (yy < 190.12)
    letter = (x >= 450) & (x <= 497) & (y > 115) & (y < 188)
    red = np.max(np.where(letter, R, 0), axis=1)
    col = np.array(
        [
            np.percentile(a[j, letter[j] & (R[j] > 0.93 * red[j]), :3], 85, axis=0)
            for j in range(120, 182)
        ]
    )
    reverse = PchipInterpolator(np.arange(120, 182), ndi.gaussian_filter1d(col, 0.9, axis=0))
    o = trace(R * letter / np.maximum(red[:, None], 1), eps=0.22)
    boxed = reverse(coords(h).clip(120, 181))[:, None, :] * o[:, :, None]
    rgb = np.where(interior[:, :, None], boxed, rgb)
    # Fit the black shadow offset and falloff using only visible shadow pixels.
    from scipy.optimize import least_squares

    q = (y >= 105) & (y <= 202) & (shape < 0.015)

    def fit(v):
        dx, dy, sd, k = v
        base = cv2.GaussianBlur(shape, (0, 0), sd)
        shadow = ndi.shift(base, (dy, dx), order=1)
        return shadow[q] * k - A[q]

    dx, dy, sd, k = least_squares(
        fit, [2.0, 3.0, 1.9, 0.55], bounds=([0, 0, 0.35, 0.05], [7, 7, 5.0, 1.0])
    ).x
    sh = ndi.shift(cv2.GaussianBlur(face, (0, 0), sd * S), (dy * S, dx * S), order=1) * k
    alpha = face + (1 - face) * sh
    rgb *= face[:, :, None] / np.maximum(alpha[:, :, None], 1.0e-6)
    return (
        rgba(rgb, alpha),
        f"main stem and white keyline curves, reverse O, shadow dx {dx:.2f} dy {dy:.2f} sigma {sd:.2f} density {k:.3f}",
    )


def subtitle(a):
    h, w = a.shape[:2]
    y = np.arange(h)[:, None]
    R, G, B = a[:, :, :3].transpose(2, 0, 1)
    alpha = soft(a[:, :, 3] / 255, 1.35)
    stops = [203, 209, 213, 216, 219, 222, 226, 229, 231]
    colors = [
        [0, 0, 0],
        [0, 0, 0],
        [13, 0, 19],
        [35, 0, 42],
        [60, 0, 70],
        [87, 0, 100],
        [117, 0, 133],
        [130, 0, 151],
        [138, 0, 161],
    ]
    ramp = PchipInterpolator(stops, colors)
    bg = np.array([149.0, 0.0, 65.0])
    d = ramp(y.clip(203, 231)) - bg
    white = G / 255
    delta = a[:, :, :3] - bg[None, None, :] - white[:, :, None] * (255 - bg[None, None, :])
    inner = clamp((delta * d).sum(2) / np.sum(d * d, axis=2)) * ((y >= 202) & (y <= 234))
    outer = trace(clamp(white + inner), eps=-0.165, levels=(0.4, 0.56))
    # Render both measured horizontal rules as exact parallel line segments.
    rawy = coords(h)[:, None]
    rawx = coords(w)[None, :]
    outer = np.where((rawy < 201.7) | (rawy > 233.8), 0, outer)
    bars = np.minimum(abs(rawy - 200.23), abs(rawy - 235.23))
    outer = np.maximum(
        outer, clamp((1.32 - bars) * S + 0.5) * clamp((212.24 - abs(rawx - 316)) * S + 0.5)
    )
    key = tiny(inner, 0.37)
    fill = ramp(coords(h).clip(203, 231))[:, None, :]
    rgb = blend(blend(bg, [255] * 3, outer), fill, key)
    return rgba(
        rgb, np.maximum(alpha, outer * 0.965)
    ), "purple ink unmixing, white outlines and rules over original red halo"


def demo_word():
    # Glyph extents measured directly from the nine-pixel demonstration line.
    outlines = {
        "D": "M0 0 L2.8 0 C8.7 0 8.7 9 2.8 9 L0 9 Z M1.65 1.30 L1.65 7.7 L2.65 7.7 C6.7 7.7 6.7 1.3 2.65 1.3 Z",
        "E": "M0 0 L6.25 0 L6.25 1.35 L1.6 1.35 L1.6 3.66 L5.98 3.66 L5.98 5 L1.6 5 L1.6 7.65 L6.36 7.65 L6.36 9 L0 9 Z",
        "M": "M0 0 L2.3 0 L4.15 6.66 L6.18 0 L8.45 0 L8.45 9 L6.9 9 L6.9 2.15 L4.85 9 L3.44 9 L1.52 2.15 L1.52 9 L0 9 Z",
        "O": "M4.1 -.15 C9.6 -.15 9.6 9.15 4.1 9.15 C-1.4 9.15 -1.4 -.15 4.1 -.15 Z M4.1 1.12 C.8 1.12 .8 7.88 4.1 7.88 C7.4 7.88 7.4 1.12 4.1 1.12 Z",
        "N": "M0 0 L1.66 0 L5.55 6.4 L5.55 0 L7.07 0 L7.07 9 L5.5 9 L1.54 2.47 L1.54 9 L0 9 Z",
        "S": "M6.5 2.62 L4.94 2.62 C4.8 .64 1.7 .69 1.7 2.28 C1.7 4.0 6.84 3.24 6.84 6.45 C6.84 10.07 .12 10.14 .02 6.10 L1.57 6.10 C1.72 8.43 5.22 8.46 5.22 6.65 C5.22 4.77 .1 5.64 .1 2.4 C.1 -.9 6.17 -1.21 6.5 2.62 Z",
        "T": "M0 0 L7.4 0 L7.4 1.4 L4.5 1.4 L4.5 9 L2.9 9 L2.9 1.4 L0 1.4 Z",
        "R": "M0 0 L3.7 0 C7.45 0 7.8 4.3 5.03 5 L7.04 9 L5.22 9 L3.45 5.34 L1.65 5.34 L1.65 9 L0 9 Z M1.65 1.29 L1.65 4.07 L3.3 4.07 C5.54 4.07 5.54 1.29 3.3 1.29 Z",
        "A": "M0 9 L3.15 0 L4.94 0 L8.22 9 L6.46 9 L5.7 6.77 L2.38 6.77 L1.63 9 Z M4 1.9 L2.73 5.48 L5.30 5.48 Z",
        "I": "M.38 0 L2.55 0 L2.55 .8 L2.27 .8 L2.27 8.2 L2.55 8.2 L2.55 9 L.38 9 L.38 8.2 L.65 8.2 L.65 .8 L.38 .8 Z",
    }
    image = Image.new("L", (1024, 384), 0)
    canvas = aggdraw.Draw(image)
    starts = [
        61.19,
        72.03,
        82.05,
        94.25,
        106.34,
        117.37,
        126.68,
        138.28,
        148.36,
        159.7,
        170.02,
        176.26,
        188.13,
    ]
    import re

    for label, x in zip("DEMONSTRATION", starts, strict=True):
        scaled = re.sub(r"-?(?:\d+\.?\d*|\.\d+)", lambda m: str(float(m[0]) * 4), outlines[label])
        canvas.symbol((x * 4, 75.25 * 4), aggdraw.Symbol(scaled), None, aggdraw.Brush("white"))
    canvas.flush()
    return np.asarray(image, dtype="float32") / 255


def demonstration(a, background_only=False):
    # The small composite uses the same two title plates. Register the vector
    # masters and reconstruct the remaining rays and minute caption as isophotes.
    P = list(files())
    h, w = a.shape[:2]
    y, x = np.mgrid[:h, :w]
    A = a[:, :, 3] / 255
    pre = a[:, :, :3] * A[:, :, None] / 255
    channels = np.dstack([pre, A])
    items = []
    for j, render, params in (
        (7, masthead, (0.341136, 0.335281, 18.24528, -21.8375)),
        (8, subtitle, (0.343442, 0.341267, 17.66477, -22.79986)),
    ):
        sx, sy, dx, dy = params
        ref = np.array(Image.open(P[j]).convert("RGBA"), dtype="float32")
        if not background_only:
            regen, _ = render(ref)
        # Remove old keylines using each registered master as a mask. Preserve
        # the separate plum-colored glow under the second plate.
        shape = ref[:, :, 3] / 255 if j == 7 else ref[:, :, 1] / 255
        small = ndi.map_coordinates(shape, [(y - dy) / sy, (x - dx) / sx], order=1)
        hold = cv2.dilate(
            (small > (0.41 if j == 7 else 0.13)).astype("uint8"), np.ones((3, 3), "uint8")
        )
        if j == 7:
            hold[(x >= 225) & (y >= 38)] = 0
        else:
            hold[(x >= 79) & (x < 173) & (y >= 46) & (y <= 56)] = 1
        if background_only:
            for c in range(4):
                channels[:, :, c] = clamp(cv2.inpaint(channels[:, :, c], hold, 3, cv2.INPAINT_NS))
            continue
        alpha = regen[:, :, 3:].astype("float32") / 255
        rgba_float = np.dstack([regen[:, :, :3].astype("float32") / 255 * alpha, alpha])
        M = np.array(
            [[sx, 0, dx * S + (1 - sx) * (S - 1) / 2], [0, sy, dy * S + (1 - sy) * (S - 1) / 2]]
        )
        item = cv2.warpAffine(rgba_float, M, (w * S, h * S), flags=cv2.INTER_CUBIC)
        if j == 8:
            lit = item[:, :, 3:] * np.array([0.11, 0.065, 0.12])
            item[:, :, :3] = clamp(item[:, :, :3] * [0.96, 0.72, 0.80] + lit)
            item[:, :, 3] *= 0.96
            item[:, :, :3] *= 0.96
        items.append(clamp(item))
        for c in range(4):
            channels[:, :, c] = clamp(cv2.inpaint(channels[:, :, c], hold, 3, cv2.INPAINT_NS))
    keep = (x > 56) & (x < 199) & (y >= 74) & (y <= 86)
    channels[keep] = 0
    smalltype = (
        ((x >= 113) & (x <= 140) & (y >= 60) & (y <= 64))
        | ((x >= 225) & (x <= 229) & (y >= 38) & (y <= 43))
    ).astype("uint8")
    smalltype[(x >= 69) & (x <= 183) & (y >= 65) & (y <= 70)] = 1
    for c in range(4):
        channels[:, :, c] = clamp(cv2.inpaint(channels[:, :, c], smalltype, 3, cv2.INPAINT_NS))
    mask = soft(channels[:, :, 3], 0.55)
    col = np.stack([soft(channels[:, :, c], 0.48) for c in range(3)], axis=2)
    for item in items:
        col = col * (1 - item[:, :, 3:]) + item[:, :, :3]
        mask = mask * (1 - item[:, :, 3]) + item[:, :, 3]
    # Restore the red horizontal bloom lost underneath the tiny caption.
    xh = coords(w)[None, :]
    yh = coords(h)[:, None]
    radiance = np.exp(-0.5 * ((xh - 126.6) / 13.6) ** 2 - 0.5 * ((yh - 61.6) / 2.1) ** 2)
    col = clamp(col + radiance[:, :, None] * np.array([0.78, 0.073, 0.079]))
    mask = np.maximum(mask, col.max(2))
    if background_only:
        return rgba(255 * col / np.maximum(mask[:, :, None], 0.001), mask)
    mini = mini_symbols()
    hot = ndi.gaussian_filter(mini, 2.2)
    tint = np.where(
        (coords(h)[:, None, None] > 55), np.array([1.0, 0.68, 0.67]), np.array([0.91, 0.91, 0.96])
    )
    col = clamp(col + hot[:, :, None] * 0.31)
    col = col * (1 - mini[:, :, None]) + mini[:, :, None] * tint
    mask = mask * (1 - mini) + mini
    line = caption()
    glow = ndi.gaussian_filter(cv2.dilate(line, np.ones((6, 6), "uint8")), 1.4)
    col = col * (1 - 0.90 * glow[:, :, None])
    mask = mask * (1 - 0.90 * glow) + 0.90 * glow
    col = col * (1 - line[:, :, None]) + line[:, :, None] * 0.50
    mask = mask * (1 - line) + line
    m = demo_word()
    dark = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (10, 10)), anchor=(4, 4))
    dark = ndi.gaussian_filter(dark, 0.85)
    col = col * (1 - dark[:, :, None]) + m[:, :, None]
    mask = mask * (1 - dark) + dark
    # Calibrate the miniaturized aura to the original aggregate intensity.
    gain = pre.sum() * S * S / np.maximum(col.sum(), 0.001)
    col = np.minimum(col * gain, mask[:, :, None])
    return (
        rgba(255 * col / np.maximum(mask[:, :, None], 0.001), mask),
        "registered title masters, hand-traced DEMONSTRATION, light-field contours and traced MBAACC_AOU microcaption",
    )


def title(a, i):
    if i == 7:
        return masthead(a)
    if i == 8:
        return subtitle(a)
    return demonstration(a)


def mini_symbols():
    # Preserve the miniature TM and the visible "Current Code" centerline.
    import re

    image = Image.new("L", (1024, 384), 0)
    canvas = aggdraw.Draw(image)
    master = {
        "C": "M3 1 C2 -1 .3 -.3 .3 2 C.3 4.4 2 4.8 3 3.2",
        "u": "M.3 1 L.3 3.4 C.3 4.6 2 4.5 2 3.4 L2 1 M2 3.3 L2 4.2",
        "r": "M.35 1 L.35 4.25 M.35 2.4 Q.8 .9 1.9 1.25",
        "e": "M.25 2.7 L2.3 2.7 C2.25 .6 .3 .6 .3 2.7 C.3 4.2 1.7 4.65 2.25 3.45",
        "n": "M.3 1 L.3 4.2 M.3 2.2 C.45 .7 2 .7 2 2.3 L2 4.2",
        "t": "M.75 .3 L.75 3.8 Q.75 4.25 1.48 4 M0 1.24 L1.5 1.24",
        "o": "M1.2 1.15 C-.12 1.15 -.12 4.13 1.2 4.13 C2.6 4.13 2.6 1.15 1.2 1.15 Z",
        "d": "M2 0 L2 4.2 M1.85 1.5 C-.4 -.15 -.48 5.45 2 3.79",
    }
    starts = [113.2, 116.7, 119.35, 121.4, 123.6, 126.35, 128.8, 130.65, 133.8, 136.3, 138.9]
    for label, x in zip("CurrentCode", starts, strict=True):
        path = re.sub(r"-?(?:\d+\.?\d*|\.\d+)", lambda m: str(float(m[0]) * 4), master[label])
        canvas.symbol((x * 4, 60.06 * 4), aggdraw.Symbol(path), aggdraw.Pen("white", 2.92))
    canvas.symbol(
        (898.4, 153.6),
        aggdraw.Symbol("M0 0 L7.8 0 M3.9 0 L3.9 18 M10.5 18 L10.5 0 L15 13 L19.8 0 L19.8 18"),
        aggdraw.Pen("white", 2.55),
    )
    canvas.flush()
    return np.asarray(image, dtype="float32") / 255


def caption():
    # Matched against the companion MBAACC_AOU screen, x340..535 y255..261.
    # Hermes has no visible grave above the second e on that artwork.
    import re

    shapes = {
        "H": (7, "M0 0V10 M7 0V10 M0 5H7"),
        "o": (6, "M3 3 C-1 3 -1 10 3 10 C7 10 7 3 3 3Z"),
        "l": (1.3, "M.6 0V10"),
        "g": (6, "M6 3V10 C6 13 1 13 0 11.2 M6 4.5 C4 1.6 0 2.6 0 6.4 C0 10 4 10.5 6 8"),
        "r": (4.4, "M0 3V10 M0 5.4 Q1.1 2.3 4.4 3.3"),
        "a": (6, "M.4 4.2 C1.9 2.2 5.5 2.7 5.5 5V10 M5.5 6 C2 6 0 6.4 0 8 C0 10.3 3.3 10.8 5.5 8.7"),
        "m": (9, "M0 3V10 M0 4.5 C2 2 4.5 2.9 4.5 5V10 M4.5 4.5 C6.5 2 9 2.9 9 5V10"),
        "S": (6.8, "M6.4 2.3 C6 -1 0 -.6 0 2.3 C0 5.7 6.6 4 6.6 7.4 C6.6 10.7 .4 11 0 7.4"),
        "u": (5.5, "M0 3V7.5 C0 10.4 3.5 10.9 5.5 8.4 M5.5 3V10"),
        "e": (6, "M0 6H5.9 C5.9 1.9 0 1.7 0 6.5 C0 10.3 3.8 10.8 5.7 8.8"),
        "A": (8, "M0 10L4 0L8 10 M1.3 6.8H6.7"),
        "i": (1.5, "M.6 3V10 M.6 0V1.3"),
        "n": (5.5, "M0 3V10 M0 4.5 C2 2 5.5 2.5 5.5 5.5V10"),
        ",": (1.8, "M1 8.6V10L0 11.9"),
        "T": (7.5, "M0 0H7.5 M3.75 0V10"),
        "s": (5, "M4.8 4.7 C4.6 2.4 .1 2.3 .1 4.8 C.1 7.1 4.9 5.7 4.9 8.3 C4.9 10.4 .4 10.7 0 8.3"),
        "B": (6.7, "M0 0V10H3.4 C7.8 10 7.6 5 3.5 5 H0 M0 0H3 C7.2 0 7.3 5 3 5"),
        "c": (5.5, "M5.5 4.6 C4.4 2 0 2.4 0 6.5 C0 10.3 4.3 11 5.5 8.2"),
        "k": (5.8, "M0 0V10 M5.4 3L0 7 M2.5 5.15L5.8 10"),
        "L": (6.25, "M0 0V10H6.25"),
        "d": (6, "M6 0V10 M6 4.3 C3 1.6 0 3.4 0 6.6 C0 10.2 3.7 11 6 8.7"),
        ".": (1.5, "M.7 8.7V10"),
    }
    words = "Hologram Summer Again, Tri Hermes Black Land."
    widths = [5 if c == " " else shapes[c][0] + 2.55 for c in words]
    image = Image.new("L", (1024, 384), 0)
    canvas = aggdraw.Draw(image)
    pos = 0
    for c, advance in zip(words, widths):
        if c != " ":
            path = aggdraw.Path()
            x, y = 0.0, 0.0
            for op, nums in re.findall("([A-Z])([^A-Z]*)", shapes[c][1]):
                values = [float(v) for v in nums.split()]
                if op == "V":
                    values = [x, *values]
                    op = "L"
                if op == "H":
                    values = [*values, y]
                    op = "L"
                if op == "Z":
                    path.close()
                    continue
                x, y = values[-2:]
                pts = np.array(values).reshape(-1, 2)
                pts[:, 0] = 284 + (pts[:, 0] + pos) * 445 / sum(widths)
                pts[:, 1] = 264.6 + pts[:, 1] * 1.48
                if op == "M":
                    path.moveto(*pts[0])
                if op == "L":
                    path.lineto(*pts[0])
                if op == "C":
                    path.curveto(*pts.ravel())
                if op == "Q":
                    path.curveto(*pts[0], *pts[0], *pts[1])
            canvas.path(path, aggdraw.Pen("white", 1.87))
        pos += advance
    canvas.flush()
    return np.asarray(image, dtype="float32") / 255
