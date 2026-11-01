"""Does the speech detector hear her own motors? Plays each move she can make, with the mic open and nothing from the
speaker, and reports what Silero made of it: level, frames over 0.5, and the longest run over 0.5 and over the barge-in
threshold. Nothing is written but the counts (usage: motor_noise.py OUT.jsonl [REPEATS]). Needs a running daemon and the
service asleep (backend/sleep.sh sleep); never run it with live_talk on the robot.
"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("AUDIO_MATCH", "Reachy_Mini_Audio")
from audio_levels import node  # noqa: E402
from reachy_mini_conversation_app.audio.local_vad import SileroVAD  # noqa: E402

RATE, FRAME = 16000, 640
stage = json.loads((HERE.parent / "stage.json").read_text())


class Ear:
    def __init__(self):
        self.proc = subprocess.Popen(["gst-launch-1.0", "-q", "pulsesrc", f"device={node('alsa_input')}", "!", "audioconvert",
                                      "!", "audioresample", "!", f"audio/x-raw,format=S16LE,rate={RATE},channels=1", "!",
                                      "fdsink", "fd=1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.vad, self.rows, self.on = SileroVAD(), [], True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while self.on:
            d = self.proc.stdout.read(FRAME)
            if not d:
                return
            x = np.frombuffer(d, np.int16)
            self.vad.process(x, RATE, detect_barge_in=True)
            self.rows.append((self.vad.speech_probability, bool(self.vad.barge_in_candidate),
                              float(np.mean((x / 32768.0) ** 2))))

    def window(self, f):
        self.rows = []
        f()
        return self.rows


def longest(flags):
    best = n = 0
    for f in flags:
        n = n + 1 if f else 0
        best = max(best, n)
    return best * FRAME // (2 * RATE // 1000)


def main():
    from move_sound_trial import NEUTRAL, Scaled, build
    from reachy_mini import ReachyMini
    from reachy_mini.motion.recorded_move import RecordedMoves

    out, repeats = open(sys.argv[1], "a"), int(sys.argv[2]) if len(sys.argv) > 2 else 2
    emotions = RecordedMoves("pollen-robotics/reachy-mini-emotions-library")
    mini = ReachyMini(host="localhost", connection_mode="localhost_only", media_backend="no_media")
    mini.enable_motors()
    mini.goto_target(NEUTRAL, antennas=[0.0, 0.0], duration=1.5, body_yaw=0.0)
    time.sleep(1.0)
    ear = Ear()
    time.sleep(1.0)

    def report(name, rows):
        p = np.array([r[0] for r in rows])
        rec = {"name": name, "s": round(len(rows) * 0.02, 1), "rms_dbfs": round(10 * np.log10(np.mean([r[2] for r in rows]) + 1e-12), 1),
               "p_max": round(float(p.max()), 2), "frames_05": round(float((p >= 0.5).mean()), 3),
               "run_05_ms": longest(p >= 0.5), "run_barge_ms": longest([r[1] for r in rows])}
        print(json.dumps(rec), flush=True)
        out.write(json.dumps(rec) + "\n")
        out.flush()

    report("still", ear.window(lambda: time.sleep(15)))
    names = ["cheerful1", "enthusiastic1", "inquiring1", "proud1", "yes1", "understanding1", "amazed1", "laughing1",
             "welcoming1", "welcoming2", "come1", "inquiring2", "inquiring3", "surprised1", "enthusiastic2", "electric1"]
    names += [i for items in stage["moments"].values() for i in items]

    def play(name):
        move = build(name, emotions, 0.5, False)[0] if ":" in name else Scaled(emotions.get(name), 0.5, None)
        mini.play_move(move, initial_goto_duration=0.5, sound=False)
        mini.goto_target(NEUTRAL, antennas=[0.0, 0.0], duration=0.8, body_yaw=0.0)

    for _ in range(repeats):
        for name in names:
            report(name, ear.window(lambda: play(name)))
            time.sleep(1.0)
    report("still", ear.window(lambda: time.sleep(10)))
    ear.on = False
    ear.proc.terminate()
    mini.goto_target(NEUTRAL, antennas=[0.0, 0.0], duration=1.0, body_yaw=0.0)
    os._exit(0)


if __name__ == "__main__":
    main()
