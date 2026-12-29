import aggdraw
import cv2
import numpy as np
from PIL import Image

from .rebuild_staff import paths

L = "00_04 08_01 06_04 20_05 20_06 20_07 20_00 20_01".split()


def arr(p):
    return np.array(Image.open(p).convert("RGBA"))


S = 1254 / 256


def gold():
    # Native path centrelines traced against the gold accent at (129,106)-(161,146).
    pathsxy = [
        (
            (141.8, 106.7),
            (143.5, 111.3),
            (145.1, 124.4),
            (138.9, 127.6),
            (136.0, 128.9),
            (132.5, 128.7),
            (129.4, 128.9),
        ),
        (
            (156.9, 112.3),
            (153.7, 116.4),
            (149.9, 122.9),
            (150.4, 129.0),
            (150.6, 133.3),
            (157.9, 133.1),
            (160.8, 131.4),
        ),
        (
            (132.4, 140.6),
            (133.8, 135.8),
            (139.2, 130.1),
            (143.1, 130.5),
            (148.9, 131.1),
            (150.6, 139.6),
            (152.0, 145.3),
        ),
    ]

    def layer(w):
        im = Image.new("L", (1254, 1254))
        d = aggdraw.Draw(im)

        def xy(t):
            return tuple((np.array(t) + [4.7, 3.4]) * S)

        for pts in pathsxy:
            path = aggdraw.Path()
            path.moveto(*xy(pts[0]))
            for k in (1, 4):
                path.curveto(*xy(pts[k]), *xy(pts[k + 1]), *xy(pts[k + 2]))
            d.path(path, aggdraw.Pen("white", w * S))
            for pt in (pts[0], pts[-1]):
                x, y = xy(pt)
                r = w * S * 0.5
                d.ellipse((x - r, y - r, x + r, y + r), None, aggdraw.Brush("white"))
        d.flush()
        return np.array(im, dtype="float32") / 255

    # Source has a muted pale edge outside the dark border and original #f4d500 fill.
    matte = np.zeros((1254, 1254, 4), "uint8")
    for mask, rgb, opacity in [
        (layer(4.2), (206, 190, 199), 0.54),
        (layer(2.78), (92, 54, 40), 0.95),
        (layer(1.36), (244, 213, 0), 1.0),
    ]:
        overlay = np.zeros_like(matte)
        overlay[:, :, :3] = rgb
        overlay[:, :, 3] = np.rint(mask * 255 * opacity)
        matte = np.array(Image.alpha_composite(Image.fromarray(matte), Image.fromarray(overlay)))
    return matte


def offset(i, x, y):
    if i == 1:
        return (-4, -4)
    if i in (2, 8):
        return (0, 0)
    if i == 6:
        return (-1, -1)
    if x > 190:
        if y < 140:
            return (0, [-7, 1, -9][i - 3])
        if y < 180:
            return ([2, 8, 2][i - 3], [-6, 2, -9][i - 3])
        return (0, [-4, -3, -13][i - 3])
    if y < 155:
        if x > 95:
            return ([-1, -3, -2][i - 3], [-5, -10, -18][i - 3])
        return ([-7, -13, -9][i - 3], [-4, -9, -16][i - 3])
    return ([-8, -16, -12][i - 3], [-2, -3, -13][i - 3])


def detached(a, z, i):
    _, c, stats, _ = cv2.connectedComponentsWithStats((a[:, :, 3] > 0).astype("uint8"))
    main = 1 + np.argmax(stats[1:, 4])
    dist = cv2.distanceTransform((z[:, :, 3] == 0).astype("uint8"), cv2.DIST_L2, 5)
    out = np.zeros_like(z)
    info = []
    for label, (x, y, w, h, N) in enumerate(stats):
        if label in (0, main):
            continue
        yy, xx = np.where(c == label)
        original = a[yy, xx, 3]
        A = np.zeros((h + 4, w + 4), "float32")
        A[yy - y + 2, xx - x + 2] = original / original.max()
        # Integrate 17 native opacity contours and calibrate each disconnected stroke.
        lo = paths(A, (np.arange(17) + 0.5) / 17, 0.06)
        mask = cv2.resize(lo, (round((w + 4) * S), round((h + 4) * S)), interpolation=cv2.INTER_CUBIC)
        mask = np.clip(mask * 1.15 - 0.047, 0, 1)
        for it in range(4):
            mask = np.minimum(1, mask * A.sum() * S * S / max(mask.sum(), 0.01))
        mask = np.rint(mask * original.max()).astype("uint8")
        dx, dy = offset(i, x, y)
        ox = round((x - 2 + dx) * S)
        oy = round((y - 2 + dy) * S)
        ay, ax = np.where(mask > 0)
        # Preserve all visible character texels. If needed, nudge a detached mark
        # to the nearest clear position next to its reference edge.
        best = None
        for ty in range(-9, 10):
            for tx in range(-9, 10):
                fy = oy + ay + ty * 4
                fx = ox + ax + tx * 4
                valid = (fy >= 0) & (fy < 1254) & (fx >= 0) & (fx < 1254)
                dd = dist[fy[valid], fx[valid]]
                if not len(dd):
                    continue
                cost = (
                    tx * tx
                    + ty * ty
                    + 350 * (1 - valid.mean())
                    + 2000 * (dd < 1).mean()
                    + 8 * max(0, 3 - dd.min())
                )
                if i == 2:
                    cost = tx * tx + ty * ty
                if best is None or cost < best[0]:
                    best = (cost, tx, ty)
        tx, ty = best[1:]
        fy = oy + ay + ty * 4
        fx = ox + ax + tx * 4
        ok = (fy >= 0) & (fy < 1254) & (fx >= 0) & (fx < 1254)
        fy = fy[ok]
        fx = fx[ok]
        out[fy, fx, :3] = [24, 16, 12] if i == 6 else [0, 0, 0]
        out[fy, fx, 3] = np.maximum(out[fy, fx, 3], mask[ay[ok], ax[ok]])
        info.append(
            [
                int(x),
                int(y),
                round(dx + tx * 4 / S, 2),
                round(dy + ty * 4 / S, 2),
                int((dist[fy, fx] < 1).sum()),
            ]
        )
    out[z[:, :, 3] > 0] = 0
    return out, info
