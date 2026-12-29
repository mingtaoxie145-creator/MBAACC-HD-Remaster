import numpy as np
from PIL import Image, ImageDraw

from .paths import RAW

S = 4
C = RAW / "grp/c_sel_AA"
V = RAW / "grp/vsdemo_AA"


def axis(n):
    # Optical centre convention shared with nearest point lookup at floor((i+.5)*4).
    return (np.arange(n * S) - S // 2) / S


def ramp(values):
    """Evaluate a piecewise linear opacity curve with the original quantized stops."""
    return np.interp(axis(len(values)), np.arange(len(values)), values)


def palette(a):
    h, w, _ = a.shape
    rgb = a[:, :, :3]
    # The union of channel discontinuities detects dividers even if a black
    # swatch is indistinguishable from the separator in a particular row.
    xs = np.flatnonzero((rgb[:, 1:] != rgb[:, :-1]).any(axis=(0, 2))) + 1
    ys = np.flatnonzero((rgb[1:] != rgb[:-1]).any(axis=(1, 2))) + 1
    assert (len(xs), len(ys)) in [(16, 16), (4, 64)]
    cols = xs.reshape(-1, 2)
    rows = ys.reshape(-1, 2)
    result = Image.new("RGBA", (w * S, h * S), tuple(a[0, 0].tolist()))
    pen = ImageDraw.Draw(result)

    def rect(lo_value, t, r, b):
        color = tuple(a[(t + b) // 2, (lo_value + r) // 2].tolist())
        pen.rectangle((int(lo_value * S), int(t * S), int(r * S - 1), int(b * S - 1)), fill=color)

    # One VS texture has a transparent black backing with an outer
    # transparent white border. Retain the hidden RGB on all separators.
    if not np.array_equal(a[0, 0], a[ys[1], xs[1]]):
        rect(xs[0], ys[0], xs[-1], ys[-1])
    for top, bottom in rows:
        for left, right in cols:
            rect(left, top, right, bottom)

    if h == 256:
        # Swatches have two separate horizontal fades; the authoring tool
        # dithered each row differently. Reconstruct the gradient stops per
        # scanline and blend between them inside a band, never across dividers.
        alpha = np.zeros((h * S, w * S), np.uint8)
        for top, bottom in rows:
            stops = np.stack([ramp(line) for line in a[top:bottom, :, 3]])
            y = axis(bottom - top).clip(0, bottom - top - 1)
            lo = y.astype(int)
            hi = np.minimum(lo + 1, bottom - top - 1)
            alpha[top * S : bottom * S] = np.rint(
                stops[lo] + (y - lo)[:, None] * (stops[hi] - stops[lo])
            )
        result.putalpha(Image.fromarray(alpha))
    return result, f"{len(cols)}x{len(rows)} swatches, RGB edges {xs.tolist()}, " + (
        "row-specific opacity gradients" if h == 256 else "solid dividers"
    )


def fade(a):
    h, w, _ = a.shape
    horizontal = np.all(a == a[0])
    assert not a[:, :, :3].any() and (horizontal or np.all(a == a[:, 0:1]))
    out = np.zeros((h * S, w * S, 4), np.uint8)
    out[:, :, 3] = np.rint(ramp(a[0, :, 3]) if horizontal else ramp(a[:, 0, 3])[:, None])
    return Image.fromarray(out), "horizontal alpha ramp" if horizontal else "vertical alpha ramp"


def diagonal(a):
    # Both masks use x + (7/30)y = intercept, with a 32-row white footer.
    # Each 30-row period yields 34 distinct signed-distance samples. Derive
    # its transfer curve separately to preserve small differences in rounding.
    h, w, _ = a.shape
    assert (h, w) == (512, 256)
    gray = a[:, :, 0]
    assert np.all(gray[480:] == 255)
    start = np.argmax(gray[0] != gray[0, 0]) + 1
    assert start in (232, 136)
    out = np.full((h * S, w * S), 255, np.uint8)
    for t in range(0, 480, 30):
        block = gray[t : t + 30]
        y, x = np.nonzero((block > 0) & (block < 255))
        d = 30 * (x - start) + 7 * (y + t) + 18.5
        order = np.argsort(d)
        assert np.array_equal(d[order], np.arange(-16.5, 17))
        stops = np.r_[block[0, 0], block[y[order], x[order]], block[0, -1]]
        distances = 30 * (axis(w)[None, :] - start) + 7 * axis(h)[t * S : (t + 30) * S, None] + 18.5
        out[t * S : (t + 30) * S] = np.rint(np.interp(distances, np.arange(-17.5, 18), stops))
    return Image.fromarray(out).convert(
        "RGBA"
    ), f"diagonal x+7y/30={start}, calibrated edge and white footer"
