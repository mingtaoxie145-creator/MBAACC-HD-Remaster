from pathlib import Path

import cv2
import numpy as np
from glyphs import mask_trace
from PIL import Image

RES = Image.Resampling
S = 4


def group(rel):
    f = Path(rel)
    if f.parent.name in ("stsel_en", "stsel_jp"):
        return "selection"
    if f.parent.name in ("ko_name", "rd_stag") or "com_cname" in rel:
        return "names"
    if "vs_command" in rel:
        return "cmd_en" if "eng" in rel else "cmd_jp"
    if "vs_prf" in rel:
        return "profile"
    if f.parent.name in ("vs_name00", "vs_name01", "win_name") or "st_name" in rel:
        return "titles"
    if "nextstage_AA" in rel:
        if f.parent.name == "bg_name":
            return "maps"
        if f.parent.name == "p_name" or "c_name" in rel:
            return "mapchars"
    return ""


def trace_letters(image, kind="", name=""):
    src = np.asarray(image.convert("RGBA"))
    hi = src[:, :, 3] > 48
    if not hi.any() or np.all(src == src[0, 0]):
        raise ValueError("flat or blank")
    a = src[:, :, 3].astype(np.float32)
    rgb = src[:, :, :3].astype(np.float32)
    mono = rgb.mean(axis=2)
    tint = "chr_stsel_en00" in name
    if tint:
        mono = (mono - 52) * 255 / (222 - 52)
        mono = np.clip(mono, 0, 255)
    elif (np.ptp(rgb[hi], axis=1) > 24).sum() > 5:
        raise ValueError("use color pipeline")
    solid = a.min() == 255
    white = mono[hi].min() >= 245
    thin = kind == "profile" or "map_bg02" in name
    inner = mono * a / 255
    if solid:
        alpha = np.full((src.shape[0] * S, src.shape[1] * S), 255, np.uint8)
        ca = 0
    else:
        alpha, ca = mask_trace(a, tiny=thin, soft=(kind == "soft"))
    if white:
        out = Image.new("RGB", (alpha.shape[1], alpha.shape[0]), "white")
        ci = 0
    else:
        ink, ci = mask_trace(inner, tiny=thin, soft=(kind == "soft"))
        if tint:
            ratio = (ink / 255.0)[:, :, None]
            color = (1 - ratio) * np.array([70, 9, 96]) + ratio * np.array([244, 192, 236])
            out = Image.fromarray(np.rint(color).astype("uint8"))
        else:
            out = Image.fromarray(ink).convert("RGB")
        if not solid:
            alpha = np.maximum(ink, alpha)
    out.putalpha(Image.fromarray(alpha))
    return out, ca + ci


def composited(im):
    x = np.array(im.convert("RGBA"), dtype=np.float32)
    x[:, :, :3] *= x[:, :, 3:] / 255.0
    return x


def validate(source, result):
    src = composited(source)
    compared = cv2.resize(composited(result), source.size, interpolation=cv2.INTER_AREA)
    ink = src[:, :, :3].max(axis=2)
    candidate = compared[:, :, :3].max(axis=2)
    alpha = src[:, :, 3]
    mask = ink + candidate > 20
    error = np.abs(ink - candidate)
    # Check individual small stroke components as well as the full label.
    n, labels, stats, cent = cv2.connectedComponentsWithStats(np.uint8(ink > 82))
    observed = np.bincount(labels.ravel(), weights=candidate.ravel(), minlength=n)
    original = np.bincount(labels.ravel(), weights=ink.ravel(), minlength=n)
    lost = np.flatnonzero((observed < original * 0.31) & (original > 140) & (np.arange(n) > 0))
    return dict(
        error=round(float(np.mean(error[mask])) if mask.any() else 0, 3),
        alpha=round(float(np.abs(alpha - compared[:, :, 3]).mean()), 3),
        mass=round(float(candidate.sum() / max(1, ink.sum())), 4),
        lost=int(len(lost)),
        components=int(n - 1),
    )
