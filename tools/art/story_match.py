import numpy as np
from PIL import Image

from .paths import RAW
from .restore_var import face
from .story_offset import K, W, array

RES = Image.Resampling
S = 4


def dark(f, h, z):
    a, b = [array(RAW / face(j)) for j in (f, h)]
    assert np.array_equal(a[:, :, 3], b[:, :, 3])
    x = a[:, :, :3].astype("float32") - 10
    y = b[:, :, :3].astype("float32") - 10
    m = a[:, :, 3:] > 225
    r = (x * y * m).sum((1, 2)) / np.maximum((x * x * m).sum((1, 2)), 1)
    err = np.abs(x * r[:, None, None] - y)[a[:, :, 3] > 225]
    print("blend residual max", err.max())
    assert err.max() < 1.01
    r = np.maximum.accumulate(np.clip(r, 0, 1))
    yy = (np.arange(W) + 0.5) / K - 0.5
    curve = np.interp(yy, np.arange(256), r)
    out = z.copy()
    out[:, :, :3] = (
        np.rint(10 + (z[:, :, :3].astype(float) - 10) * curve[:, None, None])
        .clip(0, 255)
        .astype("uint8")
    )
    out[out[:, :, 3] == 0] = 0
    assert np.array_equal(z[:, :, 3], out[:, :, 3])
    return out, f"from {f} exact native alpha, dark ramp, source residual max {err.max():.3f}"
