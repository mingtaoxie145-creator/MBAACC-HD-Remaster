import aggdraw
import contourpy
import cv2
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from .paths import RAW

groups = {
    "Combo": "sys_combo00 sys_combo01",
    "Command": "sys_com00 sys_com02 sys_com00_eng sys_com02_eng",
    "c_sel_AA": "csel_Part00 csel_Cursor00 csel_Disk00",
    "gauge_AA": "gauge00 gauge02 gauge03 gauge04 gauge05 gauge07 gauge08",
    "replay": "rep_icon00",
    "system": "monitor win_mark00 test loading_02",
    "vsdemo_AA": "vs_style00",
    "nextstage_AA": "map_m01",
    "net_vs_select": "net_vs_UI net_ranking01 net_ranking02",
    "ranking_AA": "rank_font00",
}
paths = [RAW / "grp" / g / (p + ".png") for g, s in groups.items() for p in s.split()]


def read(i):
    return np.asarray(Image.open(paths[i]).convert("RGBA"))


S = 4


def quantize(z):
    return np.rint(z.clip(0, 255)).astype(np.uint8)


def field(src):
    image = src.astype(np.float32)
    image[:, :, :3] *= image[:, :, 3:] / 255
    return image


def geometry(src):
    h, w = src.shape[:2]
    out = np.zeros((h * S, w * S, 4), np.uint8)
    out[:, :, 3] = 255
    if w == 256:
        # Recover the repeat pitch and alternating ink from the top stroke.
        edges = np.flatnonzero(np.any(src[0, 1:] != src[0, :-1], axis=1)) + 1
        pitch = int(edges[0])
        assert np.all(np.diff(edges) == pitch) and pitch == 16
        for t in range(0, h, pitch):
            for left in range(0, w, pitch):
                color = src[t, left]
                out[t * S : (t + 1) * S, left * S : (left + pitch) * S] = color
                out[t * S : (t + pitch) * S, left * S : (left + 1) * S] = color
                out[(t + pitch - 1) * S : (t + pitch) * S, left * S : (left + pitch) * S] = color
                out[t * S : (t + pitch) * S, (left + pitch - 1) * S : (left + pitch) * S] = color
        assert np.array_equal(src, out[2::4, 2::4])
        return out, "alternating red/cyan calibration grid"
    assert np.all(src == src[0])
    for c in range(3):
        out[:, :, c] = quantize(np.interp((np.arange(w * S) - 2) / S, np.arange(w), src[0, :, c]))
    assert np.array_equal(src, out[2::4, 2::4])
    return out, "horizontal loading light stops"


def rasterize(points, sz, softness):
    layer = Image.new("L", sz)
    pen = aggdraw.Draw(layer)
    shape = aggdraw.Path()
    count = 0
    accepted = []
    for path in points:
        if len(path) < 4:
            continue
        p = cv2.approxPolyDP(path.astype(np.float32), 0.115, True).reshape(-1, 2)
        if len(p) < 3:
            continue
        p = ((p + 0.5) / 2 - 2) * S
        accepted.append(p)
    count = len(accepted)
    if count:
        p = np.concatenate(accepted)
        starts = np.cumsum([0] + [len(q) for q in accepted[:-1]])
        stops = np.r_[starts[1:], len(p)]
        nxt = np.arange(1, len(p) + 1)
        nxt[stops - 1] = starts
        prev = np.arange(-1, len(p) - 1)
        prev[starts] = stops - 1
        # Use chord-length-limited cubic tangents on curves. Corners and
        # straight runs are kept intact at source-space discontinuities.
        delta = p[nxt] - p
        lengths = np.hypot(delta[:, 0], delta[:, 1])
        tangents = delta / np.maximum(0.0001, lengths[:, None])
        incoming = tangents[prev]
        amount = np.clip(np.sum(tangents * incoming, axis=1), 0, 1)
        amount *= np.minimum(lengths, lengths[prev]) * softness
        handle = (incoming + tangents) * amount[:, None]
        segments = np.column_stack((p + handle, (p - handle)[nxt], p[nxt])).tolist()
        for start, stop in zip(starts, stops):
            shape.moveto(*p[start])
            for segment in segments[start:stop]:
                shape.curveto(*segment)
            shape.close()
    if count:
        pen.path(shape, None, aggdraw.Brush("white"))
    pen.flush()
    return np.asarray(layer), count


def vector(z, n, softness):
    h, w = z.shape
    low, high = float(z.min()), float(z.max())
    out = np.full((h * S, w * S), low, np.float32)
    count = 0
    if low == high:
        return out, 0
    # Estimate where hard and antialiased colour transitions cross each
    # opacity band. Do not smooth over rectangular sprite sheet boundaries.
    source = np.pad(z, 1, "edge")
    highres = cv2.resize(source, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    # Estimate the pair of adjacent inks around a transition, then steepen
    # coverage only across strong edges. This preserves broad glow gradients.
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    mn = cv2.erode(highres, k).clip(low, high)
    mx = cv2.dilate(highres, k).clip(low, high)
    mid = (mn + mx) * 0.5
    strong = np.clip((mx - mn - 35) / 150, 0, 1)
    plane = np.clip(highres + (highres - mid) * strong * (0.75 if n >= 18 else 1.8), mn, mx)
    plane = np.pad(plane, 2, constant_values=-1)
    lines = contourpy.contour_generator(z=plane, line_type="Separate")
    for k in range(n):
        level = low + (high - low) * (k + 0.5) / n
        layer, number = rasterize(lines.lines(level), (w * S, h * S), softness)
        count += number
        out += layer * ((high - low) / (n * 255))
    # Calibrate continuous colours against the original area integrals.
    # Adjust only the low-frequency residual. Edges remain path-rendered.
    for _ in range(1):
        err = z - cv2.resize(out, (w, h), interpolation=cv2.INTER_AREA)
        residual = ndi.gaussian_filter(err, 0.38)
        out += 0.48 * cv2.resize(residual, (w * S, h * S), interpolation=cv2.INTER_LINEAR)
        np.clip(out, low, high, out=out)
    return out, count


def trace(i, src):
    if i in [19, 20]:
        return geometry(src)
    h, w = src.shape[:2]
    visible = field(src)
    count = 0
    # Trace a distinct premultiplied layer for each independent ink and
    # the opacity channel. Reuse identical fields to avoid chromatic seams.
    n = 18 if i in [0, 1, 18] else 12 if i in [7, 8, 9, 10, 14, 15, 16, 23, 24, 25] else 9
    softness = 0.11 if i in [2, 3, 4, 5, 6, 9, 16, 17, 23, 24, 25] else 0.17
    out = np.empty((h * S, w * S, 4), np.uint8)
    seen = {}
    for c in [3, 0, 1, 2]:
        channel = visible[:, :, c]
        key = channel.tobytes()
        if key in seen:
            out[:, :, c] = out[:, :, seen[key]]
            continue
        ink, num = vector(channel, n, softness)
        out[:, :, c] = quantize(ink)
        count += num
        seen[key] = c
    # Keep nominal straight edges and repeated background swatches exact.
    # Group each constant-colour interior into strips, avoiding single
    # pixel resampling at the glyph contours.
    ground = np.ones((h, w), bool)
    for c in range(4):
        z = src[:, :, c]
        ground &= cv2.dilate(z, None) == cv2.erode(z, None)
    for y, row in enumerate(ground):
        starts = np.flatnonzero(row & ~np.r_[False, row[:-1]])
        stops = np.flatnonzero(row & ~np.r_[row[1:], False]) + 1
        for left, r in zip(starts, stops):
            out[y * S : (y + 1) * S, left * S : r * S] = visible[y, left].round().astype(np.uint8)
    # Restore straight RGB after premultiplied anti-aliasing. Keep original
    # hidden RGB in transparent padding; some UIs use this for tinting.
    den = np.maximum(out[:, :, 3], 1).astype(np.float32)
    for c in range(3):
        out[:, :, c] = quantize(out[:, :, c] * 255.0 / den)
    for y in range(h):
        row = out[y * S : (y + 1) * S]
        invisible = row[:, :, 3] == 0
        if invisible.any():
            yy, xx = np.where(invisible)
            row[yy, xx, :3] = src[y, xx // S, :3]
    # Solid chroma-key gutters in command textures have exact sample values.
    if i in (2, 3, 4, 5):
        key = np.all(src == [0, 255, 0, 255], axis=2)
        for y, mask in enumerate(key):
            for left, r in zip(
                np.flatnonzero(mask & ~np.r_[False, mask[:-1]]),
                np.flatnonzero(mask & ~np.r_[mask[1:], False]) + 1,
            ):
                out[y * S : (y + 1) * S, left * S : r * S] = [0, 255, 0, 255]
        assert np.array_equal(out[2::4, 2::4][key], src[key])
    return out, f"{count} closed paths, {n} contour levels per independent ink"


def validate(a, b):
    h, w = a.shape[:2]
    assert b.shape == (h * S, w * S, 4)
    ref = field(a)
    integrated = cv2.resize(field(b), (w, h), interpolation=cv2.INTER_AREA)
    d = np.abs(ref - integrated)
    mask = (ref[:, :, 3] > 0) | (integrated[:, :, 3] > 0)
    error = np.max(d[mask], axis=1)
    weight = a[:, :, 3].sum()
    delta = integrated[:, :, 3].sum() / float(weight) - 1
    assert np.max(b[:, :, 3]) > 0
    if a[:, :, 3].min() == 0:
        assert not b[:, :, 3].min()
    if a[:, :, 3].min() == 255:
        assert b[:, :, 3].min() == 255
    return [
        round(float(t), 3) for t in [error.mean(), np.percentile(error, 99), error.max(), delta * 100]
    ]
