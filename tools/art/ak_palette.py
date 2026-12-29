import cv2
import numpy as np
from PIL import Image

RES = Image.Resampling
S = 4


def transfer(src, diff):
    rgb = src[:, :, :3].astype("float32")
    r, g, b = rgb.transpose(2, 0, 1)
    # The original changed only the neutral hair swatches. Use the actual
    # differences to gate the same palette over the aligned HD locks.
    w, h = src.shape[1], src.shape[0]
    disp = cv2.resize(diff.astype("uint8"), (w, h), interpolation=cv2.INTER_NEAREST)
    hull = cv2.dilate(disp, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (75, 75)))
    neutral = np.ptp(rgb, axis=2)
    val = (r + g + b) / 3

    def ramp(m, left, h):
        return np.clip((m - left) / (h - left), 0, 1)

    power = (1 - ramp(neutral, 6, 17)) * (1 - ramp(val, 98, 122)) * ramp(val, 3, 13) * hull
    # Exclude the eyes, lashes and the nose even where their black ink is neutral.
    exclusion = np.zeros_like(power)
    for path in [
        [(423, 774), (453, 758), (505, 768), (525, 783), (529, 823), (453, 831)],
        [
            (629, 772),
            (664, 750),
            (701, 744),
            (723, 745),
            (749, 752),
            (756, 763),
            (739, 794),
            (713, 814),
            (643, 823),
        ],
        [(527, 826), (685, 826), (669, 936), (552, 934)],
    ]:
        cv2.fillPoly(exclusion, [np.array(path)], 1)
    power *= 1 - cv2.GaussianBlur(exclusion, (5, 5), 0.90)
    power *= ramp(val, 6, 16)
    # Main/shadow medians on the HD source are 78.5 and 33. The corresponding
    # target swatches are [204,20,51] and [74,0,30] on the original.
    knots = np.array([0, 5, 12, 20, 30, 33, 37, 49, 66, 74, 78.5, 84, 99, 120])
    palette = np.array(
        [
            [0, 0, 0],
            [5, 3, 5],
            [22, 0, 11],
            [44, 0, 20],
            [70, 0, 28],
            [74, 0, 30],
            [79, 1, 32],
            [112, 5, 36],
            [172, 13, 44],
            [199, 18, 49],
            [204, 20, 51],
            [208, 22, 54],
            [217, 33, 64],
            [220, 52, 83],
        ]
    )
    red = np.stack([np.interp(val, knots, channel) for channel in palette.T], 2)
    out = src.copy()
    out[:, :, :3] = np.rint(rgb * (1 - power[:, :, None]) + red * power[:, :, None]).astype("uint8")
    return out
