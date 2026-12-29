from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from .paths import MASTERS, RAW

RES = Image.Resampling
S = 4


def clean(im):
    im = im.convert("RGBA")
    # Suppress the nearly invisible RGB fringe in cutouts, leaving antialiasing intact.
    pix = np.array(im)
    pix[pix[:, :, 3] < 5] = 0
    pix[:, :, 3][pix[:, :, 3] >= 251] = 255
    return Image.fromarray(pix)


def bbox(im, level=128):
    return im.getchannel("A").point(lambda v: 255 * (v >= level)).getbbox()


def fit(im, a, b, size):
    lo_value, t, r, bm = a
    ll, tt, rr, bb = b
    sx = (rr - ll) / (r - lo_value)
    sy = (bb - tt) / (bm - t)
    if sx == 1 and sy == 1 and a == b and im.size == size:
        return im
    w, h = im.size
    result = Image.new("RGBA", size)
    result.paste(
        im.resize((round(w * sx), round(h * sy)), RES.LANCZOS),
        (round(ll - lo_value * sx), round(tt - t * sy)),
    )
    return result


def projected(b, raw, size):
    return tuple(round(v * size[i % 2] / raw.size[i % 2]) for i, v in enumerate(b))


def portrait(raw, im, rel):
    dst = projected(bbox(raw, 148), raw, im.size)
    src = bbox(im, 128)
    if not src or not dst:
        raise ValueError("empty portrait")
    if any(abs(s - d) > 0.15 * im.size[i % 2] for i, (s, d) in enumerate(zip(src, dst))):
        raise ValueError("pose or bounds need review")
    if Path(rel).stem in ("rank_ch0022", "rank_ch0030", "rank_ch0051"):
        # The original artwork fades into the transparent left-hand side.
        envelope = np.asarray(raw.getchannel("A")).max(axis=0)
        envelope = np.maximum.accumulate(envelope)
        limit = Image.fromarray(envelope[None, :]).resize((im.width, 1), RES.BILINEAR)
        mapped = fit(im, src, (0, *dst[1:]), im.size)
        mapped.putalpha(
            Image.fromarray(np.minimum(np.asarray(mapped.getchannel("A")), np.asarray(limit)))
        )
        return mapped
    if "nextstage_AA" in rel:
        # Keep the 3 source pixels of clear padding under the hard crop.
        aligned = fit(im, src, dst, im.size)
        alpha = aligned.getchannel("A")
        limit = dst[-1]
        shadow = alpha.filter(ImageFilter.GaussianBlur(im.width / 256 * 1.65)).point(
            lambda v: round(v * 0.88)
        )
        backing = Image.new("RGBA", im.size)
        backing.putalpha(shadow)
        backing.alpha_composite(aligned)
        backing.paste((0, 0, 0, 0), (0, limit, im.width, im.height))
        return backing
    return fit(im, src, dst, im.size)


def gauge(raw, im, rel):
    assert raw.size == (256, 128)
    w, h = im.size
    right = rel.endswith("_01.png")
    mask = raw.getchannel("A")
    if rel.endswith("face02_01.png"):
        # The generator added a low-alpha haze between the three opaque blades.
        a = np.asarray(im.getchannel("A")).astype(np.float32)
        a[: round(h * 0.42)] = np.interp(a[: round(h * 0.42)], [0, 72, 235, 255], [0, 0, 240, 255])
        im.putalpha(Image.fromarray(a.astype(np.uint8)))
    # Align the portrait vertically with its original eight-pixel tall label.
    a = np.asarray(im.resize((512, 256), RES.BILINEAR))
    bright = (
        (np.min(a[:, :, :3], axis=2) > 188) & (np.ptp(a[:, :, :3], axis=2) < 35) & (a[:, :, 3] > 140)
    )
    scores = np.convolve(bright.sum(1), np.ones(16), "valid")
    start = (np.argmax(scores[100:140]) + 100) / 2
    fixed = {"face23_00": 62.0, "face23_01": 52.0, "face10_01": 65.0, "face12_00": 63, "face12_01": 62}
    start = fixed.get(Path(rel).stem, start)
    if abs(start - 56) > 1.5 and start > 56:
        height = round(h * 60 / (start + 4))
        layer = Image.new("RGBA", im.size)
        layer.paste(im.resize((w, height), RES.LANCZOS), (0, 0))
        im = layer
    elif start < 54.5:
        height = round(h * 60 / (start + 4))
        im = im.resize((w, height), RES.LANCZOS).crop((0, 0, w, h))
    # The health bar crosses this exact slot in the original texture.
    x0, x1 = (0, w - round(w * 60 / 256)) if right else (round(w * 60 / 256), w)
    y0 = round(h * 38 / 128)
    y1 = round(h * (50 if "face12_" in rel else 51) / 128)
    im.paste((0, 0, 0, 0), (x0, y0, x1, y1))
    # Match the original solid black lower tab without touching the lettering.
    orig = np.array(mask.resize(im.size, RES.BICUBIC), dtype="float32")
    arr = np.array(im)
    y = (np.arange(h, dtype=np.float32) + 0.5) * 128 / h
    mix = np.clip((y[:, None] - 71) / 8, 0, 1)
    mix = mix * mix * (3 - 2 * mix)
    fade = np.clip((y[:, None] - 65) / 5, 0, 1)
    baseline = np.maximum(arr[:, :, 3], orig * fade)
    base = baseline * (1 - mix) + orig * mix
    multiplier = arr[:, :, 3] / np.maximum(1, baseline)
    arr[:, :, 3] = np.rint(base).astype(np.uint8)
    arr[:, :, :3] = np.rint(arr[:, :, :3] * ((1 - mix) * multiplier)[:, :, None]).astype(np.uint8)
    arr[arr[:, :, 3] == 0] = 0
    return Image.fromarray(arr)


def glyph_region(mask, w, h):
    # Retain exactly the two label shapes. Pale garments may otherwise bleed into
    # the translucent triangle, especially on the Red Arcueid portrait.
    small = Image.fromarray(mask.astype("uint8")).resize((640, 320), RES.BILINEAR)
    array = np.array(small) > 135
    components = []
    for y, x in np.argwhere(array):
        if not array[y, x]:
            continue
        stack = [(y, x)]
        array[y, x] = False
        part = []
        while stack:
            a, b = stack.pop()
            part.append((a, b))
            for c, d in ((a, b - 1), (a, b + 1), (a - 1, b), (a + 1, b)):
                if array[c, d]:
                    stack.append((c, d))
                    array[c, d] = False
        if len(part) > 100:
            components.append(part)
    candidates = sorted(components, key=len, reverse=True)[:2]
    if len(candidates) < 2:
        raise ValueError("VS label needs review")
    comp = np.zeros(array.shape, dtype="uint8")
    for part in candidates:
        y, x = zip(*part)
        if not (26 < np.mean(y) / 5 < 38 and 9 < np.mean(x) / 5 < 32):
            raise ValueError("extra white shape near VS label")
        comp[y, x] = 255
    gate = Image.fromarray(comp).filter(ImageFilter.MaxFilter(5)).resize((w, h), RES.BILINEAR)
    return np.minimum(mask, np.asarray(gate))


def eye_strip(raw, im, rel):
    # Each network strip has a slightly different vertical crop of the ranking art.
    base = Image.open(RAW / "grp/ranking_AA/rank_chara" / Path(rel).name).convert("RGBA")
    assert base.size == (512, 32) and raw.size in ((512, 32), (390, 25))
    factor = 6
    im = clean(im)
    if Path(rel).stem in ("rank_ch0111",):
        im.putalpha(im.getchannel("A").point(lambda a: max(0, min(255, round((a - 76) * 255 / 164)))))
    al = np.asarray(im.getchannel("A")) > 150
    ys = np.flatnonzero(al.sum(axis=1) > im.width * 0.19)
    xs = np.flatnonzero(al.sum(axis=0) > max(3, len(ys) * 0.025))
    if not len(ys) or not len(xs):
        raise ValueError("missing eye detail")
    left, top, right, bottom = (int(xs[0]), int(ys[0]) + 2, int(xs[-1]) + 1, int(ys[-1]) - 1)
    lo_value, t, r, b = bbox(base, 110)
    if (bottom - top) < 86:
        raise ValueError("insufficient original detail")
    ratio = (right - left) / (bottom - top) * b / (r - lo_value)
    if ratio < 0.66 or ratio > 1.50:
        raise ValueError("check eye crop ratio " + str(round(ratio, 2)))
    strip = im.crop((left, top, right, bottom))
    strip = strip.resize(((r - lo_value) * factor, 32 * factor), RES.LANCZOS)
    layer = Image.new("RGBA", (512 * factor, 32 * factor))
    layer.paste(strip, (lo_value * factor, 0))
    if raw.size == base.size:
        return layer
    source = np.asarray(base, dtype="float32")
    net = np.asarray(raw, dtype="float32")
    # Validate the precise window using the original alpha, independently of lighting.
    error, x, y = min(
        (np.abs(source[y : y + 25, x : x + 390, 3] - net[:, :, 3]).mean(), x, y)
        for y in range(8)
        for x in (48, 49, 50)
    )
    assert error == 0 and x == 49
    basecrop = source[y : y + 25, x : x + 390]
    out = np.array(layer.crop(tuple(z * factor for z in (x, y, x + 390, y + 25))))
    # Reconstruct the original darkening curve for each portrait. The game uses
    # different channel curves between the ranking and network menu assets.
    for c in range(3):
        keep = net[:, :, 3] > 220
        src = basecrop[:, :, c][keep]
        dst = net[:, :, c][keep]
        values = []
        for lo in range(0, 256, 8):
            use = (src >= lo) & (src < lo + 8)
            if use.sum() >= 7:
                values.append([np.median(src[use]), np.median(dst[use])])
        levels = np.array(values)
        assert len(levels) >= 4
        if levels[0, 0] != 0:
            levels = np.vstack(([0.0, 0.0], levels))
        if levels[-1, 0] < 255:
            levels = np.vstack(
                (levels, [255.0, min(245, levels[-1, 1] + (255 - levels[-1, 0]) * 0.77)])
            )
        curve = np.interp(np.arange(256), levels[:, 0], np.maximum.accumulate(levels[:, 1]))
        out[:, :, c] = np.rint(curve).astype("uint8")[out[:, :, c]]
    return Image.fromarray(out)


def align(raw, im, rel):
    if "\\rank_ch01" in rel:
        return eye_strip(raw, im, rel)
    if abs(im.width * raw.height / (im.height * raw.width) - 1) > 0.006:
        raise ValueError("aspect ratio mismatch")
    if im.width <= raw.width or im.height <= raw.height:
        raise ValueError("not high definition")
    if "rep_cha\\" in rel or "rep_cha_s\\" in rel:
        if "rep_cha_s\\" in rel:
            # Use the largest exact 5:2 canvas without distorting the small portraits.
            unit = min(im.width // 5, im.height // 2)
            dx, dy = (im.width - 5 * unit) // 2, (im.height - 2 * unit) // 2
            im = im.crop((dx, dy, dx + 5 * unit, dy + 2 * unit))
            shift = {
                "rip_cha1P_s06": 0.062,
                "rip_cha1P_s08": 0.053,
                "rip_cha1P_s09": 0.093,
                "rip_cha2P_s01": 0.115,
                "rip_cha2P_s02": 0.11,
            }.get(Path(rel).stem)
            if shift:
                x0 = round(im.width * shift)
                im = im.crop((x0, 0, im.width, im.height)).resize(im.size, RES.LANCZOS)
            elif Path(rel).stem == "rip_cha1P_s18":
                im = im.crop((28, 98, 1763, 792)).resize(im.size, RES.LANCZOS)
        if "rip_cha2" in rel:
            w, h = im.size
            if "rep_cha_s\\" in rel:
                # Original 40 x 16 hard cut follows x + y = 21.
                fx = (np.arange(w, dtype=np.float32) + 0.5) * 40 / w
                fy = (np.arange(h, dtype=np.float32) + 0.5) * 16 / h
                a = np.clip((fx[None, :] + fy[:, None] - 21.5) * w / 40 + 0.5, 0, 1)
                im.putalpha(Image.fromarray(np.rint(255 * a).astype("uint8")))
            else:
                # Only the foreground and the VS label stay opaque across the diagonal.
                fx = (np.arange(w, dtype=np.float32) + 0.5) * 128 / w
                fy = (np.arange(h, dtype=np.float32) + 0.5) * 64 / h
                a = np.clip((fx[None, :] + 0.75 * fy[:, None] - 48) * w / 128 + 0.5, 0, 1) * 235 + 20
                box = (fx[None, :] > 5) & (fx[None, :] < 34) & (fy[:, None] > 22) & (fy[:, None] < 42)
                rgb = np.asarray(im)[:, :, :3]
                bright = np.min(rgb, axis=2).astype(np.float32)
                label = np.clip((bright - 246) * 255 / 6, 0, 255) * box * (np.ptp(rgb, axis=2) < 8)
                label = glyph_region(label, w, h)
                label = (
                    Image.fromarray(label.astype("uint8"))
                    .filter(ImageFilter.MaxFilter(7))
                    .filter(ImageFilter.GaussianBlur(0.65))
                )
                a = np.maximum(a, np.asarray(label))
                im.putalpha(Image.fromarray(np.rint(a).astype("uint8")))
        elif im.getchannel("A").getextrema() != (255, 255):
            raise ValueError("replay transparency")
        return im
    im = clean(im)
    if "grp\\cut\\" in rel:
        # Remove isolated low-alpha specks without softening actual art edges.
        alpha = im.getchannel("A")
        strong = alpha.point(lambda x: 255 if x > 100 else 0)
        near = strong.filter(ImageFilter.MaxFilter(7))
        im.putalpha(Image.fromarray(np.minimum(np.asarray(near), np.asarray(alpha))))
        b = bbox(im, 150)
        target = projected(bbox(raw, 128), raw, im.size)
        if max(abs(v - u) for v, u in zip(b, target)) > im.width * 0.10:
            raise ValueError("cut portrait needs positioning")
        im = fit(im, b, target, im.size)
        if target[3] < im.height:
            im.paste((0, 0, 0, 0), (0, target[3], im.width, im.height))
        return im
    if "gauge_AA\\face\\" in rel:
        return gauge(raw, im, rel)
    if "nextstage_AA\\face\\" in rel or "ranking_AA\\rank_chara\\rank_ch00" in rel:
        return portrait(raw, im, rel)
    if "vsdemo_AA\\vs_flash\\" in rel:
        if rel.endswith("vs_fl12.png"):
            # The outer black field below the chin should show through. Keep the
            # dark gray tufts and extend their alpha slightly to retain ink outlines.
            px = np.asarray(im)
            w, h = im.size
            xx = np.arange(w)[None, :] * 512 / w
            yy = np.arange(h)[:, None] * 512 / h
            field = (xx < 217) & (
                yy
                > np.interp(
                    xx,
                    [0, 17, 34, 55, 75, 85, 105, 140, 167, 217],
                    [280, 293, 302, 311, 319, 325, 334, 343, 325, 345],
                )
            )
            alpha = px[:, :, 3].copy()
            matte = np.clip((px[:, :, 0].astype("float32") - 13) * 10, 0, 255)
            matte = Image.fromarray(matte.astype("uint8")).filter(ImageFilter.MedianFilter(3))
            matte = matte.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(1.0))
            alpha[field] = np.minimum(alpha, np.asarray(matte))[field]
            alpha[round(492 * h / 512) :] = 0
            im.putalpha(Image.fromarray(alpha))
        alpha = np.array(im.getchannel("A"))
        orig = np.array(raw.getchannel("A"))
        limits = np.array(
            Image.fromarray(orig.max(0).reshape(1, -1)).resize((im.width, 1), RES.BILINEAR)
        )
        limit = round(raw.getbbox()[3] * im.height / raw.height)
        dest = projected(bbox(raw, 96), raw, im.size)
        box = bbox(im, 120)
        dst = (dest[0], dest[1], box[2], limit)
        im = fit(im, box, dst, im.size)
        alpha = np.minimum(np.asarray(im.getchannel("A")), limits)
        alpha[limit:] = 0
        if rel.endswith("vs_fl16b.png"):
            partner = rel.replace("16b.png", "16a.png")
            assert np.array_equal(orig, np.asarray(Image.open(RAW / partner).convert("RGBA"))[:, :, 3])
            source = MASTERS / partner
            reference = align(
                Image.open(RAW / partner).convert("RGBA"), Image.open(source).convert("RGBA"), partner
            )
            common = np.asarray(reference.getchannel("A"))
            assert np.minimum(alpha, common).sum() / np.maximum(alpha, common).sum() > 0.99
            alpha = common
        im.putalpha(Image.fromarray(alpha))
        return im
    return im
