"""What the speech detector hears from her look, sway, nod, listening tilt and thinking pose: the real Mover, nothing from
the speaker. Prints Silero's view and the head's range per case (usage: stage_noise.py OUT.jsonl VOICE.pcm). VOICE.pcm: 16 kHz
int16 of a phrase of hers, from which the sway is computed. Needs the daemon, with the service asleep."""
import json
import math
import os
import sys
import threading
import time
import urllib.request

import numpy as np

sys.argv, argv = sys.argv[:1], sys.argv[1:]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_talk as lt  # noqa: E402
from motor_noise import Ear, longest  # noqa: E402

out, voice = open(argv[0], "a"), open(argv[1], "rb").read()
lt.GONE_LOOK_S = 2.0
mover = lt.Mover(0.5)
time.sleep(2.5)
ear = Ear()
time.sleep(1.0)
poses, on = [], True


def sample():
    while on:
        try:
            h = json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/state/full?with_head_pose=true&use_pose_matrix=false", timeout=1))["head_pose"]
            poses.append((math.degrees(h["yaw"]), math.degrees(h["pitch"]), math.degrees(h["roll"])))
        except OSError:
            pass
        time.sleep(0.05)


threading.Thread(target=sample, daemon=True).start()


def case(name, run):
    poses.clear()
    rows = ear.window(run)
    p, a = np.array([r[0] for r in rows]), np.array(poses)
    rec = {"name": name, "s": round(len(rows) * 0.02, 1), "rms_dbfs": round(10 * np.log10(np.mean([r[2] for r in rows]) + 1e-12), 1),
           "p_max": round(float(p.max()), 2), "frames_05": round(float((p >= 0.5).mean()), 3), "run_05_ms": longest(p >= 0.5),
           "run_barge_ms": longest([r[1] for r in rows]), "yaw": [round(float(a[:, 0].min()), 1), round(float(a[:, 0].max()), 1)],
           "pitch": [round(float(a[:, 1].min()), 1), round(float(a[:, 1].max()), 1)],
           "roll": [round(float(a[:, 2].min()), 1), round(float(a[:, 2].max()), 1)]}
    print(json.dumps(rec), flush=True)
    out.write(json.dumps(rec) + "\n")
    out.flush()


def sway():
    t0, step = time.monotonic(), 16000 * 2 // 2  # half a second of audio at a time, like the server's deltas
    for i in range(0, len(voice) - step, step):
        mover.speak(voice[i:i + step], t0 + i / (2 * 16000))
        time.sleep(0.5)


def nods():
    for _ in range(5):
        mover.nod_t = time.monotonic()
        time.sleep(2.0)


def tilts():
    for v in (True, False, True, False):
        mover.listening = v
        time.sleep(2.5)


def think():
    for v in (True, False, True, False):
        mover.thinking = v
        time.sleep(2.5)


def look():
    for g in ((8, 0), (-8, 3), (0, -3), (8, 3), (-8, 0), (0, 0)):
        mover.goal = mover._limit(*g)
        time.sleep(1.8)


def worst():
    """The real combinations at each corner: she either listens or speaks, and the nod and thinking pose come in between."""
    for corner in ((10, 6), (10, -8), (-10, 6), (-10, -8)):
        mover.goal = mover._limit(*corner)
        time.sleep(3.0)
        sway()
        mover.listening = True
        time.sleep(3.0)
        mover.listening, mover.thinking, mover.nod_t = False, True, time.monotonic()
        time.sleep(3.0)
        mover.thinking = False
    mover.goal = (0.0, 0.0)
    time.sleep(2.0)


for _ in range(2):
    case("still_breath", lambda: time.sleep(10))
    case("look", look)
    case("sway", sway)
    case("nod", nods)
    case("tilt", tilts)
    case("think", think)
case("worst_limits", worst)
on = False
ear.on = False
ear.proc.terminate()
mover.close()
os._exit(0)
