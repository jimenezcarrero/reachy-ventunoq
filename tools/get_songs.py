"""Fetch the recordings of the character's dance songs and cut her clips, the excerpts her dances were made for.

The recordings stay out of the repository: each row of sounds/sounds.json with moment "dance" names its Wikimedia Commons
file, sha256, start and length, and the beats and steps in move_sounds.json fit that exact excerpt. Downloads go one at a
time, about 1 MB/s, with a pause between files (Commons answers 429 to anything quicker). The decoded sources are dropped
afterwards unless --keep. The record rounds start and gain, so a clip matches its sha256 only sometimes: on this board all came
within one sample of the originals, which is close enough for the beat maps.

usage: get_songs.py [--keep] [--only N ...]
"""

import argparse
import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import character  # noqa: E402

RATE = 24000
LONG_SONG_S, LONG_FADE_S, FADE_S = 30.0, 2.5, 0.6
AGENT = {"User-Agent": "reachy-ventunoq/1.0 (one-time fetch of public-domain music for an offline robot)"}
MUSIC = character.ROOT / "run/music"
CLIPS = character.DIR / "sounds"
PACE_S, PAUSE_S = 0.25, 30.0  # per 256 kB, and between files


def download(url, dest, sha256):
    if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == sha256:
        return
    for attempt in range(8):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=280) as r, open(dest, "wb") as out:
                while block := r.read(1 << 18):
                    out.write(block)
                    time.sleep(PACE_S)
            break
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            wait = max(int(e.headers.get("Retry-After") or 0), 60 * (attempt + 1))
            print(f"  Commons asks to wait {wait} s", flush=True)
            time.sleep(wait)
    else:
        sys.exit(f"gave up on {url}")
    if hashlib.sha256(dest.read_bytes()).hexdigest() != sha256:
        dest.unlink()
        sys.exit(f"wrong hash for {url}")


def decode(source, wav):
    subprocess.run(["gst-launch-1.0", "-q", "filesrc", f"location={source}", "!", "decodebin", "!", "audioconvert", "!", "audioresample",
                    "!", f"audio/x-raw,format=S16LE,rate={RATE},channels=1", "!", "wavenc", "!", "filesink", f"location={wav}"],
                   check=True, timeout=300)


def cut(wav, start, seconds):
    with wave.open(str(wav)) as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1
        w.setpos(int(start * RATE))
        return np.frombuffer(w.readframes(int(seconds * RATE)), np.int16).astype(np.float32) / 32768


def finished(y, gain_db, seconds):
    """The same fades as tools/dance_cut.py, and the gain on record."""
    fade_in, fade_out = int(0.015 * RATE), int((LONG_FADE_S if seconds > LONG_SONG_S else FADE_S) * RATE)
    y = y.copy()
    y[:fade_in] *= np.linspace(0, 1, fade_in)
    y[-fade_out:] *= np.cos(np.linspace(0, np.pi / 2, fade_out)) ** 2
    return y * 10 ** (gain_db / 20)


def ready(clip, seconds):
    """The clip of this length is already here. Not by hash: a re-run must not fetch every recording again."""
    if not clip.exists():
        return False
    with wave.open(str(clip)) as w:
        return abs(w.getnframes() / RATE - seconds) < 0.05


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--keep", action="store_true")
    p.add_argument("--only", nargs="*", type=int)
    a = p.parse_args()
    MUSIC.mkdir(parents=True, exist_ok=True)
    rows = [r for r in json.loads((CLIPS / "sounds.json").read_text()) if r["moment"] == "dance"]
    for row in rows:
        number = int(row["file"].split("_")[-1].split(".")[0])
        out = CLIPS / row["file"]
        if (a.only and number not in a.only) or ready(out, row["seconds"]):
            continue
        url = "https://" + row["origin"].split(" https://", 1)[1]
        print(f"song {number}: {row['origin'].split(' https://')[0][5:]}", flush=True)
        source, wav = MUSIC / f"{number}.src", MUSIC / f"{number}.wav"
        if not wav.exists():
            download(url, source, row["source_sha256"])
            decode(source, wav)
            source.unlink()
            time.sleep(PAUSE_S)
        y = finished(cut(wav, row["start_s"], row["seconds"]), row["gain_db"], row["seconds"])
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
        same = hashlib.sha256(out.read_bytes()).hexdigest() == row["sha256"]
        print(f"  {row['seconds']} s, {row['license']}" + ("" if same else " (a sample or so from the record: its start and gain are rounded)"), flush=True)
        if not a.keep:
            wav.unlink()
    print("songs ready", flush=True)


if __name__ == "__main__":
    main()
