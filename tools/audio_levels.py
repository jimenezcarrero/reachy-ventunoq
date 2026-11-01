"""Robot speaker/mic level check through PipeWire defaults (Reachy Mini Audio). Levels only: no audio is saved.

Records the default source at 16 kHz mono while optionally playing a WAV on the default sink, and prints
RMS/peak dBFS per 100 ms window summarised as JSON (noise floor before playback, during playback, after).

usage: audio_levels.py SECONDS [PLAY_WAV] [PLAY_DELAY_S]
Devices: PipeWire defaults, or the first node whose name contains $AUDIO_MATCH (e.g. Reachy_Mini_Audio).
Node names carry device serials: they are resolved here and never printed.
"""

import json
import subprocess
import sys
import time

import os
import re

import numpy as np

RATE = 16000


def node(kind):
    """'alsa_input'/'alsa_output' node name matching $AUDIO_MATCH, or None for the default."""
    match = os.environ.get("AUDIO_MATCH")
    if not match:
        return None
    ids = re.findall(r"(\d+)\. ", subprocess.run(["wpctl", "status"], capture_output=True, text=True).stdout)
    for i in ids:
        info = subprocess.run(["wpctl", "inspect", i], capture_output=True, text=True).stdout
        m = re.search(r'node\.name = "([^"]+)"', info)
        if m and m.group(1).startswith(kind) and match in m.group(1):
            return m.group(1)
    raise SystemExit(f"no {kind} node matching {match}")


def dbfs(x):
    return round(20 * np.log10(max(float(x), 1e-9)), 1)


def main():
    secs = float(sys.argv[1])
    wav = sys.argv[2] if len(sys.argv) > 2 else None
    delay = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    src, sink = node("alsa_input"), node("alsa_output")
    rec = subprocess.Popen(
        ["gst-launch-1.0", "-q", "pulsesrc", *([f"device={src}"] if src else []), "!", "audioconvert", "!", "audioresample", "!",
         f"audio/x-raw,format=S16LE,rate={RATE},channels=1", "!", "fdsink", "fd=1"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    t0 = time.monotonic()
    play, t_play0, t_play1 = None, None, None
    win = RATE // 10
    rows = []  # (t, rms, peak)
    vad = vad_rows = None
    if os.environ.get("VAD"):  # the conversation app's own Silero VAD (pinned, cached), barge-in mode during playback
        from reachy_mini_conversation_app.audio.local_vad import SileroVAD
        vad, vad_rows = SileroVAD(), []  # (t, max speech probability, barge_in_candidate, speaking)
    buf = b""
    while time.monotonic() - t0 < secs:
        if wav and play is None and time.monotonic() - t0 >= delay:
            play = subprocess.Popen(["gst-launch-1.0", "-q", "filesrc", f"location={wav}", "!", "wavparse", "!",
                                     "audioconvert", "!", "audioresample", "!", "pulsesink", *([f"device={sink}"] if sink else [])],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            t_play0 = time.monotonic() - t0
        if play is not None and t_play1 is None and play.poll() is not None:
            t_play1 = time.monotonic() - t0
        buf += rec.stdout.read(win * 2)
        while len(buf) >= win * 2:
            x = np.frombuffer(buf[: win * 2], dtype=np.int16).astype(np.float32) / 32768
            buf = buf[win * 2:]
            rows.append((time.monotonic() - t0, np.sqrt(np.mean(x * x)), np.max(np.abs(x))))
            if vad is not None:
                playing = play is not None and play.poll() is None
                i16 = (x * 32768).astype(np.int16)
                pmax, cand, speaking = 0.0, False, False
                for k in range(0, len(i16), SileroVAD.CHUNK_SAMPLES):
                    speaking = vad.process(i16[k:k + SileroVAD.CHUNK_SAMPLES], RATE, detect_barge_in=playing)
                    pmax, cand = max(pmax, vad.speech_probability), cand or vad.barge_in_candidate
                vad_rows.append((rows[-1][0], pmax, cand, speaking))
    rec.terminate()
    if play is not None and play.poll() is None:
        play.wait(10)
        t_play1 = time.monotonic() - t0

    def summary(sel):
        if not sel:
            return None
        r = np.array([s[1] for s in sel])
        p = np.array([s[2] for s in sel])
        return {"n": len(sel), "rms_median_dbfs": dbfs(np.median(r)), "rms_p90_dbfs": dbfs(np.percentile(r, 90)),
                "peak_max_dbfs": dbfs(p.max())}

    out = {"wall": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "devices": os.environ.get("AUDIO_MATCH", "default"),
           "seconds": secs, "play": bool(wav),
           "play_start_s": round(t_play0, 2) if t_play0 else None, "play_end_s": round(t_play1, 2) if t_play1 else None}
    if wav and t_play0 is not None:
        end = t_play1 or secs
        out["before"] = summary([s for s in rows if s[0] < t_play0])
        out["during"] = summary([s for s in rows if t_play0 + 0.3 < s[0] < end])
        out["after"] = summary([s for s in rows if s[0] > end + 0.3])
    else:
        out["all"] = summary(rows)
    if os.environ.get("LEVELS_SERIES"):  # per-window RMS dBFS (levels only)
        out["series"] = [[round(t, 1), dbfs(r)] for t, r, _ in rows]
    if vad_rows:
        out["vad"] = [[round(t, 1), round(p, 2), int(c), int(sp)] for t, p, c, sp in vad_rows]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
