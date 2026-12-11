"""The Christmas tree's ears: listens for the words that start or stop a carol, and nothing else.

Robot mic (PipeWire, 16 kHz mono) -> Silero VAD -> each short utterance (up to MAX_S) -> Whisper base: language token,
then its first words, stopped as soon as they match stage.json "words". Prints one JSON line per word caught:
{"word": "sing"} or {"word": "stop"}. Audio and text live in memory for one utterance and are never written, sent
or logged; stderr gets counts only. Runs in .venv-s2s (torch, transformers), started by tools/carol_clock.py in the
daytime only; at night it is not running and the mic is closed.

usage: carol_ears.py [--device NODE] [--threads 3] [--file test.wav]   (--file: 16 kHz mono int16, for tests)
"""

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tools"))
os.environ.setdefault("AUDIO_MATCH", "Reachy_Mini_Audio")
from lid import LANGS, LanguageId  # noqa: E402
import character  # noqa: E402

RATE, CHUNK = 16000, 512  # Silero's window at 16 kHz: 32 ms
START_P, END_P = 0.5, 0.35
START_CHUNKS = 3  # ~100 ms of speech opens an utterance
END_S, MAX_S, PREROLL_S = 0.45, 4.0, 0.3  # commands are short: 4 s is plenty
PAD = RATE // 2  # silence around each utterance for Whisper


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", help="PipeWire source node (default: the robot's)")
    ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--file", help="read this 16 kHz mono int16 WAV instead of the mic (tests)")
    a = ap.parse_args()
    stage = json.loads((character.DIR / "stage.json").read_text())
    words = {k: re.compile(v, re.IGNORECASE) for k, v in stage["words"].items()}
    either = re.compile("|".join(f"(?:{w.pattern})" for w in words.values()), re.IGNORECASE)

    torch.set_num_threads(a.threads)
    hub = sorted(glob.glob(os.path.expanduser("~/.cache/torch/hub/snakers4_silero-vad*")))[0]
    vad, _ = torch.hub.load(hub, "silero_vad", source="local", onnx=False, trust_repo=True)
    lid = LanguageId(str(ROOT / "models/whisper-base"), threads=a.threads, window_s=5)

    if a.file:
        mic = subprocess.Popen(["gst-launch-1.0", "-q", "filesrc", f"location={a.file}", "!", "wavparse", "!", "audioconvert", "!",
                                "audioresample", "!", f"audio/x-raw,format=S16LE,rate={RATE},channels=1", "!", "fdsink", "fd=1"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    else:
        if a.device is None:
            from audio_levels import node
            a.device = node("alsa_input")
        mic = subprocess.Popen(["gst-launch-1.0", "-q", "pulsesrc", *([f"device={a.device}"] if a.device else []), "!",
                                "audioconvert", "!", "audioresample", "!", f"audio/x-raw,format=S16LE,rate={RATE},channels=1",
                                "!", "fdsink", "fd=1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    print(json.dumps({"ears": "listening"}), file=sys.stderr, flush=True)
    pre, buf, speech, quiet, heard, caught = [], [], 0, 0.0, 0, 0
    keep = int(PREROLL_S * RATE / CHUNK)
    def judge(audio):
        """The word in one utterance, or None. Its audio and text are dropped when this returns."""
        pad = np.zeros(PAD, np.float32)  # Whisper hears a tight cut worse: "Stop!" came out "Stub" (synthetic test)
        audio = np.concatenate([pad, audio, pad])
        probs, enc = lid.language(audio)
        text = lid.words(enc, max(LANGS, key=probs.get), stop=either)
        return next((name for name, w in words.items() if w.search(text)), None)

    while True:
        raw = mic.stdout.read(CHUNK * 2)
        if len(raw) < CHUNK * 2:
            if buf:  # the input ended mid-utterance (a test file): judge what was heard
                word = judge(np.concatenate(buf))
                if word:
                    caught += 1
                    print(json.dumps({"word": word, "t": time.strftime("%H:%M:%S")}), flush=True)
            print(json.dumps({"ears": "mic_closed", "utterances": heard, "words": caught}), file=sys.stderr, flush=True)
            return 3
        x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
        p = float(vad(torch.from_numpy(x), RATE))
        if not buf:
            pre = (pre + [x])[-keep:]
            speech = speech + 1 if p >= START_P else 0
            if speech >= START_CHUNKS:
                buf, quiet = list(pre), 0.0
            continue
        buf.append(x)
        quiet = quiet + CHUNK / RATE if p < END_P else 0.0
        if quiet < END_S and len(buf) * CHUNK / RATE < MAX_S:
            continue
        audio, buf, pre, speech = np.concatenate(buf), [], [], 0
        vad.reset_states()
        heard += 1
        word = judge(audio)
        del audio  # nothing of the utterance outlives this turn
        if word:
            caught += 1
            print(json.dumps({"word": word, "t": time.strftime("%H:%M:%S")}), flush=True)


if __name__ == "__main__":
    sys.exit(main())
