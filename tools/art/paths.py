"""Private file locations used only while running offline art tools."""

import os
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[2] / "local"
RAW = Path(os.environ.get("MBAACC_IMAGES", LOCAL / "images")).resolve()
OUT = Path(os.environ.get("MBAACC_PNG", LOCAL / "png")).resolve()
MASTERS = Path(os.environ.get("MBAACC_MASTERS", LOCAL / "masters")).resolve()
font_dir = str(Path(os.environ.get("WINDIR", ".")) / "Fonts") + os.sep
