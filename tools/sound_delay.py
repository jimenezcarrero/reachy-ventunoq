"""How long after carol_clock.Sound.play() starts a WAV its sound reaches the robot's speaker (stage.json sync.audio_out_s).

Plays a test file (silence, then a sharp click CLICK_AT s in) through the carols' own player, while reading the speaker
sink's monitor in 10 ms pieces, each stamped with the monotonic clock when it arrives; the click's first sample on the
monitor, against play() time + CLICK_AT, is the delay. The monitor reader's own buffering (about one piece) makes this a
slight overestimate. Prints the delays and their median; nothing is saved. The clicks play on the robot.

usage: .venv/bin/python tools/sound_delay.py [--n 7] [--gain 0.5]
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("CHARACTER", "christmas")
os.environ.setdefault("AUDIO_MATCH", "Reachy_Mini_Audio")
from audio_levels import node  # noqa: E402
from carol_clock import RUN, Sound  # noqa: E402

RATE, CLICK_AT, PIECE = 24000, 0.5, 160  # monitor read at 16 kHz in 10 ms pieces


def click_wav():
    p = RUN / "click.wav"
    x = np.zeros(int(RATE * (CLICK_AT + 0.5)), np.float32)
    i = int(RATE * CLICK_AT)
    x[i:i + 48] = np.hanning(48) * 0.9  # a 2 ms click
    p.parent.mkdir(exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((x * 32767).astype(np.int16).tobytes())
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=7)
    ap.add_argument("--gain", type=float, default=0.5)
    a = ap.parse_args()
    wav, sink, sound = click_wav(), node("alsa_output"), Sound()
    mon = subprocess.Popen(["gst-launch-1.0", "-q", "pulsesrc", f"device={sink}.monitor", "latency-time=10000",
                            "buffer-time=20000", "!", "audioconvert", "!", "audioresample", "!",
                            "audio/x-raw,format=S16LE,rate=16000,channels=1", "!", "fdsink", "fd=1", "sync=false"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    pieces = []  # (arrival monotonic, samples)

    def reader():
        while True:
            b = mon.stdout.read(PIECE * 2)
            if not b:
                return
            pieces.append((time.monotonic(), np.frombuffer(b, np.int16)))

    threading.Thread(target=reader, daemon=True).start()
    time.sleep(1.0)
    delays = []
    try:
        for _ in range(a.n):
            start = len(pieces)
            proc, t0 = sound.play(wav, a.gain)
            time.sleep(CLICK_AT + 0.8)
            sound.stop(proc)
            for arrival, s in pieces[start:]:
                hit = np.nonzero(np.abs(s) > 3000)[0]
                if len(hit):
                    t_sample = arrival - (len(s) - hit[0]) / 16000  # the piece ends when it arrives
                    delays.append(round(t_sample - (t0 + CLICK_AT), 3))
                    break
            time.sleep(0.4)
    finally:
        mon.kill()
    print(json.dumps({"delays_s": delays, "median_s": round(float(np.median(delays)), 3) if delays else None,
                      "found": f"{len(delays)} of {a.n}"}))


if __name__ == "__main__":
    main()
