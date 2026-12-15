"""Fetch the Christmas dance pack (Hugging Face dataset andito/reachy-mini-christmas-dances) for characters/christmas.

The pack declares no licence, so its files never go into this repository: characters/christmas/carols.json pins the
revision and the sha256 of each motion (.json) and sound (.wav) file, and this script downloads them into
characters/christmas/carols/ (git-ignored) and checks every hash. Runs once at install time; the robot plays from disk.
--record writes carols.json from the dataset's file list at REVISION (for a maintainer moving to a new revision).

usage: get_carols.py [--record]
"""

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

REPO = "andito/reachy-mini-christmas-dances"
REVISION = "8e17ab4462a43f6e8d180fd43553490b17724fcb"
HERE = Path(__file__).resolve().parents[1] / "characters/christmas"
PIN, DEST = HERE / "carols.json", HERE / "carols"


def get(url, timeout=120):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "reachy-ventunoq"}), timeout=timeout) as r:
        return r.read()


def record():
    tree = json.loads(get(f"https://huggingface.co/api/datasets/{REPO}/tree/{REVISION}"))
    files = {f["path"]: f["lfs"]["oid"] if "lfs" in f else None for f in tree if f["type"] == "file"}
    ids = sorted(p[:-5] for p in files if p.endswith(".json") and p[:-5] + ".wav" in files)
    for i in ids:
        if files[f"{i}.json"] is None:  # small files are stored in git, not LFS: hash the download
            files[f"{i}.json"] = hashlib.sha256(get(f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/{i}.json")).hexdigest()
    meta = {i: json.loads(get(f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/{i}.json")) for i in ids}
    PIN.write_text(json.dumps({"_note": "Pinned by tools/get_carols.py --record. The pack declares no licence: fetched at install, never committed.",
                               "repo": REPO, "revision": REVISION,
                               "files": {f"{i}.{ext}": files[f"{i}.{ext}"] for i in ids for ext in ("json", "wav")},
                               "carols": {i: meta[i].get("title", i) for i in ids if meta[i].get("kind", "carol") == "carol"}},
                              indent=1, ensure_ascii=False) + "\n")
    print(f"recorded {len(ids)} dances")


def fetch():
    pin = json.loads(PIN.read_text())
    DEST.mkdir(exist_ok=True)
    got = 0
    for name, sha in pin["files"].items():
        out = DEST / name
        if out.exists() and hashlib.sha256(out.read_bytes()).hexdigest() == sha:
            continue
        data = get(f"https://huggingface.co/datasets/{pin['repo']}/resolve/{pin['revision']}/{name}")
        if hashlib.sha256(data).hexdigest() != sha:
            raise SystemExit(f"{name}: sha256 does not match carols.json")
        out.parent.mkdir(parents=True, exist_ok=True)  # the pack's score file lives in source/carols/
        part = out.with_suffix(out.suffix + ".part")
        part.write_bytes(data)
        part.replace(out)
        got += 1
    print(json.dumps({"files": len(pin["files"]), "downloaded": got, "dir": str(DEST.relative_to(HERE.parents[1]))}))


if __name__ == "__main__":
    record() if sys.argv[1:] == ["--record"] else fetch()
