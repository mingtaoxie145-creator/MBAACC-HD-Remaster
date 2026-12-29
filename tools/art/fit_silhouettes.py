from functools import lru_cache

import numpy as np
from PIL import Image, ImageOps

from .paths import RAW

RES = Image.Resampling
S = 4


def csel(i):
    return r"grp\c_sel_AA\Chara\csel_c%02d.png" % i


def sil(i):
    return r"grp\challenger_AA\silhouette\cha_silh%02d.png" % i


@lru_cache(maxsize=150)
def mask(path):
    return Image.open(path).convert("RGBA").getchannel("A")


@lru_cache(maxsize=500)
def tile(i, mirror=False):
    src = mask(RAW / csel(i))
    return ImageOps.mirror(src) if mirror else src


def asf(img):
    return np.asarray(img, dtype=np.float32) / 255


def coarse(i, indices):
    target = mask(RAW / sil(i))
    tgt = asf(target.resize((32, 64), RES.BILINEAR))
    hh, ww = tgt.shape
    sumsqr = (tgt * tgt).sum()
    picks = []
    for idx in indices:
        for mirror in (False, True):
            source = tile(idx, mirror)
            best = (9999,)
            for width in range(76, 307, 6):
                m = asf(source.resize((width, width), RES.BILINEAR))
                # Origins inside the original 512 pixel canvas.  Out-of-frame regions are zero.
                fftsize = (width, width)
                cross = np.fft.irfft2(
                    np.fft.rfft2(m) * np.conj(np.fft.rfft2(tgt, s=fftsize, axes=(-2, -1))),
                    s=fftsize,
                    axes=(-2, -1),
                )
                cross = cross[: width - hh + 1, : width - ww + 1]
                integral = np.pad((m * m).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
                sumsq = (
                    integral[hh:, ww:]
                    + integral[:-hh, :-ww]
                    - integral[hh:, :-ww]
                    - integral[:-hh, ww:]
                )
                err = (sumsq + sumsqr - 2 * cross) / tgt.size
                y, x = np.unravel_index(np.argmin(err), err.shape)
                new = (
                    float(err[y, x]),
                    idx,
                    mirror,
                    width / 64,
                    float(x) * 512 / width,
                    float(y) * 512 / width,
                )
                if new < best:
                    best = new
            picks.append(best)
    return sorted(picks)


def extract(source, z, left, top, factor=1):
    k = source.width / 512
    r = k / z / factor
    return source.transform(
        (int(256 * factor), int(512 * factor)),
        Image.Transform.AFFINE,
        (r, 0, left * k, 0, r, top * k),
        resample=RES.BILINEAR,
    )


def refine(i, params):
    _, idx, mirror, z, left, top = params
    target = mask(RAW / sil(i))
    im = tile(idx, mirror)
    for fac, steps in ((0.25, (3.0, 1.5, 0.75)), (0.5, (0.375, 0.2)), (1, (0.10, 0.05, 0.025))):
        t = asf(target.resize((int(256 * fac), int(512 * fac)), RES.BILINEAR))

        def score(z, left, top):
            b = asf(extract(im, z, left, top, fac))
            return float(((t - b) ** 2).mean()), z, left, top

        best = score(z, left, top)
        for step in steps:
            for q in range(12):
                d = step / 256
                possibles = [best]
                for sign in (1, -1):
                    possibles.append(
                        score(z / (1 + sign * d), left - 128 * sign * d / z, top - 256 * sign * d / z)
                    )
                    possibles.append(score(z, left + step * sign / z, top))
                    possibles.append(score(z, left, top + step * sign / z))
                better = min(possibles)
                if best == better:
                    break
                best = better
                err, z, left, top = best
    return [best[0], idx, mirror, z, left, top]


def calc(i):
    idx = {16: 29, 21: 34}.get(i, i)
    p = coarse(i, [idx])
    r = refine(i, p[0])
    if r[0] > 0.03:
        print("Searching all", i, r, flush=True)
        options = coarse(
            i, [int(q.stem[-2:]) for q in (RAW / "grp/c_sel_AA/Chara").glob("csel_c*.png")]
        )
        r = min(refine(i, item) for item in options[:4])
    return r
