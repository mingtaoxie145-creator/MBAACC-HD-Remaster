import numpy as np
from PIL import Image

RES = Image.Resampling
S = 4

SHIFT = {
    "05": (-1, 0),
    "07": (1, -1),
    "08": (-1, 0),
    "13": (-2, 0),
    "25": (-2, 0),
    "29": (-2, 0),
    "51": (-1, 0),
}

TOP = 78

BOTTOM = 342

SIZE = (160 * S, 720 * S)


def fit_panel(source, n, side):
    a = Image.open(source).convert("RGBA")
    if a.size == (1000, 1573):
        # Center-crop just under 2.4% on either side of the 1000px-wide image.
        # Keep the complete vertical extent of the portrait, including the fringe.
        left = {"12": 19, "13": 13, "14": 36, "17": 19, "18": 13, "19": 29, "20": 11}.get(n, 23)
        a = a.crop((left, 0, left + 953, 1573))
    assert a.width >= 640 and a.height >= 1056 and abs(a.width / a.height - 160 / 264) < 0.025
    assert a.getchannel("A").getextrema() == (255, 255)
    im = a.convert("RGB").resize((S * 160, S * (BOTTOM - TOP)), RES.LANCZOS)
    # The 2P portrait is horizontally reversed. Some cards offset it by 1 or 2 pixels.
    dx, dy = (0, 0) if side == 1 else SHIFT.get(n, (0, 0))
    if dx or dy:
        pad = np.pad(np.asarray(im), ((12, 12), (12, 12), (0, 0)), mode="edge")
        im = Image.fromarray(pad).crop(
            (12 - dx * S, 12 - dy * S, 12 - dx * S + im.width, 12 - dy * S + im.height)
        )
    if side == 2:
        im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return im


def apply_panel(background, art):
    assert background.size == SIZE
    w, h = art.size
    # Match the vertical seams in the mostly dark regions next to the logo and name.
    top = (np.arange(h) + 0.5) / (S * 7)
    bottom = (h - np.arange(h) - 0.5) / (S * 9)
    fade = np.minimum(np.clip(top, 0.0, 1.0), np.clip(bottom, 0.0, 1.0))
    fade = fade * fade * (3 - 2 * fade)
    a = np.broadcast_to(fade[:, None], (h, w)).copy()
    # Retain the original thin ruled lines over the entire stack of UI layers.
    for x in (2, 6, 153, 157):
        a[:, S * x : S * (x + 1)] = 0
        a[:, S * x - 1] *= 0.6
        a[:, S * (x + 1)] *= 0.6
    mask = Image.fromarray(np.rint(255 * a).astype("uint8"))
    bg = background.copy()
    bg.paste(art, (0, TOP * S), mask)
    assert (
        bg.crop((0, BOTTOM * S, w, SIZE[1])).tobytes()
        == background.crop((0, BOTTOM * S, w, SIZE[1])).tobytes()
    )
    assert bg.crop((0, 0, w, TOP * S)).tobytes() == background.crop((0, 0, w, TOP * S)).tobytes()
    return bg
