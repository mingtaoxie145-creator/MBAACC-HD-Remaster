import cv2
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from scipy.interpolate import PchipInterpolator

from .paths import RAW

groups = {
    "c_sel_AA": "csel_Chain00 csel_Chain01 csel_Disk00 csel_Disk01 csel_ef00",
    "nextstage_AA": "map_bar00 map_ef00 map_ef01 map_infoBGbar map_infoBGL map_infoBGS map_m02 map_m03 map_m04 map_Shutter00 map_Shutter01",
    "BgSelect": "stsel_cursor00",
    "Command": "sys_com01 sys_com03",
    "gauge_AA": "gauge06 gauge08",
    "ranking_AA": "rank_circle00 rank_circle01 rank_line00",
    "RoundCall_AA/Ko": "ko_Circle00 ko_cresent00 ko_disk00 ko_flash00 ko_line00",
    "RoundCall_AA/round": "rd_disk00 rd_disk01 rd_eff01 rd_Flare00",
    "system": "ef21 eff00 eff01 Flare00 linetex menu_sel menu_window00 monitor",
    "vsdemo_AA": "vs_ber00 vs_cutbg00",
    "win_AA": "win_light00 win_line00 win_wave00 win_wave01 win_win02",
    "windemo": "win_win00_m win_win00",
}
paths = [RAW / "grp" / g / (p + ".png") for g, s in groups.items() for p in s.split()] + sorted(
    (RAW / "story/window").glob("*.png")
)


def read(i):
    return np.asarray(Image.open(paths[i]).convert("RGBA"))


S = 4


def grid(n):
    return (np.arange(n * S, dtype=np.float32) + 0.5) / S - 0.5


def canvas(a):
    return np.zeros((len(a) * S, a.shape[1] * S, 4), np.uint8)


def byte(z):
    return np.rint(np.clip(z, 0, 255)).astype(np.uint8)


def curve(v, x):
    v = np.asarray(v)
    return np.stack([np.interp(x, np.arange(len(v)), c) for c in v.T], axis=-1)


def ruled(i, a):
    h, w = a.shape[:2]
    out = canvas(a)
    if i in (8, 9, 39, 44):
        cuts = np.r_[0, 1 + np.flatnonzero(np.any(a[1:] != a[:-1], axis=(1, 2))), h]
        for t, b in zip(cuts, cuts[1:]):
            out[t * S : b * S] = a[t, 0]
        return out, "solid rules " + str(cuts.tolist())
    if i in (7, 13, 23, 42):
        vertical = i != 7
        src = a if vertical else a.swapaxes(0, 1)
        profile = np.mean(src, axis=1)
        if i in (7, 13):
            # Recover the white light colour by alpha weighting the source
            # photosites. Suppress low-alpha RGB quantization noise.
            profile[:, :3] = np.sum(src[:, :, :3].astype(float) * src[:, :, 3:], axis=1) / np.maximum(
                1, src[:, :, 3:].sum(1)
            )
            profile[profile[:, 3] < 32, :3] = 255
        arr = byte(curve(profile, grid(len(src))))
        out[:] = arr[:, None] if vertical else arr[None, :]
        return out, "axial gradient with measured colour stops"
    bands = {
        17: [0, 2, 22, 25, 46, 48, 64],
        18: [0, 22, 24, 46, 48, 64],
        41: [0, 2, 3, 5, 6, 8],
        47: [0, 3, 5, 8],
    }[i]
    for t, b in zip(bands, bands[1:]):
        profile = np.mean(a[t:b], axis=0)
        out[S * t : S * b] = byte(curve(profile, grid(w)))
    return out, "horizontal gradient bands " + str(bands)


def polar(a, cx, cy, step=0.25):
    # Fit the optical response to annular samples in premultiplied colour.
    h, w = a.shape[:2]
    r = np.hypot(np.arange(w) - cx, np.arange(h)[:, None] - cy)
    k = np.rint(r / step).astype(int).ravel()
    count = np.bincount(k)
    use = count > 0
    radii = np.bincount(k, r.ravel())[use] / count[use]
    alpha = a[:, :, 3].astype(float).ravel()
    mass = np.bincount(k, alpha)[use]
    profiles = []
    for c in range(3):
        color = np.bincount(k, alpha * a[:, :, c].ravel())[use]
        profiles.append(np.interp(radii, radii[mass > 0], color[mass > 0] / mass[mass > 0]))
    profiles.append(mass / count[use])
    out = canvas(a)
    for t in range(0, len(out), 128):
        dist = np.hypot(grid(w) - cx, grid(h)[t : t + 128, None] - cy)
        for c, p in enumerate(profiles):
            out[t : t + 128, :, c] = byte(np.interp(dist, radii, p))
    return out


def radial(i, a):
    h, w = a.shape[:2]
    cx, cy = {27: (127.83, 127.74), 22: (-272.5, 239.5)}.get(i, ((w - 1) / 2, (h - 1) / 2))
    return polar(a, cx, cy, 0.125 if i in (21, 22, 30) else 0.4), f"radial response about {cx},{cy}"


def visible(x):
    z = x.astype(np.float32)
    z[:, :, :3] *= z[:, :, 3:] / 255
    return z


def compare(a, b):
    # Area integration only for validation, never used to build an asset.
    h, w = a.shape[:2]
    reduced = cv2.resize(visible(b), (w, h), interpolation=cv2.INTER_AREA)
    err = np.max(np.abs(visible(a) - reduced), axis=2)
    mask = (a[:, :, 3] > 0) | (reduced[:, :, 3] > 0)
    return float(np.mean(err[mask])), float(np.percentile(err[mask], 99)), float(err.max())


first = dict.fromkeys((7, 8, 9, 13, 17, 18, 23, 39, 41, 42, 44, 47), ruled)
first.update(dict.fromkeys((27, 31, 43), radial))


def shutter(i, a):
    out = canvas(a)
    x = grid(512)[None, :] + 0.5
    y = grid(512)[:, None] + 0.5
    k = x + 0.6 * y
    left = i == 14
    distance = (464.6 - k) if left else (k - 334.4)
    cover = np.clip(0.5 + S * distance / np.hypot(1, 0.6), 0, 1)
    cover[(y >= 480) | (x >= 511)] = 0
    out[:, :, :3] = [74, 69, 90]
    out[:, :, 3] = byte(cover * 255)
    for margin, intercept, thickness, color in [
        (14, 449 if left else 350, 2.55, [251, 250, 251]),
        (30, 428 if left else 372, 2.3, [132, 125, 140]),
    ]:
        depth = (intercept - k) if left else (k - intercept)
        band = (y >= margin) & (y < 480 - margin)
        horizontal = (y < margin + 2) | (y >= 478 - margin)
        frac = (
            np.clip(
                0.5 + S * (np.where(horizontal, depth, np.minimum(depth, thickness - depth))) / 1.166,
                0,
                1,
            )
            * band
        )
        out[:, :, :3] = byte(
            out[:, :, :3] * (1 - frac[:, :, None]) + np.array(color) * frac[:, :, None]
        )
    out[cover == 0] = 0
    return out, "3:5 slanted shutter and two inset rules"


def cursor(i, a):
    out = canvas(a)
    out[:, :, :3] = 255
    out[6 * S : 26 * S, : 209 * S] = byte(curve(a[6:26, :209].mean(0), grid(209)))
    out[42 * S : 43 * S] = 255
    x = grid(256)[None, :] + 0.5
    y = grid(64)[:, None] + 0.5
    d = np.minimum(x - 234, (247 - x - np.abs(y - 16) * 1.625) / np.hypot(1, 1.625))
    k = d > -3.5
    out[k, :3] = byte(np.clip(d[k, None] * S + 0.5, 0, 1) * 255)
    out[k, 3] = byte(np.interp(d[k], [-3.5, -2.5, -1.5, -0.5, 0], [0, 10, 65, 195, 255]))
    return out, "cursor triangle with edge shadow and separate faded bar"


def soft_field(i, a):
    # Recover the smooth falloff using low-rank products of orthogonal
    # one-dimensional gradient modes. Keep the hard clipping boundary.
    out = canvas(a)
    w = 309 if i == 10 else a.shape[1]
    src = a[:, :w, 3].astype(float)
    u, s, v = np.linalg.svd(src, full_matrices=False)
    n = 4 if i == 38 else 5
    p = PchipInterpolator(np.arange(len(a)), u[:, :n] * s[:n])(grid(len(a)).clip(0, len(a) - 1))
    q = PchipInterpolator(np.arange(w), v[:n].T)(grid(w).clip(0, w - 1))
    out[:, : w * S, 3] = byte(np.clip(p @ q.T, 0, src.max()))
    if i == 38:
        out[:, :, 0] = 255
    return out, f"clipped opacity field with {n} separable gradient modes"


def wave(i, a):
    out = canvas(a)
    h, w = a.shape[:2]
    # The upper silhouette is a hard edge. Estimate subpixel coverage
    # against the locally measured peak and fit a continuous centreline.
    alpha = a[:, :, 3].astype(float)
    peak = alpha.max(0)
    top = np.argmax(alpha > peak * 0.04, axis=0)
    edge = top + 0.5 - alpha[top, np.arange(w)] / peak
    edge = ndi.gaussian_filter1d(edge, 1.75, mode="nearest")
    x = grid(w).clip(0, w - 1)
    y = grid(h)[:, None]
    d = y - PchipInterpolator(np.arange(w), edge)(x)
    levels = np.arange(0, 65)
    fades = np.stack(
        [np.interp(levels + e, np.arange(h), row, right=0) for e, row in zip(edge, alpha.T)]
    )
    fades[:, :2] = peak[:, None]
    # Vary the local thickness along the curve, smoothing compression noise.
    fades = ndi.gaussian_filter1d(fades, 2.0, axis=0)
    stop = np.rint(x).astype(int)
    j = np.floor(d).clip(0, 63).astype(int)
    profile = fades[stop, j] + (fades[stop, j + 1] - fades[stop, j]) * (d - j).clip(0, 1)
    out[:, :, 3] = byte(profile * np.clip(0.5 + S * d, 0, 1))
    out[:, :, 0] = 252
    return out, "subpixel traced wave edge and local vertical light falloff"


def twin(i, a):
    out = canvas(a)
    for x in [0, 32]:
        out[:, x * S : (x + 32) * S] = polar(a[:, x : x + 32], 15.5, 15.5, 0.5)
    return out, "paired pink radial indicators"


def disk(i, a):
    # Trace cross-sections of the antialiased ink as vector isolines.
    from contourpy import contour_generator

    alpha = a[:, :, 3]
    lines = contour_generator(z=alpha)
    ink = np.zeros((len(a) * S, a.shape[1] * S), np.float32)
    for level in np.linspace(0, 179, 33)[1:] - 179 / 64:
        polys = []
        for path in lines.lines(level):
            if len(path) < 4:
                continue
            pts = ndi.gaussian_filter1d(path[:-1], 1.15, axis=0, mode="wrap")
            polys.append(np.rint(((pts + 0.5) * S - 0.5) * 16).astype(np.int32))
        layer = np.zeros_like(ink, dtype=np.uint8)
        cv2.fillPoly(layer, polys, 255, lineType=cv2.LINE_AA, shift=4)
        ink += layer * (179 / (32 * 255))
    out = canvas(a)
    out[:, :, :3] = [81, 58, 247]
    out[:, :, 3] = byte(ink)
    return out, "arc and spindle traced at 32 ink density levels"


second = dict.fromkeys((4, 6, 12, 21, 22, 30), radial)
second.update(
    {
        3: disk,
        10: soft_field,
        11: twin,
        14: shutter,
        15: shutter,
        16: cursor,
        38: soft_field,
        45: wave,
        46: wave,
    }
)


def pink(i, a):
    out = twin(i, a)[0]
    x = grid(32)[None, :] - 15.5
    y = grid(32)[:, None] - 15.5
    r = np.hypot(x, y)
    rim = np.clip((r - 7.1) * 1.8, 0, 1) * np.clip((9.45 - r) * 1.4, 0, 1)
    dark = np.clip((np.minimum(abs(x), abs(y)) - 3.4) * 2.2, 0, 1)
    z = out[:, : 32 * S, :3]
    z[:] = byte(
        z * (1 - rim[:, :, None])
        + rim[:, :, None] * (np.array([156, 0, 165]) - dark[:, :, None] * np.array([82, 0, 83]))
    )
    return out, "paired pink radial indicators, four dark rim arcs"


def beveled(i, a):
    out = canvas(a)
    out[:, :, 3] = 255
    x = grid(544)[None, :] + 0.5
    y = grid(112)[:, None] + 0.5
    face = curve(a[5:78:4].mean(0), grid(544))
    edge = curve(a[:2].mean(0), grid(544))
    bands = (np.floor(y) % 4 == 1) | (np.floor(y) % 4 == 2)
    body = np.where(bands, face[:, 0], 0)
    bevel = np.clip(y - 79, 0, 16)
    border = np.where((y > 78) & (y < 95), 2.83, 2)
    shade = np.where((x - bevel < border) | (y < 2) | (y >= 110), edge[:, 0], body)
    out[:, :, :3] = byte(np.where(x >= bevel, shade, 0))[:, :, None]
    return out, "masked scanline panel with 45 degree bevel and edge fade"


def speech(i, a):
    out = canvas(a)
    x = grid(128)[None, :] + 0.5
    y = grid(256)[:, None] + 0.5
    cut = 77.5 - (y - 134) * 0.45
    inside = (y < 144) | ((x >= 50) & (x < cut + 2.2) & (y >= 134))
    out[inside, 3] = 137
    stroke = ((y >= 8) & (y < 10)) | ((y >= 134) & (y < 136) & ((x <= 52) | (x >= cut)))
    stroke |= (y >= 134) & (x >= 50) & (x < cut + 2.2) & ((x < 52) | (x > cut))
    out[stroke] = 255
    out[208 * S : 210 * S] = byte(curve(a[208:210].mean(0), grid(128)))
    return out, "dialogue panel with triangular tail and fading underline"


def story(i, a):
    out = canvas(a)
    y = grid(512)[:, None] + 0.5
    x = grid(512)[None, :] + 0.5
    bottom = np.flatnonzero(a[:, 0, 3])[-1] + 1
    out[: bottom * S, : 64 * S, 3] = byte(
        np.interp(grid(bottom), np.arange(bottom), a[:bottom, :64, 3].mean(1))
    )[:, None]
    for t, b in [(437, 440), (440, 464), (464, 488), (488, 512)]:
        out[t * S : b * S, 399 * S : 440 * S] = a[t, 399]
    for j, (left, width) in enumerate([(441, 21), (467, 18), (492, 16)]):
        for fill, mid in [(True, 451), (False, 475)]:
            dx = x - left
            dy = abs(y - mid)
            edge = width + 1 + (1 if j == 0 else 0) - 2 * dy
            tri = (dx >= 0) & (dx < width) & (dx < edge)
            if not fill:
                shadow = (dx >= 0) & (dx < width + 1) & (dx < edge + 2) & ((dx < 3) | (dx >= edge - 4))
                out[shadow] = [0, 0, 0, 255]
                tri &= (dx < 2) | (dx >= edge - 4)
            out[tri] = 255
    # Repeated folded page icon: frame, triangular fold and short rules.
    for left, top in [(442, 491), (467, 492), (493, 491)]:
        for offset, color in [(1, [0, 0, 0, 255]), (0, [255] * 4)]:
            u = x - left - offset
            v = y - top - offset
            page = (u >= 0) & (u < 18) & (v >= 0) & (v < 18) & (u <= v + 13)
            ink = (u < 1) | (u >= 17) | (v >= 17)
            if not offset:
                ink |= (v < 1) | ((u >= 12) & (v < 6))
            else:
                ink |= (u >= 12) & (v >= 5) & (v < 6)
            for row, segments in [
                (2, [(2, 12)]),
                (5, [(2, 6), (7, 9), (10, 13)]),
                (8, [(2, 4), (5, 14), (15, 16)]),
                (11, [(2, 8), (9, 16)]),
                (14, [(2, 5), (6, 9), (10, 16)]),
            ]:
                for lo_value, r in segments:
                    ink |= (u >= lo_value) & (u < r) & (v >= row) & (v < row + 1)
            out[page & ink] = color
    return out, "dialogue fade, hidden colour bars, arrows and folded pages"


def mapbar(i, a):
    out = canvas(a)
    x = grid(333)[None, :] + 0.5
    y = grid(34)[:, None] + 0.5
    # Trace the outer curved border from its coverage per scanline.
    left = []
    for row in a[11:]:
        j = np.flatnonzero(row[:, 3] > 25)[0]
        left.append(j + 1 - row[j, 3] / 255)
    edge = PchipInterpolator(np.arange(11, 34) + 0.5, left)(y.clip(11.5, 33.5))
    for t, b in [(11, 12), (12, 13), (13, 28), (28, 29), (29, 31), (31, 33), (33, 34)]:
        out[t * S : b * S] = byte(curve(a[t:b, 40:].mean(0), grid(333) - 40))
    area = (y >= 11) & (x >= edge)
    out[~area] = 0
    out[(x < edge + 2 + (y - 11) * 0.055) & area & (y < 33)] = 255
    inner = 33.5 - 0.05 * (y - 12) - 0.028 * (y - 12) ** 2
    out[area & (y >= 12) & (y < 29) & (abs(x - inner) < 1)] = [99, 101, 99, 255]
    out[(x < inner) & area & (((y >= 12) & (y < 13)) | ((y >= 28) & (y < 29)))] = [0, 0, 0, 255]
    out[(x < edge + 2 + (y - 11) * 0.055) & area & (y < 33)] = 255
    out[:S, 42 * S : 44 * S] = [0, 0, 0, 3]
    return out, "curved double rim and seven horizontally faded bands"


def scanline(i, a):
    # Preserve scanline brightness and original discrete noise distribution.
    # Draw new fine grain in each stripe from its own empirical distribution.
    out = canvas(a)
    out[:, :, 3] = 255
    rng = np.random.default_rng(3201)
    for y, line in enumerate(a):
        vals = np.sort(line[:, 0])
        # Keep the original low-frequency phase; add subpixel detail only.
        spectrum = np.fft.rfft(line[:, 0].astype(float))
        spectrum[-1] *= 0.5
        density = np.roll(np.fft.irfft(spectrum, n=out.shape[1]) * S, 2)
        detail = rng.normal(size=out.shape[1])
        density += 0.12 * line[:, 0].std() * (detail - ndi.gaussian_filter1d(detail, 1.25, mode="wrap"))
        rank = density.argsort().argsort() // S
        out[y * S : (y + 1) * S, :, :3] = vals[rank, None]
    return out, "procedural scanline grain with per-row source histogram"


def isolate(v, levels, sigma=0.55):
    # Convert density bands into nested vector outlines. Marching squares
    # gives subpixel crossings. Anti-Grain fills the contours with holes.
    import aggdraw
    from contourpy import contour_generator

    height, width = v.shape
    base = np.full((height * S, width * S), float(v.min()), np.float32)
    if v.max() == v.min():
        return base
    delta = (float(v.max()) - float(v.min())) / levels
    tracer = contour_generator(z=np.pad(np.pad(v.astype(float), 1, "edge"), 1))
    brush = aggdraw.Brush("white")
    for j in range(levels):
        layer = Image.new("L", (width * S, height * S))
        pen = aggdraw.Draw(layer)
        shape = aggdraw.Path()
        for pts in tracer.lines(v.min() + (j + 0.5) * delta):
            if len(pts) < 4:
                continue
            p = pts[:-1]
            if sigma and len(p) > 6:
                p = ndi.gaussian_filter1d(p, sigma, axis=0, mode="wrap")
            p = (p - 1.5) * S
            shape.moveto(*p[0])
            for item in p[1:]:
                shape.lineto(*item)
            shape.close()
        pen.path(shape, None, brush)
        pen.flush()
        base += np.asarray(layer) * (delta / 255)
    return base


def metal(i, a):
    out = canvas(a)
    out[:, :, 3] = byte(isolate(a[:, :, 3], 24, 0.65))
    # Chain is shaded in a single violet ramp. Trace the relief separately.
    ramp = a[:, :, 2]
    blue = isolate(ramp, 24, 0.6)
    for c in range(3):
        lut = np.bincount(ramp.ravel(), a[:, :, c].ravel()) / np.maximum(np.bincount(ramp.ravel()), 1)
        out[:, :, c] = byte(np.interp(blue, np.arange(len(lut)), lut))
    return out, "outlined chain links and individually traced violet relief"


def phases(i, a):
    out = canvas(a)
    for j in range(4):
        b = a[:, j * 48 : j * 48 + 48]
        dest = out[:, j * 48 * S : (j + 1) * 48 * S]
        if j in (1, 3):
            dest[:] = polar(b, 23.5, 23.5, 0.22)
        else:
            dest[:, :, 3] = byte(isolate(b[:, :, 3], 32, 0.6))
            fill = isolate(np.where(b[:, :, 3] > 0, b[:, :, 0], 0), 24, 0.6)
            dest[:, :, 0] = byte(fill)
            dest[:, :, 1] = byte(102 + fill * 0.6)
            dest[:, :, 2] = 255
    return out, "two radial disks, crescent and gibbous phase with blue penumbra"


def rosettes(i, a):
    out = canvas(a)
    # Isolate the white filigree from the blue-green halation.
    out[:, :, 3] = byte(isolate(a[:, :, 3], 32, 0.39))
    v = visible(a)
    for c in range(3):
        level = isolate(v[:, :, c], 24, 0.39)
        out[:, :, c] = byte(level * 255 / np.maximum(1, out[:, :, 3]))
    return out, "engraved cyan roundels traced as nested density contours"


def fireworks(i, a):
    out = canvas(a)
    if i == 33:
        out[:, :, 3] = 255
        out[:, 224 * S :] = 255
        for t in range(0, 128, 32):
            for lo_value in range(0, 224, 32):
                src = a[t : t + 32, lo_value : lo_value + 32]
                dest = out[t * S : (t + 32) * S, lo_value * S : (lo_value + 32) * S]
                for c in range(3):
                    dest[:, :, c] = byte(isolate(src[:, :, c], 32, 0.34 if t >= 64 else 0.44))
        return out, "14 flame silhouettes and 14 successive swirl and ring frames"
    for x in range(0, 256, 64):
        src = a[64:128, x : x + 64]
        out[64 * S : 128 * S, x * S : (x + 64) * S] = polar(src, 31.5, 31.5, 0.4)
    for x in (0, 64):
        plane = a[:64, x : x + 64, 3]
        dst = out[: 64 * S, x * S : (x + 64) * S]
        dst[:, :, :3] = 255
        dst[:, :, 3] = byte(isolate(plane, 36, 0.47))
    dst = out[: 64 * S, 128 * S : 192 * S]
    x = abs(grid(64)[None, :] - 31.5)
    y = grid(64)[:, None] + 0.5
    dst[:, :, :3] = byte(curve(a[:64, 160, :3], grid(64)))[:, None]
    d = np.minimum(y - 4, (29.4 - x - y * 0.5) / np.hypot(1, 0.5))
    dst[:, :, 3] = byte(np.interp(d, [-2.5, -1.5, -0.5, 0.5, 1.5, 2.5], [0, 18, 81, 175, 237, 255]))
    return out, "traced smoke, starburst, spectral triangle and four light spots"


def flare(i, a):
    out = canvas(a)
    out[:, :, 3] = 255
    if i == 32:
        # Fit a central colour halo and trace the superimposed rays.
        base = polar(a, 127.8, 127.8, 0.5)
        for c in range(3):
            smooth = ndi.gaussian_filter(a[:, :, c].astype(float), 0.61)
            out[:, :, c] = byte(0.16 * base[:, :, c] + 0.84 * isolate(smooth, 112, 0.42))
        return out, "pink radial halo and outlined diffraction rays"
    for x, y, r in [(384, 96, 88), (496, 16, 16), (216, 280, 68), (328, 232, 35)]:
        src = a[y - r : y + r, x - r : x + r]
        out[(y - r) * S : (y + r) * S, (x - r) * S : (x + r) * S] = polar(src, r - 0.5, r - 0.5, 0.5)
    for x, y, w, h in [(0, 0, 288, 208), (0, 208, 144, 144), (0, 352, 160, 160), (480, 32, 32, 320)]:
        src = a[y : y + h, x : x + w]
        for c in range(3):
            v = ndi.gaussian_filter(src[:, :, c].astype(float), 0.42)
            out[y * S : (y + h) * S, x * S : (x + w) * S, c] = byte(isolate(v, 60, 0.48))
    return out, "four circular ghosts, two flare cores, streaks and asymmetric ring"


third = {
    0: metal,
    1: metal,
    5: mapbar,
    11: pink,
    19: phases,
    29: rosettes,
    32: flare,
    33: fireworks,
    35: fireworks,
    36: flare,
    37: scanline,
    48: beveled,
    50: speech,
    51: story,
}
