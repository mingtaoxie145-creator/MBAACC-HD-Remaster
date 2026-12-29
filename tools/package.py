"""Assemble a private installer payload. The third-party ZIP stays outside Git."""

import argparse
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

from formats import (
    ASSETS,
    LOCK,
    ROOT,
    check_zip,
    child,
    digest,
    require,
    safe_name,
    validate_asset,
)


def archive_rows(path):
    check_zip(path)
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        require(len(members) == LOCK["entries"], "Wrong member count")
        seen = set()
        for item in members:
            name = safe_name(item.filename)
            require(
                not item.is_dir() and (name == "dinput8.dll" or name.startswith("MBAACC_CN/")),
                f"Unexpected translation file {name}",
            )
            require(name.casefold() not in seen, f"Duplicate translation entry {name}")
            seen.add(name.casefold())
            with archive.open(item) as data:
                sha = hashlib.file_digest(data, "sha256").hexdigest()
            if name == "dinput8.dll":
                require(sha == LOCK["dinput8_sha256"], "Unexpected translation DLL")
            if name == f"MBAACC_CN/releases/{LOCK['rev']}/manifest.json":
                require(sha == LOCK["manifest_sha256"], "Unexpected translation manifest")
            yield "CN", name, item.file_size, sha
        active = json.loads(archive.read("MBAACC_CN/active.json"))
        require(active["rev"] == LOCK["rev"], "Unexpected translation version")


def write_copy(src, dst, expected=None):
    dst.parent.mkdir(exist_ok=True, parents=True)
    expected = expected or digest(src)
    if not dst.exists() or digest(dst) != expected:
        with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as tmp:
            path = Path(tmp.name)
        try:
            shutil.copyfile(src, path)
            require(digest(path) == expected, f"Copy check failed for {src.name}")
            os.replace(path, dst)
        finally:
            path.unlink(missing_ok=True)
    return dst.stat().st_size, expected


def package(translation, assets):
    renderer = ROOT / "dist" / "renderer"
    data = ROOT / "dist" / "installer" / "Data"
    data.mkdir(exist_ok=True, parents=True)
    sources = {
        "d3d9.dll": renderer / "d3d9.dll",
        "MBAACC_HD/settings.ini": renderer / "MBAACC_HD" / "settings.ini",
    }
    if assets:
        require(assets.is_dir(), "--assets must be a folder")
        for key in ASSETS:
            path = child(assets, key)
            if path.is_file():
                sources["MBAACC_HD/" + key] = path
        require(len(sources) > 2, "No supported assets found in --assets")
    allowed = {*sources, LOCK["archive"]}
    for path in data.rglob("*"):
        if path.is_file():
            require(
                path.relative_to(data).as_posix() in allowed,
                f"Different payload already present in {data.parent}. Move that folder first.",
            )
    rows = [("STOCK", name, item["size"], item["sha256"]) for name, item in LOCK["stock"].items()]
    print("Checking external translation", LOCK["rev"], flush=True)
    cn = list(archive_rows(translation))
    rows.append(
        (
            "BUNDLE",
            LOCK["archive"],
            *write_copy(translation, child(data, LOCK["archive"]), LOCK["sha256"]),
        )
    )
    rows.extend(cn)
    for key, src in sources.items():
        print("Preparing", key, flush=True)
        if src.name in ASSETS:
            validate_asset(src)
        rows.append(("HD", key, *write_copy(src, child(data, key))))
    content = "".join(f"{category}\t{name}\t{size}\t{sha}\n" for category, name, size, sha in rows)
    (ROOT / "build" / "content.idx").write_bytes(content.encode("utf-8"))
    print(len(cn), "translation files and", len(sources), "renderer files indexed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--translation", type=Path, required=True, help="Upstream Steam ZIP, version 2.2"
    )
    parser.add_argument("--assets", type=Path, help="Optional folder with artwork.mbh and/or *.mbv")
    args = parser.parse_args()
    package(args.translation, args.assets)
