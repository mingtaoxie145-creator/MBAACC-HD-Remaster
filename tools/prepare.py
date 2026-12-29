"""Prepare individual registered PNGs. All output is confined to a separate staging tree."""

import argparse
import hashlib
import os
from pathlib import Path

from formats import ROOT, child, require, safe_name

SYSTEM_NAMES = (
    "fontex00_eng fontex00 dbgfnt dbgfnt00 dbgfnt01 dbgfnt02 loading_00 "
    "p07nam00 title_manu00 tmfont00 tmfont01 win_spell00"
).split()


def locate(items, source, count=None):
    files = list(items)
    if count is not None:
        require(len(files) == count, f"Expected a complete input tree with {count} files in this group")
    require(source in files, f"No recipe for {source.name} in this group")
    return files.index(source)


def process(mode, name, master):
    import numpy as np
    from art.paths import MASTERS, OUT, RAW
    from PIL import Image

    source = child(RAW, name)
    path = Path(name)
    original = Image.open(source).convert("RGBA")
    a = np.array(original)
    if mode == "align":
        from art.align_redraw import align, clean

        image = Image.open(master or child(MASTERS, name))
        return align(original, clean(image), name.replace("/", "\\"))
    if mode in ("card", "card-symbols"):
        from art.rebuild_card_ui import compose

        base = np.array(Image.open(master or child(OUT, name)).convert("RGB"))
        require(base.shape == (2880, 640, 3) and a.shape == (720, 160, 4), "Wrong card dimensions")
        raw = a[:, :, :3].copy()
        default = "default_" in name
        out = compose(raw, base, default)
        if mode == "card-symbols":
            from art.rebuild_card_symbols import command, rules, style, title

            require(
                path.stem.startswith("apm_com_") and path.stem.split("_")[2] not in ("08", "23", "28"),
                "Unsupported command sheet variant",
            )
            if default:
                rot = -1 if "1p" in path.stem else 1
                flat = np.rot90(out, rot).copy()
                title(flat, True)
                out = np.rot90(flat, -rot).copy()
            else:
                title(out, False)
                style(out, raw, int(path.stem[-1]))
                symbols = [command(out, raw, line) for line in rules(raw)]
                require(len(symbols) in (4, 5), "Unexpected command count")
        if not default:
            require(np.array_equal(out[312:1368], base[312:1368]), "Card portrait was modified")
        return Image.fromarray(out)
    if mode == "letters":
        from art.trace_glyphs import group, trace_letters, validate

        out, _ = trace_letters(original, group(name), name)
        print("Contour check", validate(original, out))
        return out
    if mode == "palette":
        from art import rebuild_palette as m

        if path.stem.lower().startswith("color_mask"):
            fn = m.fade
        elif path.stem.lower().startswith("vs_mask"):
            fn = m.diagonal
        else:
            fn = m.palette
        out, _ = fn(a)
        require(np.array_equal(np.asarray(out)[2::4, 2::4], a), "Functional palette samples changed")
        return out
    if mode == "hud":
        from art import rebuild_hud as m

        out, _ = m.trace(locate(m.paths, source), a)
        print("HUD check", m.validate(a, out))
    elif mode == "geometry":
        from art import rebuild_geometry as m

        i = locate(m.paths, source)
        mapping = {**m.first, **m.second, **m.third}
        require(i in mapping, "No geometry recipe for this file")
        out, _ = mapping[i](i, a)
    elif mode == "effects":
        from art import rebuild_effects as m

        locate(m.files(), source)
        key = path.stem
        require(key != "RingEff", "Solid control texture is intentionally excluded")
        if any(s in key for s in ("cha_Emb", "line", "blood", "Flare")):
            out, _ = m.fine(a, key)
        elif any(s in key for s in ("noise", "break", "crack")):
            out, _ = m.grain(a, key, hashlib.sha256(source.read_bytes()).hexdigest())
        else:
            out, _ = m.rays(a, key)
        print("Effect check", m.check(a, out))
    elif mode == "system":
        from art.ui_system import make

        out, _ = make(SYSTEM_NAMES.index(path.stem.lower()), a)
    elif mode == "rank":
        from art.ui_rank import draw_map, draw_type

        out, _ = draw_map(a) if path.stem == "map_m00" else draw_type(a, path.stem)
    else:
        from art import rebuild_logos, rebuild_masks, rebuild_staff, rebuild_type

        recipes = {
            "logos": (rebuild_logos, 21),
            "masks": (rebuild_masks, 10),
            "staff": (rebuild_staff, 21),
            "type": (rebuild_type, 12),
        }
        module, count = recipes[mode]
        i = locate(module.files(), source, count)
        src = a.astype(np.float32)
        if mode == "logos":
            require(i != 3, "Illustrated sheet is excluded")
            fn = module.ui if i >= 10 else module.marks if i < 7 else module.title
        else:
            fn = {
                "masks": rebuild_masks.screens,
                "staff": rebuild_staff.sheets,
                "type": rebuild_type.redraw,
            }[mode]
        out, _ = fn(src, i)
    require(
        out.dtype == np.uint8 and out.shape == (original.height * 4, original.width * 4, 4),
        "Unexpected 4x result",
    )
    return Image.fromarray(out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "mode",
        choices=(
            "align",
            "card",
            "card-symbols",
            "letters",
            "palette",
            "hud",
            "geometry",
            "effects",
            "rank",
            "system",
            "logos",
            "masks",
            "staff",
            "type",
        ),
    )
    p.add_argument("files", nargs="+", help="PNG paths relative to --images with forward slashes")
    p.add_argument("--images", type=Path, default=ROOT / "local/images")
    p.add_argument("--masters", type=Path, default=ROOT / "local/masters")
    p.add_argument(
        "--png", type=Path, default=ROOT / "local/png", help="Already processed cards and title layers"
    )
    p.add_argument("--master", type=Path, help="Single redrawn portrait or card for align/card")
    p.add_argument("--output", type=Path, default=ROOT / "local/prepared")
    args = p.parse_args()
    require(not args.master or len(args.files) == 1, "--master requires one input")
    for source in (args.images, args.masters, args.png):
        require(
            not args.output.resolve().is_relative_to(source.resolve()), "Use a separate output folder"
        )
    os.environ["MBAACC_PNG"] = str(args.png.resolve())
    os.environ["MBAACC_IMAGES"] = str(args.images.resolve())
    os.environ["MBAACC_MASTERS"] = str(args.masters.resolve())
    import cv2

    cv2.setNumThreads(2)
    for rel in args.files:
        name = safe_name(rel.replace("\\", "/"))
        require(name.lower().endswith(".png"), "Expected PNG path")
        dest = child(args.output, name)
        require(not dest.exists(), f"{dest} exists, choose another output folder")
        out = process(args.mode, name, args.master)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as target:
            out.save(target, format="PNG", compress_level=5)
        print(name, out.size)


if __name__ == "__main__":
    main()
