import cv2
import numpy as np
from PIL import Image

from .restore_marks import detached

RES = Image.Resampling
S = 4


W = 1254

K = W / 256


def array(path):
    return np.array(Image.open(path).convert("RGBA"))


def measured(a):
    alpha = a[:, :, 3]
    _, lab, stats, _ = cv2.connectedComponentsWithStats((alpha >= 120).astype("uint8"))
    ok = stats[:, 4] > max(np.max(stats[1:, 4]) * 0.00045, 3)
    ok[0] = False
    box = stats[ok]
    left, t = box[:, :2].min(0)
    r, d = (box[:, :2] + box[:, 2:4]).max(0)
    return np.array([left, t, r, d]) * 256.0 / len(a)


def compare(a, b):
    def mat(z):
        if z.shape[0] != 256:
            z = cv2.resize(z, (256, 256), interpolation=cv2.INTER_AREA)
        alpha = z[:, :, 3].astype("float32")
        return alpha, (z[:, :, :3].astype("float32") - 105) * alpha[:, :, None] / 255

    u, g = mat(a)
    v, h = mat(b)
    return float(np.minimum(u, v).sum() / np.maximum(u, v).sum()), float(
        (g * h).sum() / np.sqrt((g * g).sum() * (h * h).sum())
    )


def transform(z, sx, sy, dx, dy):
    w, h = round(sx * W), round(sy * W)
    if (w, h) == (W, W) and round(dx * K) == round(dy * K) == 0:
        return z.copy()
    art = Image.fromarray(z)
    if (w, h) != (W, W):
        art = art.resize((w, h), RES.LANCZOS)
    im = Image.new("RGBA", (W, W))
    im.paste(art, (round(dx * K), round(dy * K)))
    arr = np.array(im)
    arr[arr[:, :, 3] <= 3] = 0
    arr[:, :, 3][arr[:, :, 3] >= 252] = 255
    return arr


def fit(f, a, z):
    left, t, r, d = measured(a)
    p, q, x, y = measured(z)
    assert d == 256 and 250 < y <= 256, (f, d, y)
    sy = (d - t) / (y - q)
    sx = (r - left) / (x - p)
    if f == "09_00":
        sx = 0.988
    if f == "08_01":
        sx = 0.955
    sx = np.clip(sx, sy * 0.964, sy * 1.042)
    if f == "31_03":
        sx = 0.918
    if f == "09_00":
        sx = 0.988
    if f in ("08_01", "20_04", "07_01", "19_07"):
        sx = sy
    if f == "08_01":
        sx = 0.95
    # Anchor to the first sufficiently solid edge before the bottom, even on
    # earlier drawings that ended a few native pixels before the canvas edge.
    upper = round(sy * W) / K
    dy = 256 - upper * y / 256 + (0 if y == 256 else 0.4)
    m = cv2.resize(z, (256, 256), interpolation=cv2.INTER_AREA)
    trials = []
    for k in sorted(set(round(s, 5) for s in (sx, sy, (sx + sy) / 2))):
        if f in ("09_00", "31_03") and abs(k - sx) > 0.0001:
            continue
        base = (left + r - k * (p + x)) / 2
        for j in range(-7, 8):
            dx = base + j
            if k * p + dx < -0.45 or k * x + dx > 256.45:
                continue
            if f in ("09_00", "31_03") and j != 0:
                continue
            mat = np.array([[k, 0, dx + 0.5 * (k - 1)], [0, sy, dy + 0.5 * (sy - 1)]], np.float32)
            score = compare(a, cv2.warpAffine(m, mat, (256, 256)))
            trials.append(
                (score[0] * 0.55 + score[1] * 0.45 - 0.00025 * j * j - 0.10 * abs(k - sy), k, dx)
            )
    _, sx, dx = max(trials)
    z2 = transform(z, sx, sy, dx, dy)
    if np.mean(a[-1, :, 3] > 220) > 0.12 and np.mean(z2[-1, :, 3] > 220) < 0.08:
        end = np.where((z2[:, :, 3] > 220).mean(1) > 0.08)[0][-1]
        assert W - end < 12
        dy += (W - end) / K
        z2 = transform(z, sx, sy, dx, dy)
    return z2, f"canvas scale {sx:.5f}x{sy:.5f}, offset {round(dx * K)},{round(dy * K)}"


def marks(a, base):
    paint, stats = detached(a, base, 8)
    assert len(stats) > 0
    assert np.all(paint[base[:, :, 3] > 0] == 0)
    z = base.copy()
    z[paint[:, :, 3] > 0] = paint[paint[:, :, 3] > 0]
    return z, " detached marks " + str(len(stats))
