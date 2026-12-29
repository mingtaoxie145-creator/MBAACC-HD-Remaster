"""Texture rasterization, transparency handling and localized overlays."""

import io
import struct

import cv2
import numpy as np
from glyphs import mask_trace
from PIL import Image, ImageFilter

cv2.setNumThreads(1)
RES = Image.Resampling


def readimg(b):
    pm = b[:4] == b"DDS " and b[84:88] in [b"DXT2", b"DXT4"]
    if pm:
        b = b[:84] + {b"DXT2": b"DXT3", b"DXT4": b"DXT5"}[b[84:88]] + b[88:]
    im = Image.open(io.BytesIO(b))
    im.load()
    if pm:
        a = np.array(im.convert("RGBA")).astype(np.float32)
        a[:, :, :3] = np.minimum(255, a[:, :, :3] * 255 / np.maximum(1, a[:, :, 3:]))
        im = Image.fromarray(a.astype("uint8"))
    return im


DXT2 = int.from_bytes(b"DXT2", "little")
DXT4 = int.from_bytes(b"DXT4", "little")


def imgload(data):
    if data[:2] == b"BM" and data[28] == 32:
        w, h = struct.unpack_from("<ii", data, 18)
        off = struct.unpack_from("<I", data, 10)[0]
        assert w > 0 and len(data) >= off + w * abs(h) * 4
        return Image.frombytes("RGBA", (w, abs(h)), data[off:], "raw", "BGRA", 0, 1 if h < 0 else -1)
    return readimg(data).convert("RGBA")


def glyph(v, tiny=False):
    return Image.fromarray(mask_trace(np.asarray(v), tiny=tiny)[0])


def byte(a):
    return np.clip(a + 0.5, 0, 255).astype(np.uint8)


def scaled(a, size):
    return cv2.resize(a.astype(np.float32), size, interpolation=cv2.INTER_CUBIC)


def painted(a):
    """Upsample channel coverage of localized multicolour UI without reflowing text."""
    w, h = a.size
    sz = (4 * w, 4 * h)
    f = np.array(a.convert("RGBA"), np.float32)
    av = f[:, :, 3]
    cv = f[:, :, :3]
    ap = scaled(av, sz)
    cp = scaled(cv * (av[:, :, None] / 255), sz)
    cp = cp * (255.0 / np.maximum(ap, 2.0))[:, :, None]
    # Stabilize single-pixel stems and smooth the stair edges at a four-pixel footprint.
    cp = cv2.addWeighted(cp, 1.39, cv2.GaussianBlur(cp, (0, 0), 1.35), -0.39, 0)
    ap = cv2.addWeighted(ap, 1.36, cv2.GaussianBlur(ap, (0, 0), 1.55), -0.36, 0)
    return Image.fromarray(np.dstack((byte(cp), byte(ap))))


def monochrome(a):
    f = np.asarray(a.convert("RGBA"))
    mask = f[:, :, 3]
    h, w = mask.shape
    if not np.any(mask > 0):
        return a.resize((4 * w, 4 * h), RES.NEAREST)
    if np.sum((np.ptp(f[:, :, :3], axis=2) > 24) & (mask > 36)) > 8:
        return painted(a)
    mono = np.rint(f[:, :, :3].mean(2)).astype("uint8")
    ai = mask_trace(mask)[0]
    v = mask_trace(byte(mono.astype(np.float32) * mask / 255))[0]
    ai = np.maximum(ai, v)
    lum = byte(v.astype(np.float32) * 255 / np.maximum(1, ai))
    out = Image.fromarray(lum).convert("RGB")
    out.putalpha(Image.fromarray(ai))
    return out


def localized_card(hd, raw, cn):
    """Keep retouched art and controls wherever the language patch has identical pixels."""
    assert hd.size == (640, 2880)
    a = np.asarray(raw.convert("RGB"))
    b = np.asarray(cn.convert("RGB"))
    change = np.any(a != b, axis=2)
    assert not change[:342].any()
    # Dilation includes both stroke outlines. Near unchanged symbols, only blend where necessary.
    coverage = cv2.dilate(np.uint8(change) * 255, np.ones((5, 5), np.uint8))
    coverage[:342] = 0
    patch = cn.crop((0, 342, 160, 720))
    paint = painted(patch).convert("RGB")
    matte = (
        Image.fromarray(coverage[342:])
        .resize(paint.size, RES.BILINEAR)
        .filter(ImageFilter.GaussianBlur(1.6))
    )
    base = hd.convert("RGB")
    base.paste(paint, (0, 1368), matte)
    assert np.array_equal(np.asarray(base)[:1368], np.asarray(hd.convert("RGB"))[:1368])
    return base.convert("RGBA")


def localized_cat(hd, cn):
    # White balloon is one component, separated from the character. Fill only the interior writing.
    gray = np.asarray(hd.convert("L"))
    n, labels, stat, cent = cv2.connectedComponentsWithStats(np.uint8(gray > 160))
    comp = int(labels[192 * 4, 268 * 4])
    assert comp != 0
    mask = np.uint8(labels == comp) * 255
    curves = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    filled = cv2.drawContours(np.zeros_like(mask), curves, -1, 255, cv2.FILLED)
    assert filled.sum() > 80000 * 255
    inner = cv2.erode(filled, np.ones((7, 7), np.uint8))
    out = hd.copy()
    out.paste((255, 255, 255, 255), (0, 0, *out.size), Image.fromarray(inner))
    # The Chinese label resides fully inside the original balloon.
    f = np.asarray(cn.convert("L"))
    small = cv2.resize(filled, (512, 512), interpolation=cv2.INTER_AREA)
    ink = (255 - f) * (cv2.erode(small, np.ones((3, 3), np.uint8)) > 252)
    plate = glyph(ink[180:275, 150:349], True)
    out.paste((0, 0, 0, 255), (600, 720, 1396, 1100), plate)
    return out


def source_bitmap(row):
    if row.get("translated") is not None:
        return imgload(row["translated"])
    return imgload(row["original"].read_bytes())


def recovered_alpha(row, hd):
    if not (row["k"].endswith(".bmp") and row["fmt"] == 21 and row["amin"] < 255):
        return hd
    if row.get("original") is None:
        return hd
    src = source_bitmap(row)
    ch = src.getchannel("A")
    if row["alpha"] == 0:
        ch = ch.resize(hd.size, RES.NEAREST)
    elif row["w"] * row["h"] <= 65536 and row["h"] <= 48:
        ch = glyph(ch)
    else:
        ch = ch.resize(hd.size, RES.LANCZOS)
    if ch.size != hd.size:
        ch = ch.resize(hd.size, RES.LANCZOS)
    hd.putalpha(ch)
    return hd


def combine(row):
    k = row["k"]
    loc = row["kind"]
    if loc == "menu":
        ui = row["file"]
        out = Image.open(ui).convert("RGBA")
        assert out.size == (1920, 1440)
        if row["original"] is not None:
            check = np.asarray(out.resize((640, 480)).convert("RGB"), dtype=np.float32)
            src = np.asarray(Image.open(row["original"]).convert("RGB"), dtype=np.float32)
            assert np.abs(check - src).mean() < 4.0
    elif loc == "stock":
        h = Image.open(row["file"]).convert("RGBA")
        out = recovered_alpha(row, h)
    else:
        src = source_bitmap(row)
        if k.startswith("apm_com/"):
            out = localized_card(Image.open(row["file"]), imgload(row["original"].read_bytes()), src)
        elif k == "grp/option/loading00.png":
            out = localized_cat(Image.open(row["file"]).convert("RGBA"), src)
        elif (
            k.startswith("grp/c_sel_aa/")
            or k.startswith("grp/system/")
            or k.startswith("grp/command/sys_")
        ):
            out = painted(src)
            if k == "grp/c_sel_aa/csel_style00.png" or k.startswith("grp/command/sys_"):
                clean = imgload(row["original"].read_bytes())
                diff = np.any(np.asarray(clean) != np.asarray(src), axis=2)
                mask = cv2.dilate(diff.astype(np.uint8), np.ones((5, 5), np.uint8)) * 255
                matte = Image.fromarray(mask).resize(out.size, RES.BILINEAR)
                prev = recovered_alpha(
                    dict(row, translated=None), Image.open(row["file"]).convert("RGBA")
                )
                out = Image.composite(out, prev, matte)
        elif "/vs_command/" in k:
            src0 = imgload(row["original"].read_bytes())
            diff = np.any(np.asarray(src0) != np.asarray(src), axis=2)
            cut = max(160, int(np.where(diff)[1].max() + 2) if diff.any() else 160)
            cut = min(src.width, cut)
            text = monochrome(src.crop((0, 0, cut, src.height)))
            out = Image.open(row["file"]).convert("RGBA")
            out.paste(text, (0, 0))
        else:
            out = monochrome(src)
    if out.width * row["h"] != out.height * row["w"]:
        raise ValueError(f"Aspect ratio changed for {k}")
    if out.width < row["w"] * 2 or out.mode != "RGBA":
        raise ValueError(f"Expected at least 2x RGBA for {k}")
    return out


def goal_size(row, im):
    w, h = row["w"], row["h"]
    key = row["k"]
    # 1440p is 3x the game's logical height. Give small labels, palettes and portraits extra sampling headroom.
    cap = 3
    if w * h <= 256 * 256 or key.startswith(
        (
            "grp/vsdemo_aa/vs_command/",
            "grp/c_sel_aa/palette/",
            "grp/vsdemo_aa/vs_color/",
            "grp/gauge_aa/face/",
            "grp/replay/rep_cha",
            "grp/system/loading",
            "grp/roundcall_aa/ko/ko_name/",
        )
    ):
        cap = 4
    if key.startswith(("apm_com/", "grp/c_sel_aa/chara/", "grp/c_sel_aa/csel_icon")):
        cap = 3
    if max(w, h) >= 1024:
        cap = 2
    if row["pw"] * row["ph"] > 1024 * 512:
        cap = 2
    sc = min(cap, im.width / w, 4096 / max(row["pw"], row["ph"]))
    tw, th = round(sc * w), round(sc * h)
    pw, ph = round(sc * row["pw"]), round(sc * row["ph"])
    assert abs(tw * row["pw"] - pw * w) < max(row["pw"], w) and abs(th * row["ph"] - ph * h) < max(
        row["ph"], h
    )
    return (tw, th), (pw, ph)


def render(row):
    base = combine(row)
    content, canvas = goal_size(row, base)
    if base.size != content:
        if "win_chara_red/" in row["k"]:
            base = Image.merge("RGBA", tuple(c.resize(content, RES.LANCZOS) for c in base.split()))
        elif row["k"].startswith("grp/c_sel_aa/palette/"):
            base = base.resize(content, RES.NEAREST)
        else:
            base = base.resize(content, RES.LANCZOS)
    if row["fmt"] in (DXT2, DXT4):
        # The engine blends DXT2/4 as pre-multiplied colour. Match its source conventions.
        a = np.array(base)
        al = a[:, :, 3].astype(np.uint16)
        for t in range(3):
            a[:, :, t] = ((a[:, :, t].astype(np.uint16) * al + 127) // 255).astype(np.uint8)
        base = Image.fromarray(a)
    if row["fmt"] == 22:
        base.putalpha(255)
    return base, canvas


def flags(r):
    key = r["k"]
    f = 0
    if any(
        x in key
        for x in (
            "/palette/",
            "/vs_color/",
            "_mask",
            "/noise_mask/",
            "/fontex",
            "/linetex",
            "/exfade.",
            "/gauge00",
            "/gauge02",
            "_newfx/",
            "fade_black00.",
            "/win_chara_red/",
            "/ko_ef/",
        )
    ):
        f |= 1
    if r["fmt"] in (DXT2, DXT4):
        f |= 2
    if r["kind"] == "zh":
        f |= 4
    if r["kind"] == "mapfix":
        f |= 8
    return f
