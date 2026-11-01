#!/usr/bin/env python3
"""Models, voices and the NPU build of llama.cpp, each pinned by URL and sha256 (install/assets.json).

A file already in place with the right hash is left alone, so this can be run again after a cut download. curl resumes.
LIMIT_RATE caps the speed (default 5M): this board once froze during downloads, the cause was never proved, and slow ones were
always fine. ASSET_CACHE=DIR takes files from DIR/<dest> instead of the network, for a board that already has them.

usage: fetch_assets.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT = os.environ.get("LIMIT_RATE", "5M")
CACHE = os.environ.get("ASSET_CACHE")


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 22):
            h.update(block)
    return h.hexdigest()


def fetch(item):
    dest = ROOT / item["dest"]
    if dest.exists() and dest.stat().st_size == item["size"] and digest(dest) == item["sha256"]:
        print("ok     ", item["dest"], flush=True)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if CACHE and (Path(CACHE) / item["dest"]).exists():
        dest.unlink(missing_ok=True)
        os.symlink((Path(CACHE) / item["dest"]).resolve(), dest)
        print("cache  ", item["dest"], flush=True)
    else:
        print(f"fetch   {item['dest']} ({item['size'] / 1e6:.1f} MB)", flush=True)
        part = dest.with_name(dest.name + ".part")
        subprocess.run(["curl", "-fL", "--retry", "5", "-C", "-", "--limit-rate", LIMIT, "-o", str(part), item["url"]], check=True)
        part.rename(dest)
    if digest(dest) != item["sha256"]:
        dest.unlink()
        sys.exit(f"wrong hash, removed: {item['dest']}")


def main():
    items = json.loads((ROOT / "install/assets.json").read_text())
    need = sum(i["size"] for i in items if not (ROOT / i["dest"]).exists())
    free = shutil.disk_usage(ROOT).free
    print(f"to fetch {need / 1e9:.2f} GB, free {free / 1e9:.2f} GB", flush=True)
    if not CACHE and free < need + 1.5e9:
        sys.exit("not enough disk: keep 1.5 GB free after the download")
    for item in items:
        fetch(item)
        if item.get("unpack"):
            with tarfile.open(ROOT / item["dest"]) as t:
                t.extractall(ROOT / item["unpack"], filter="tar")
    # the package dlopens libcdsprpc.so; the board only has .so.1. Without this link HTP0 does not show up
    link = ROOT / "vendor/rpclib/libcdsprpc.so"
    link.parent.mkdir(exist_ok=True)
    if not link.is_symlink():
        link.symlink_to("/lib/aarch64-linux-gnu/libcdsprpc.so.1")
    print("assets ready", flush=True)


if __name__ == "__main__":
    main()
