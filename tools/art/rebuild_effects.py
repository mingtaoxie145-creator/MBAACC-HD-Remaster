import contourpy
import cv2
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from scipy.interpolate import CubicSpline, PchipInterpolator

from .paths import RAW

S = 4


def files():
    for glob in (
        "_NewFx/*",
        "EXFADE",
        "challenger_AA/Emblem/*",
        "challenger_AA/cha_Flare00",
        "challenger_AA/cha_line0[01]",
        "challenger_AA/cha_noise00",
        "challenger_AA/cha_riple00",
        "continue_AA/continue_line00",
        "continue_AA/continue_noise00",
        "continue_AA/continue_crack*",
        "continue_AA/break/*",
        "gameover_AA/gameover_blood00",
        "gameover_AA/gameover_line00",
        "RoundCall_AA/Ko/ko_ef/*",
        "ranking_AA/cha_noise00",
        "ranking_AA/rank_noise0[0-5]",
        "RoundCall_AA/round/rd_noise00",
    ):
        yield from sorted((RAW / "grp").glob(glob + ".png"))


def u8(x):
    return np.clip(np.rint(x), 0, 255).astype("uint8")


def coords(n):
    return (np.arange(n * S, dtype="float32") + 0.5) / S - 0.5


def solid(gray, alpha):
    a = u8(alpha)
    out = np.zeros((*a.shape, 4), "uint8")
    out[:, :, :3] = np.broadcast_to(u8(gray), a.shape)[:, :, None]
    out[:, :, 3] = a
    return out


def layer(field, kind):
    """Contour integral. Trace equal-light curves, then scan convert with parity at
    each threshold. Integrate exact horizontal coverage and 2 vertical samples."""
    h, w = field.shape
    k = 2
    buf = np.zeros((h * S * k, w * S + 1), "float32")
    zz = np.pad(field.astype(float), 1, mode="constant")
    cg = contourpy.contour_generator(z=zz, line_type="Separate")
    peak = float(field.max())
    count = max(1, int(np.ceil(peak / (5 if kind == "facet" else 3))))
    for z in (np.arange(count) + 0.5) * peak / count:
        paths = []
        for c in cg.lines(z):
            # Close boundary-crossing contours by using explicit zero padding.
            if len(c) < 3:
                continue
            if kind == "facet":
                p = cv2.approxPolyDP(c.astype("float32"), 0.155, True).reshape(-1, 2)
                if len(p) >= 3:
                    c = np.vstack([p, p[:1]])
            else:
                v = c[:-1]
                if len(v) > 6:
                    sigma = 0.84 if kind == "emblem" else 0.55
                    v = ndi.gaussian_filter1d(v, sigma, axis=0, mode="wrap")
                c = np.vstack([v, v[:1]])
            paths.append(c)
        if not paths:
            continue
        p = (np.concatenate([c[:-1] for c in paths]) - 0.5) * [S, S * k]
        q = (np.concatenate([c[1:] for c in paths]) - 0.5) * [S, S * k]
        starts = np.clip(np.ceil(np.minimum(p[:, 1], q[:, 1]) - 0.5).astype(int), 0, buf.shape[0])
        stops = np.clip(np.ceil(np.maximum(p[:, 1], q[:, 1]) - 0.5).astype(int), 0, buf.shape[0])
        lens = stops - starts
        idx = np.repeat(np.arange(len(lens)), lens)
        y = np.arange(len(idx)) + (starts + lens - np.cumsum(lens))[idx]
        x = p[idx, 0] + (y + 0.5 - p[idx, 1]) * (q[idx, 0] - p[idx, 0]) / (q[idx, 1] - p[idx, 1])
        order = np.lexsort((x, y))
        x = np.clip(x[order], 0, w * S - 0.00001)
        y = y[order]
        assert not np.any(np.bincount(y) % 2)
        sign = np.where(np.arange(len(x)) % 2, -peak / count, peak / count)
        a = x.astype(int)
        np.add.at(buf, (y, a), sign * (1 - (x - a)))
        np.add.at(buf, (y, a + 1), sign * (x - a))
    out = np.cumsum(buf[:, :-1].reshape(h * S, k, w * S).mean(axis=1), axis=1)
    return np.clip(out, 0, peak)


def cover(a, kind):
    if kind == "shard":
        # Keep sharp apexes and extend the facets beyond the screen clip.
        v = layer(np.pad(a, 2, mode="edge"), "facet")[2 * S : -2 * S, 2 * S : -2 * S]
    else:
        v = layer(a, kind)
    return np.clip(v * (a.sum() * S * S / max(v.sum(), 0.001)), 0, float(a.max()))


def streak(a, name):
    h, w = a.shape[:2]
    y, x = coords(h)[:, None], coords(w)[None, :]
    alpha = a[:, :, 3]
    left, t, r, b = Image.fromarray(alpha).getbbox()
    if name == "cha_line00":
        out = np.zeros((h * S, w * S, 4), "uint8")
        for c in range(3):
            fit = np.polynomial.Polynomial.fit(np.arange(left, r), a[t:b, left:r, c].mean(0), 2)
            out[t * S : b * S, left * S : r * S, c] = u8(fit(x[:, left * S : r * S]))
        out[t * S : b * S, left * S : r * S, 3] = 255
        return out, "rectangular stroke, quadratic RGB stops"
    if name == "cha_line01":
        start, end = np.flatnonzero(alpha[h // 2] == 255)[[0, -1]]
        height = (alpha.max(1) == 255).sum()
        dy = np.maximum(abs(y + 0.5 - h / 2) - height / 2, 0)
        dx = np.maximum(np.maximum(start - x - 0.5, x + 0.5 - end - 1), 0) * 1.19
        d = np.hypot(dx, dy)
        halo = PchipInterpolator(
            [0, 0.5, 1.5, 2.5, 3.5, 4.5, 5.5], [130, *alpha[t : t + 5, w // 2][::-1], 0]
        )
        result = np.where(d == 0, 255, halo(np.minimum(d, 5.5)))
        return solid(255 - (255 - result) * 0.032, result), "box SDF, optical falloff at rounded ends"
    if name == "continue_line00":
        axis = np.arange(w)
        stops = np.unique(np.r_[0, 1, axis[4::4], w - 1])
        curve = PchipInterpolator(stops, alpha[t:b].mean(0)[stops])
        return solid(
            255, curve(x.clip(0, w - 1)) * ((y + 0.5 >= t) & (y + 0.5 < b))
        ), "flat beam, shape-preserving longitudinal fade"
    # Soft glow. Fit lateral stops and transverse brightness separately.
    stops = np.unique(np.r_[np.arange(w)[::8], w - 1])
    lateral = PchipInterpolator(
        stops, ndi.gaussian_filter1d(alpha.astype(float), 3, axis=1)[:, stops], axis=1
    )
    grid = PchipInterpolator(np.arange(h), lateral(x[0].clip(0, w - 1)), axis=0)(y[:, 0].clip(0, h - 1))
    colors = np.array(
        [np.average(row[:, :3], axis=0, weights=row[:, 3].astype(float) + 0.01) for row in a]
    )
    color = PchipInterpolator(np.arange(h), colors, axis=0)(y[:, 0].clip(0, h - 1))
    grid *= alpha.sum() * S * S / grid.sum()
    out = solid(255, grid)
    out[:, :, :3] = u8(color[:, None, :])
    out[out[:, :, 3] == 0] = 0
    return out, "orthogonal glow envelopes and weighted color stops"


def fine(a, name):
    h, w = a.shape[:2]
    y, x = coords(h)[:, None], coords(w)[None, :]
    if "line" in name:
        return streak(a, name)
    alpha = a[:, :, 3]
    if name == "cha_Flare00":
        rad = np.hypot(np.arange(h)[:, None] - (h - 1) / 2, np.arange(w)[None, :] - (w - 1) / 2)
        dist = np.hypot(y - (h - 1) / 2, x - (w - 1) / 2)
        bins = np.rint(rad).astype(int).ravel()
        profile = np.bincount(bins, weights=alpha.ravel()) / np.maximum(1, np.bincount(bins))
        profile[0] = profile[1]
        curve = PchipInterpolator(np.arange(len(profile)), ndi.gaussian_filter1d(profile, 1.45))
        glow = curve(dist.clip(0, len(profile) - 1))
        glow = np.where(dist < 56.25, glow, 0)
        brightness = np.average(a[:, :, :3].mean(axis=2), weights=alpha)
        return solid(
            255 - (255 - brightness) * (255 - glow) / np.average(255 - glow, weights=glow), glow
        ), "radial photometry, monotone cubic luminance"
    if "blood" in name:
        mask = cover(alpha, "blood")
        rows = np.flatnonzero(alpha.max(axis=1) > 32)
        out = solid(0, mask)
        for c in (0, 2):
            chroma = [np.average(a[j, :, c], weights=alpha[j].astype(float) ** 2) for j in rows]
            out[:, :, c] = u8(
                PchipInterpolator(rows, ndi.gaussian_filter1d(chroma, 1.25))(y.clip(rows[0], rows[-1]))
            )
        out[out[:, :, 3] == 0] = 0
        return out, "closed droplet contours and measured vertical red/blue ramps"
    mask = cover(alpha, "emblem")
    stops = np.unique(alpha[alpha > 0])
    # Measure the glow attenuation of each animation frame, including its dim tail.
    shades = np.array([a[alpha == v, :3].mean(0) for v in stops])
    out = solid(0, mask)
    for c in range(3):
        out[:, :, c] = u8(np.interp(mask, stops, shades[:, c]))
    out[out[:, :, 3] == 0] = 0
    return out, "smoothed closed isophotes, per-frame optical energy and chroma"


def grain(a, name, key):
    if "noise" not in name:
        # Equal-energy facets in bright-on-black additive maps. Eliminate the
        # RGB565 quantisation tint using their achromatic intensity.
        z = a[:, :, :3].mean(axis=2)
        v = polish_facets(cover(z, "shard"), "crack" in name)
        return (
            solid(v, np.full(v.shape, 255, "uint8")),
            "nested glass facets, polygon simplification, coverage integration and tangent regularization",
        )
    # Fit scanline energy and orientation. Keep phases of the measured low
    # frequencies, extend the spectrum with seeded anisotropic grain. The same
    # source gets the exact same realisation in all three presentation modes.
    from scipy.fft import dctn, idctn

    src = a[:, :, :3].mean(axis=2, dtype="float32")
    h, w = src.shape
    mu = src.mean(axis=1, keepdims=True)
    residual = src - mu
    spread = residual.std(axis=1, keepdims=True)
    ac = np.sum(residual[:, 1:] * residual[:, :-1]) / np.sum(residual**2)
    weights = dctn(residual, norm="ortho")
    freq = np.sinc(np.arange(w) / (2 * w))
    rolloff = np.minimum(1.55, 1 / np.outer(freq, freq))
    spectrum = np.zeros((h * S, w * S), "float32")
    spectrum[:h, :w] = S * weights * rolloff
    low = idctn(spectrum, norm="ortho")
    rng = np.random.default_rng(int(key[:16], 16))
    fine = rng.standard_normal(low.shape, dtype="float32")
    fine = ndi.gaussian_filter(fine, (0.42, 0.62 + ac))
    fine -= ndi.gaussian_filter(fine, 1.55)
    fine /= fine.std()
    yy = coords(h).clip(0, h - 1)
    rowmean = PchipInterpolator(np.arange(h), mu)(yy).astype("float32")
    rowstd = PchipInterpolator(np.arange(h), spread)(yy).astype("float32")
    # Derive a small extra octave without changing the frame's black matte.
    detail = low + fine * (0.30 * rowstd)
    detail -= detail.mean(axis=1, keepdims=True)
    detail *= rowstd / np.maximum(0.001, detail.std(axis=1, keepdims=True))
    value = np.clip(rowmean + detail, 0, float(src.max()))
    value[np.repeat(src.max(axis=1) == 0, S)] = 0
    return (
        solid(value, np.full(value.shape, 255, "uint8")),
        f"row-conditioned cosine synthesis, seeded anisotropic grain, horizontal residual correlation {ac:.4f}",
    )


def polish_facets(field, crack):
    # Integrate along each facet's measured tangent. Stop at corners where
    # the structure tensor has two significant eigenvalues.
    v = field.astype("float32")
    g = 4 if crack else 3

    def blur(t, d):
        return cv2.GaussianBlur(t, (0, 0), d)

    small = blur(v, g)
    gy, gx = np.gradient(small)
    D = blur(gx**2 - gy**2, 9)
    X = blur(2 * gx * gy, 9)
    T = blur(gx**2 + gy**2, 9)
    y, x = np.nonzero(blur(v, 2) > 0.3)
    angle = 0.5 * np.arctan2(X[y, x], D[y, x])
    scale = np.clip(np.hypot(X[y, x], D[y, x]) / (T[y, x] + 0.001) * 1.35 - 0.35, 0, 1)
    dx = -np.sin(angle) * scale
    dy = np.cos(angle) * scale
    polished = blur(v, 0.65)
    val = np.zeros_like(dx)
    count = 0
    for i in range(-20, 21, 2):
        weight = np.exp(-0.5 * (i / 8) ** 2)
        val += weight * ndi.map_coordinates(polished, [y + i * dy, x + i * dx], order=1, mode="nearest")
        count += weight
    polished[y, x] = val / count
    # Recover the line core from the measured light budget.
    if crack:
        polished += 0.48 * (polished - blur(polished, 2.1))
    polished = np.clip(polished, 0, 255)
    for _ in range(3):
        polished = np.minimum(255, polished * (v.sum() / polished.sum()))
    return polished


def radial_fit(radius, field, step=0.5, blur=0.85, weights=None):
    bins = np.rint(radius / step).astype(int).ravel()
    wt = None if weights is None else weights.astype(float).ravel()
    den = np.bincount(bins, weights=wt)
    num = np.bincount(bins, weights=field.ravel() if wt is None else field.ravel() * wt)
    values = np.interp(np.arange(len(den)), np.flatnonzero(den > 0), num[den > 0] / den[den > 0])
    smooth = ndi.gaussian_filter1d(values, blur)
    return PchipInterpolator(np.arange(len(smooth)) * step, smooth)


def water(a, name):
    h, w = a.shape[:2]
    cx, cy = {
        "WaterDrop00": (129.5, 129.5),
        "WaterDrop01": (127.5, 127.5),
        "cha_riple00": (128.0, 128.0),
    }[name]
    xx = np.arange(w)[None, :] - cx
    yy = np.arange(h)[:, None] - cy
    r = np.hypot(xx, yy)
    x = coords(w)[None, :] - cx
    y = coords(h)[:, None] - cy
    rr = np.hypot(x, y)
    if name == "WaterDrop01":
        # This map encodes an outward normal with inverted green.
        delta = ((a[:, :, 0] - 127.5) * xx - (a[:, :, 1] - 127.5) * yy) / r
        strength = radial_fit(r, delta, 0.25, 1.35, weights=a[:, :, 3].astype(float) ** 2)
        alpha = radial_fit(r, a[:, :, 3], 0.25, 0.65)
        d = strength(rr)
        z = radial_fit(r, a[:, :, 2], 0.25, 1.3, weights=a[:, :, 3].astype(float) ** 2)
        out = np.empty((h * S, w * S, 4), "uint8")
        out[:] = [128, 127, 255, 0]
        out[:, :, 3] = u8(alpha(rr))
        m = out[:, :, 3] > 0
        out[:, :, 0][m] = u8(127.5 + d * x / rr)[m]
        out[:, :, 1][m] = u8(127.5 - d * y / rr)[m]
        out[:, :, 2][m] = u8(z(rr))[m]
        return out, "radial normal projection, signed RG components and measured Z/coverage"
    # Build an angular Fourier basis for every half-pixel of ring radius.
    # The two water effects have different vector and scalar channel conventions.
    n = 1024
    angles = np.arange(n, dtype="float32")[:, None] * np.float32(2 * np.pi / n)
    radius = (np.arange(265, dtype="float32") * 0.5)[None, :]
    frame = a.astype("float32")
    if name == "WaterDrop00":
        frame[frame[:, :, 3] == 0] = [127, 127, 255, 0]
    else:
        frame[:, :, :3] *= frame[:, :, 3:] / 255
    polar = cv2.remap(
        frame,
        cx + radius * np.cos(angles),
        cy + radius * np.sin(angles),
        cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    coeff = np.fft.rfft(polar, axis=0)
    coeff[42:] = 0
    if name == "cha_riple00":
        coeff[17:] = 0
    fitted = np.fft.irfft(coeff, axis=0).astype("float32")
    fitted = ndi.gaussian_filter1d(fitted, 1.2, axis=1)
    q = np.mod(np.arctan2(y, x), 2 * np.pi) * (n / (2 * np.pi))
    full = cv2.remap(fitted, np.minimum(2 * rr, 264), q, cv2.INTER_CUBIC, borderMode=cv2.BORDER_WRAP)
    full[:, :, 3] = np.clip(full[:, :, 3], 0, 255)
    if name == "WaterDrop00":
        full[:, :, 2] = 255
        full[(abs(x) >= 115) | (abs(y) >= 115)] = [255, 255, 255, 0]
    else:
        full[:, :, :3] *= 255 / np.maximum(full[:, :, 3:], 1)
        full[full[:, :, 3] < 0.5] = 0
    return u8(full), "radial ring and azimuthal harmonic fit with preserved channel conventions"


def redflash(a):
    h, w = a.shape[:2]
    t, b = np.flatnonzero(a[:, :, 3].max(axis=1))[[0, -1]]
    y, x = np.mgrid[0:h, 0:w]
    weight = a[:, :, 1].astype(float)
    cx, cy = (x * weight).sum() / weight.sum(), (y * weight).sum() / weight.sum()
    rad = np.hypot(x - cx, y - cy)
    out = np.zeros((h * S, w * S, 4), "uint8")
    region = out[t * S : (b + 1) * S]
    region[:, :, 3] = 255
    yy = coords(h)[t * S : (b + 1) * S]
    xx = coords(w)
    rr = np.hypot(yy[:, None] - cy, xx[None, :] - cx)
    for c in (1, 2):
        profile = radial_fit(rad, a[:, :, c], 0.5, 1.15, weights=a[:, :, 3])
        region[:, :, c] = u8(profile(rr))
    # Separate the red streak into a sum of fitted transverse and longitudinal
    # modes. Low-rank approximation suppresses isolated RGB565 steps.
    red = a[t : b + 1, :, 0].astype("float32")
    u, s, vt = np.linalg.svd(red, full_matrices=False)
    rank = min(48, max(6, int(np.sum(s > max(65, s[0] * 0.0012)))))
    yy = yy.clip(t, b) - t
    xx = xx.clip(0, w - 1)
    vert = PchipInterpolator(np.arange(len(red)), u[:, :rank] * s[:rank], axis=0)(yy)
    horiz = CubicSpline(np.arange(w), ndi.gaussian_filter1d(vt[:rank], 0.82, axis=1), axis=1)(xx)
    region[:, :, 0] = u8(vert @ horiz)
    return out, f"radial GB photometry, {rank} separable red beam modes, exact alpha gate"


def fan(a, name):
    # Backproject the ray origin using robust normal intersections.
    h, w = a.shape[:2]
    t, b = np.flatnonzero(a[:, :, 3].max(axis=1))[[0, -1]]
    fade = name.startswith("EXFADE")
    f = a[t : b + 1, :, (0 if fade else 1)].astype("float32")
    gy, gx = np.gradient(cv2.GaussianBlur(f, (5, 5), 0.85))
    iy, ix = np.where(np.hypot(gx, gy) > 4)
    normal = np.stack([gx[iy, ix], gy[iy, ix]], axis=1).astype(float)
    rhs = normal[:, 0] * ix + normal[:, 1] * iy
    weights = np.ones(len(rhs))
    for j in range(6):
        origin = np.linalg.lstsq(normal * weights[:, None], rhs * weights, rcond=None)[0]
        error = abs(normal @ origin - rhs) / np.maximum(1, np.linalg.norm(normal, axis=1))
        weights = (1 + (error / 10) ** 2) ** (-0.5)
    cx, cy = origin
    n = 4096
    width = round(np.hypot(w, len(f))) + 8
    theta = np.arange(n, dtype="float32")[:, None] * (2 * np.pi / n)
    radius = np.arange(width, dtype="float32")[None, :]
    frame = f if fade else a[t : b + 1, :, :3].astype("float32")
    polar = cv2.remap(
        frame,
        np.float32(cx) + radius * np.cos(theta),
        np.float32(cy) + radius * np.sin(theta),
        cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    # Fit radiance along each ray. Angle is periodic. Use smaller radial
    # support for the core and the compact secondary sparks.
    angular = ndi.gaussian_filter1d(polar, 0.62, axis=0, mode="wrap")
    coarse = cv2.GaussianBlur(angular, (13, 1), 2.25 if not fade else 2.8)
    high = angular - coarse
    mix = np.clip(abs(high) / 32, 0, 0.80)
    data = coarse + high * mix
    out = np.zeros((h * S, w * S, 4), "uint8")
    dst = out[t * S : (b + 1) * S]
    dst[:, :, 3] = 255
    xx = coords(w)[None, :] - np.float32(cx)
    yy = coords(len(f))[:, None] - np.float32(cy)
    for k in range(0, len(yy), 192):
        y = yy[k : k + 192]
        r = np.hypot(xx, y)
        v = np.arctan2(y, xx) * (n / (2 * np.pi))
        vals = cv2.remap(data, r, v, cv2.INTER_CUBIC, borderMode=cv2.BORDER_WRAP)
        if fade:
            vals = np.clip(vals, 0, float(f.max()))[:, :, None]
        dst[k : k + len(y), :, :3] = u8(vals)
    return (
        out,
        f"robust ray intersection ({cx:.2f},{t + cy:.2f}), 4096 periodic polar radiance profiles",
    )


def rays(a, name):
    if name.startswith("Water") or name == "cha_riple00":
        return water(a, name)
    if name.startswith("ko_ef00"):
        return redflash(a)
    return fan(a, name)


def check(raw, out):
    assert out.shape == (raw.shape[0] * 4, raw.shape[1] * 4, 4) and out.dtype == np.uint8
    assert out[:, :, 3].max() > 0
    if raw[:, :, 3].min() == 255:
        assert out[:, :, 3].min() == 255
    if raw[:, :, 3].min() == 0:
        assert out[:, :, 3].min() == 0

    def composite(x):
        z = x.astype("float32")
        z[:, :, :3] *= z[:, :, 3:] / 255
        return z

    src = composite(raw)
    test = cv2.resize(composite(out), (raw.shape[1], raw.shape[0]), interpolation=cv2.INTER_AREA)
    err = np.abs(test - src)
    return dict(
        mae=round(float(err.mean()), 4),
        alpha_mae=round(float(err[:, :, 3].mean()), 4),
        light_ratio=round(float(test[:, :, :3].sum() / max(1, src[:, :, :3].sum())), 5),
        alpha_ratio=round(float(test[:, :, 3].sum() / max(1, src[:, :, 3].sum())), 5),
    )
