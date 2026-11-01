"""Cut, fade and level-match the move sound candidates into characters/<name>/sounds/<set>/<moment>_<n>.wav.

Inputs are WAVs already decoded to 24 kHz mono int16 (GStreamer decodebin; no ffmpeg on the board) listed in a JSON
plan: [{"set", "moment", "src", "orig", "origin", "license", "start_s", "max_s"}] (orig = the file as
downloaded, hashed for the record). Each clip keeps its loudest part of up to
max_s seconds from start_s, gets 15 ms / 120 ms fades, and is scaled to TARGET_RMS_DB with the peak capped at
PEAK_DB, so robot and Halloween sets compare at the same loudness (the voice runs at about -14.6 dBFS RMS).
Writes sounds.json next to the clips: origin, license, source and output sha256, timings.

usage: sfx_prepare.py PLAN_JSON OUT_DIR
"""

import hashlib
import json
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 24000
TARGET_RMS_DB = -18.0
PEAK_DB = -1.0


def read(path):
    with wave.open(str(path)) as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2, path
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


def active(x, threshold_db=-40.0):
    env = np.convolve(np.abs(x), np.ones(480) / 480, "same")
    idx = np.where(env > 10 ** (threshold_db / 20))[0]
    return (idx[0], idx[-1] + 1) if len(idx) else (0, len(x))


def prepare(x, start_s, max_s):
    x = x[int(start_s * RATE):]
    a, b = active(x)
    x = x[a:min(b, a + int(max_s * RATE))]
    fade_in, fade_out = int(0.015 * RATE), min(int(0.12 * RATE), len(x) // 3)
    x = x.copy()
    x[:fade_in] *= np.linspace(0, 1, fade_in)
    x[len(x) - fade_out:] *= np.linspace(1, 0, fade_out)
    rms = np.sqrt(np.mean(x ** 2)) + 1e-9
    gain = min(10 ** (TARGET_RMS_DB / 20) / rms, 10 ** (PEAK_DB / 20) / (np.max(np.abs(x)) + 1e-9))
    return x * gain, gain


def main():
    plan, out = json.load(open(sys.argv[1])), Path(sys.argv[2])
    records, counts = [], {}
    for item in plan:
        key = (item["set"], item["moment"])
        counts[key] = counts.get(key, 0) + 1
        y, gain = prepare(read(item["src"]), item.get("start_s", 0.0), item.get("max_s", 3.0))
        dst = out / item["set"] / f'{item["moment"]}_{counts[key]}.wav'
        dst.parent.mkdir(parents=True, exist_ok=True)
        pcm = (np.clip(y, -1, 1) * 32767).astype(np.int16)
        with wave.open(str(dst), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(pcm.tobytes())
        rms_db = 20 * np.log10(np.sqrt(np.mean(y ** 2)) + 1e-9)
        records.append({"file": str(dst.relative_to(out)), "set": item["set"], "moment": item["moment"],
                        "origin": item["origin"], "license": item["license"], "start_s": item.get("start_s", 0.0),
                        "seconds": round(len(y) / RATE, 2), "rms_db": round(float(rms_db), 1),
                        "gain_db": round(float(20 * np.log10(gain)), 1),
                        "source_sha256": hashlib.sha256(Path(item["orig"]).read_bytes()).hexdigest(),
                        "sha256": hashlib.sha256(dst.read_bytes()).hexdigest()})
        print(json.dumps(records[-1]), flush=True)
    (out / "sounds.json").write_text(json.dumps(records, indent=1))


if __name__ == "__main__":
    main()
