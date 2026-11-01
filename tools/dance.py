"""Dances that follow the music: steps of the Pollen dance library, on the beats of the clip.

The library's steps are functions of time in beats, so a clip's beat map (tools/beat_map.py, kept in move_sounds.json
as seconds from the start of the clip) drives them directly: t -> beat -> pose, and the dance follows a conductor who
slows down. Each step has a shift that puts its turning points on the beats, and a scale that keeps it inside LIMITS, the
range the owner approved in the costume. Nothing here touches the robot: Mover plays pose(t) against the music's clock.
"""

import math

import numpy as np
from reachy_mini_dances_library.collection.dance import AVAILABLE_MOVES

# commanded limits: the head of the approved emotions at scale 0.5, stage.json yaw and pitch ranges (docs/lab-notebook/m9-stage.md)
ROLL_MAX, YAW_RANGE, PITCH_RANGE = 11.0, (-9.0, 7.5), (-8.0, 5.5)
MM_MAX, ANTENNA_MAX, SPEED_MAX = 10.0, 0.39, 165.0  # mm from neutral, rad, degrees/s of rotation
BLEND_BEATS = 0.25  # steps cross-fade this far either side of the change
FADE_OUT_S = 0.6  # with the clip's own fade


def raw(move, b, params=None):
    """Library step at beat b: [roll, pitch, yaw deg, x, y, z mm, antennas rad], full size."""
    fn, defaults, _ = AVAILABLE_MOVES[move]
    off = fn(b, **{**defaults, **(params or {})})
    return np.array([*np.degrees(off.orientation_offset), *(np.asarray(off.position_offset) * 1000), *off.antennas_offset],
                    float)


def best_shift(move, params=None):
    """Beats to add so the head's turning points, where a move reads as a hit, land on the beats. Slow steps repeat over 4."""
    beats = np.arange(0, 16, 0.02)
    p = np.array([raw(move, b, params)[:6] for b in beats])
    axis = np.abs(p).max(0).argmax()
    v = np.diff(p[:, axis])
    turns = beats[1:-1][(v[:-1] * v[1:] < 0) & (np.abs(p[1:-1, axis]) > 0.3 * np.abs(p[:, axis]).max())]
    if not len(turns):
        return 0.0

    def hits(shift):
        t = turns - shift
        return np.mean(np.abs(t - np.round(t)) < 0.06)
    return max((s / 8 for s in range(8)), key=hits)


def safe_scale(move, seconds_per_beat, shift=0.0, params=None, top=0.5):
    """The biggest scale up to top (the 0.5 of her other moves) with the step inside the limits at this tempo."""
    beats = np.arange(0, 16, 0.02)
    p = np.array([raw(move, b + shift, params) for b in beats])
    speed = np.abs(np.diff(p[:, :3], axis=0)).max() / (0.02 * seconds_per_beat)
    scale = top
    for peak, limit in ((np.abs(p[:, 0]).max(), ROLL_MAX), (p[:, 1].max(), PITCH_RANGE[1]), (-p[:, 1].min(), -PITCH_RANGE[0]),
                        (p[:, 2].max(), YAW_RANGE[1]), (-p[:, 2].min(), -YAW_RANGE[0]), (np.abs(p[:, 3:6]).max(), MM_MAX),
                        (np.abs(p[:, 6:]).max(), ANTENNA_MAX), (speed, SPEED_MAX)):
        if peak > 1e-6:
            scale = min(scale, limit / peak)
    return float(scale)


class BeatDance:
    def __init__(self, beats, steps, seconds):
        """beats: seconds from the clip's start; steps: [{"move", "beats", "shift", "scale"}], repeated to the end."""
        self.beats, self.steps, self.seconds = np.asarray(beats, float), steps, float(seconds)
        self.starts = np.cumsum([0] + [s["beats"] for s in steps])

    def beat(self, t):
        """Beat number at t seconds, a line past the first and last beats at the tempo there."""
        b = self.beats
        if t <= b[0]:
            return (t - b[0]) / (b[1] - b[0])
        if t >= b[-1]:
            return len(b) - 1 + (t - b[-1]) / (b[-1] - b[-2])
        return float(np.interp(t, b, np.arange(len(b))))

    def _at(self, b):
        """(step index, beats into it) at beat b >= 0."""
        b = b % self.starts[-1]
        i = int(np.searchsorted(self.starts, b, "right") - 1)
        return i, b - self.starts[i]

    def _step(self, i, into):
        s = self.steps[i]
        return raw(s["move"], into + s["shift"], s.get("params")) * s["scale"]

    def pose(self, t):
        """[roll, pitch, yaw deg, x, y, z mm, antennas rad] t seconds into the clip, at most LIMITS."""
        b = max(self.beat(t), 0.0)
        i, into = self._at(b)
        p = self._step(i, into)
        left = self.steps[i]["beats"] - into
        if left < BLEND_BEATS:  # into the next step
            nxt = (i + 1) % len(self.steps)
            w = 0.5 - left / (2 * BLEND_BEATS)
            p = (1 - w) * p + w * self._step(nxt, -left)
        elif into < BLEND_BEATS:  # out of the last one
            prev = (i - 1) % len(self.steps)
            w = 0.5 - into / (2 * BLEND_BEATS)
            p = (1 - w) * p + w * self._step(prev, self.steps[prev]["beats"] + into)
        rise = min(max(t, 0.0) / max(float(self.beats[0]), 0.4), 1.0)
        fall = min(max(self.seconds - t, 0.0) / FADE_OUT_S, 1.0)
        p = p * math.sin(math.pi / 2 * rise) ** 2 * math.sin(math.pi / 2 * fall) ** 2
        p[0] = np.clip(p[0], -ROLL_MAX, ROLL_MAX)
        p[1] = np.clip(p[1], *PITCH_RANGE)
        p[2] = np.clip(p[2], *YAW_RANGE)
        p[3:6] = np.clip(p[3:6], -MM_MAX, MM_MAX)
        p[6:] = np.clip(p[6:], -ANTENNA_MAX, ANTENNA_MAX)
        return p
