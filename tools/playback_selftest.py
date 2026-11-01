"""Check that live_talk.Player really reaches the robot speaker, without a listener: stream a 16 kHz mono WAV through
the player in 20 ms chunks (as the backend delivers reply audio) while recording the speaker sink's monitor, then
report the monitor level. Levels only; nothing is saved. The sound plays on the robot.

usage: playback_selftest.py WAV16K
"""

import json
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live_talk  # noqa: E402  (sets AUDIO_MATCH, provides Player and node)


def main():
    with wave.open(sys.argv[1]) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2
        pcm = w.readframes(w.getnframes())
    seconds = len(pcm) / 32000
    sink = live_talk.node("alsa_output")
    monitor = subprocess.Popen(["gst-launch-1.0", "-q", "pulsesrc", f"device={sink}.monitor", "!", "audioconvert",
                                "!", "audioresample", "!", "audio/x-raw,format=S16LE,rate=16000,channels=1", "!",
                                "fdsink", "fd=1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    player = live_talk.Player(sink)
    t0 = time.monotonic()
    for i in range(0, len(pcm), 640):
        player.write(pcm[i:i + 640])
    player.finish()
    time.sleep(seconds + 1.5)
    monitor.kill()
    captured = np.frombuffer(monitor.stdout.read(), np.int16).astype(np.float32) / 32768
    frames = captured[: len(captured) // 1600 * 1600].reshape(-1, 1600)  # 100 ms
    rms = 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-9) if len(frames) else np.array([-200.0])
    print(json.dumps({"clip_s": round(seconds, 2), "monitor_s": round(len(captured) / 16000, 2),
                      "monitor_rms_max_dbfs": round(float(rms.max()), 1),
                      "frames_above_-40dbfs": int((rms > -40).sum()), "wall_s": round(time.monotonic() - t0, 2)}))


if __name__ == "__main__":
    main()
