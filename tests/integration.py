"""Integration test using an isolated copy of the eleven validated stock files, with synthetic saves."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "data" / "steam.json").read_bytes())


def run(game):
    data = ROOT / "dist" / "installer" / "Data"
    index = ROOT / "build" / "content.idx"
    if not data.exists() or not index.is_file():
        raise SystemExit("Build a local installer first")
    csc = next(
        p
        for d in ("Framework64", "Framework")
        if (p := Path(os.environ["WINDIR"]) / "Microsoft.NET" / d / "v4.0.30319/csc.exe").is_file()
    )
    with tempfile.TemporaryDirectory(prefix="hd-integration-", dir=ROOT / "build") as tmp:
        base = Path(tmp).resolve()
        fixture = base / "fixture"
        if len(str(fixture)) > 119:
            raise SystemExit("Checkout path too long for the test game folder")
        exe = base / "Integration.exe"
        subprocess.run(
            [
                str(csc),
                "/nologo",
                "/utf8output",
                "/codepage:65001",
                "/target:exe",
                "/optimize+",
                "/define:LAB",
                "/r:System.Core.dll",
                "/r:System.IO.Compression.dll",
                "/r:System.IO.Compression.FileSystem.dll",
                "/resource:build\\content.idx,content.idx",
                "/out:" + str(exe),
                "tests\\Integration.cs",
                "installer\\PatchEngine.cs",
                "installer\\WindowConfig.cs",
                "installer\\Content.cs",
                "installer\\Changes.cs",
            ],
            check=True,
            cwd=ROOT,
        )
        (fixture / "System").mkdir(parents=True)
        (fixture / "MBAACC_CN/Saves").mkdir(parents=True)
        (fixture / "temporary-test").write_text(base.name, encoding="ascii")
        (fixture / "System/_App.ini").write_bytes(b"[System]\r\nLanguage=1\r\nWindowed=1\r\n")
        (fixture / "MBAACC_CN/Saves/roundtrip.txt").write_bytes(b"old save")
        (fixture / "d3d9.dll").write_bytes(b"old plugin")
        for key, info in LOCK["stock"].items():
            if Path(key).name != key or (game / key).stat().st_size != info["size"]:
                raise ValueError(f"Unsupported input {key}")
            shutil.copyfile(game / key, fixture / key)
        print("Running isolated test", flush=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("MBAACC_TEST_")}
        subprocess.run([exe], check=True, cwd=base, env=env)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True, help="Read-only input folder")
    run(parser.parse_args().game)
