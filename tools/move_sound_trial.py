"""Play the move + sound pairs of move_sounds.json on the robot, for the owner to watch and listen.

ITEM is MOMENT (all six of it), MOMENT:R1..R3 / MOMENT:H1..H3, or "all". Robot items play the Pollen emotion with
its own chirp; Halloween items play the paired motion(s) with the character's clip as the move's sound, so the
script starts the sound on the robot speaker (pw-play of a WAV -> the PipeWire node matching $AUDIO_MATCH, default
Reachy_Mini_Audio; robot .ogg chirps are decoded to WAV once with GStreamer) at the first motion frame. Player
errors are reported without device names: the node name contains the audio board's serial number. The SDK's own media path is not used: the daemon's media server needs
the GStreamer webrtc plugin, missing on this board (docs/lab-notebook/m5-robot.md). --scale shrinks every motion around the neutral pose (head
rotation and offset, antennas, body yaw): start at 0.5 for the first run inside the costume. Before and after
each item the robot goes back to neutral. Needs a running daemon (localhost). Logs metadata to stdout (JSONL).

usage: move_sound_trial.py [--scale 0.5] [--pause 2] [--no-sound] ITEM [ITEM ...]
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from reachy_mini import ReachyMini
from reachy_mini.motion.move import Move
from reachy_mini.motion.recorded_move import RecordedMoves
from reachy_mini.utils import create_head_pose
from reachy_mini.utils.rotation import Rotation as R  # the SDK's own scipy-compatible subset
from reachy_mini_dances_library.collection.dance import AVAILABLE_MOVES
from reachy_mini_dances_library.dance_move import DanceMove

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("AUDIO_MATCH", "Reachy_Mini_Audio")
from audio_levels import node  # noqa: E402  (resolves the robot speaker without printing its serial-bearing name)
import character  # noqa: E402

PAIRS = json.loads((character.DIR / "move_sounds.json").read_text())
SOUNDS = character.DIR / "sounds"
NEUTRAL = np.eye(4)


class Scaled(Move):
    """A move scaled around the neutral pose, with an optional sound replacing the original."""

    def __init__(self, inner, scale, sound_path):
        self.inner, self.scale, self._sound = inner, scale, sound_path

    @property
    def duration(self):
        return self.inner.duration

    @property
    def sound_path(self):
        return self._sound

    def evaluate(self, t):
        head, antennas, yaw = self.inner.evaluate(t)
        if head is not None:
            pose = np.eye(4)
            pose[:3, :3] = R.from_rotvec(R.from_matrix(head[:3, :3]).as_rotvec() * self.scale).as_matrix()
            pose[:3, 3] = head[:3, 3] * self.scale
            head = pose
        if antennas is not None:
            antennas = np.asarray(antennas, dtype=float) * self.scale
        if yaw is not None:
            yaw = yaw * self.scale
        return head, antennas, yaw


class Sequence(Move):
    """Moves played one after the other."""

    def __init__(self, moves):
        self.moves = moves

    @property
    def duration(self):
        return sum(m.duration for m in self.moves)

    def evaluate(self, t):
        for m in self.moves:
            if t < m.duration:
                return m.evaluate(t)
            t -= m.duration
        last = self.moves[-1]
        return last.evaluate(last.duration - 1e-3)


class Peek(Move):
    """Creaky-door move: head bowed, rises slowly and looks out left then right, back to neutral (small angles)."""

    KEYS = [(0.0, 12, 0), (0.6, 12, 0), (2.0, -4, 12), (2.8, -4, -12), (3.5, 0, 0)]  # (t, pitch deg, yaw deg)

    @property
    def duration(self):
        return self.KEYS[-1][0]

    def evaluate(self, t):
        ts = [k[0] for k in self.KEYS]
        pitch = np.interp(t, ts, [k[1] for k in self.KEYS])
        yaw = np.interp(t, ts, [k[2] for k in self.KEYS])
        return create_head_pose(0, 0, 0, 0, pitch, yaw, degrees=True), np.zeros(2), 0.0


WAV_CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "pumpkin-sounds"


def as_wav(path):
    """WAV for pw-play: our clips as they are, emotion .ogg sidecars decoded once into WAV_CACHE."""
    path = Path(path)
    if path.suffix == ".wav":
        return path
    out = WAV_CACHE / (path.stem + ".wav")
    if not out.exists():
        WAV_CACHE.mkdir(parents=True, exist_ok=True)
        subprocess.run(["gst-launch-1.0", "-q", "filesrc", f"location={path}", "!", "decodebin", "!", "audioconvert",
                        "!", "audioresample", "!", "wavenc", "!", "filesink", f"location={out}"],
                       check=True, timeout=30, capture_output=True)
    return out


def finish(player, timeout):
    """Wait for the player; stop it if it hangs. Returns a status string, never the command line."""
    try:
        return f"exit {player.wait(timeout=timeout)}"
    except subprocess.TimeoutExpired:
        player.kill()
        player.wait()
        return "player hung (stopped)"


def motion(name, emotions):
    if name == "peek":
        return Peek()
    if name in emotions.moves:
        return emotions.get(name)
    if name in AVAILABLE_MOVES:
        return DanceMove(name)
    raise KeyError(name)


def build(item, emotions, scale, with_sound):
    moment, code = item.split(":")
    kind = "robot" if code[0] == "R" else "halloween"
    pair = PAIRS[kind][moment][int(code[1:]) - 1]
    parts = [motion(n, emotions) for n in pair["motion"]]
    inner = parts[0] if len(parts) == 1 else Sequence(parts)
    if not with_sound:
        sound = None
    elif kind == "robot":
        sound = emotions.get(pair["motion"][0]).sound_path
    else:
        sound = SOUNDS / "halloween" / f"{moment}_{code[1:]}.wav"
    return Scaled(inner, scale, sound), pair


def expand(items):
    moments = list(PAIRS["robot"])
    out = []
    for it in items:
        if it == "all":
            out += [f"{m}:{k}{n}" for m in moments for k in "RH" for n in (1, 2, 3)]
        elif ":" in it:
            out.append(it)
        else:
            out += [f"{it}:{k}{n}" for k in "RH" for n in (1, 2, 3)]
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("items", nargs="+")
    p.add_argument("--scale", type=float, default=0.5)
    p.add_argument("--pause", type=float, default=2.0)
    p.add_argument("--no-sound", dest="sound", action="store_false")
    a = p.parse_args()
    assert 0 < a.scale <= 1.0, "scale must be in (0, 1]"
    emotions = RecordedMoves("pollen-robotics/reachy-mini-emotions-library")
    sink = node("alsa_output")
    with ReachyMini(host="localhost", connection_mode="localhost_only", media_backend="no_media") as mini:
        mini.enable_motors()  # the daemon starts with torque off; this holds the current pose, then neutral
        mini.goto_target(NEUTRAL, antennas=[0.0, 0.0], duration=1.5, body_yaw=0.0)
        for item in expand(a.items):
            move, pair = build(item, emotions, a.scale, a.sound)
            t0 = time.monotonic()
            print(json.dumps({"item": item, "motion": pair["motion"], "scale": a.scale, "sound": a.sound,
                              "move_s": round(move.duration, 2), "wall": time.strftime("%H:%M:%S")}), flush=True)
            head, antennas, yaw = move.evaluate(0.0)
            mini.goto_target(head, antennas=antennas, duration=1.0, body_yaw=yaw)
            player = None
            if move.sound_path is not None:
                player = subprocess.Popen(["pw-play", "--target", sink, str(as_wav(move.sound_path))],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            mini.play_move(move, initial_goto_duration=0.0, sound=False)
            sound_status = finish(player, 5.0) if player is not None else "no sound"
            mini.goto_target(NEUTRAL, antennas=[0.0, 0.0], duration=1.0, body_yaw=0.0)
            print(json.dumps({"item": item, "done_s": round(time.monotonic() - t0, 2), "sound": sound_status}),
                  flush=True)
            time.sleep(a.pause)


if __name__ == "__main__":
    main()
