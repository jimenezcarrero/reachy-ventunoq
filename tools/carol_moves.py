"""The Christmas pack's dances, fitted to the skin: load, fit, and pose at any time.

Each pack dance (tools/get_carols.py) is a recorded move at 50 frames/s: head pose in the world, body yaw, antennas.
The skin decides what is safe, and the skin turns with the body, so the head is fitted relative to the body
(R_rel = Rz(-body) R_head): roll, pitch, yaw, x, y, z of the head on the body, the body's own yaw, and each antenna
around its rest angle are scaled separately, each by the largest factor <= 1 that keeps that dance inside
stage.json "limits", then clipped as a last guard. One factor per axis and dance keeps the choreography's shape and its
timing; only the size changes. Euler angles are the SDK's (create_head_pose: extrinsic xyz, R = Rz(yaw) Ry(pitch) Rx(roll)).

Pure numpy, no robot: tools/carol_clock.py plays pose(t) against the music's clock.
usage: carol_moves.py [--limits stage.json]   (prints each dance's factors and checks every frame)
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1] / "characters/christmas"
AXES = ("roll", "pitch", "yaw", "x", "y", "z")  # head relative to the body, degrees and mm


def rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def euler(m):
    """[roll, pitch, yaw] radians of rotation matrices (..., 3, 3), extrinsic xyz."""
    pitch = -np.arcsin(np.clip(m[..., 2, 0], -1, 1))
    return np.stack([np.arctan2(m[..., 2, 1], m[..., 2, 2]), pitch, np.arctan2(m[..., 1, 0], m[..., 0, 0])], -1)


def matrix(roll, pitch, yaw):
    cr, sr, cp, sp, cy, sy = math.cos(roll), math.sin(roll), math.cos(pitch), math.sin(pitch), math.cos(yaw), math.sin(yaw)
    return np.array([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                     [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                     [-sp, cp * sr, cp * cr]])


class Carol:
    def __init__(self, path):
        d = json.loads(Path(path).read_text())
        self.id, self.wav = Path(path).stem, Path(path).with_suffix(".wav")
        self.title, self.kind, self.bpm = d.get("title", self.id), d.get("kind", "carol"), d.get("bpm")
        self.t = np.asarray(d["time"], float)
        self.seconds = float(d.get("duration_s", self.t[-1]))
        f = d["set_target_data"]
        head = np.array([x["head"] for x in f], float)
        self.body0 = np.array([x.get("body_yaw", 0.0) for x in f], float)
        rel = np.einsum("nji,njk->nik", np.array([rz(b) for b in self.body0]), head[:, :3, :3])  # Rz(-b) R
        pos = np.einsum("nji,nj->ni", np.array([rz(b) for b in self.body0]), head[:, :3, 3]) * 1000
        self.rel0 = np.hstack([np.degrees(euler(rel)), pos])  # (n, 6): roll pitch yaw deg, x y z mm
        self.ant0 = np.array([x["antennas"] for x in f], float)  # [right, left] rad
        self.fit({})

    def fit(self, limits, open_antennas=None):
        """Scale each axis into limits (missing keys: left as recorded). Returns {axis: factor} below 1.
        open_antennas: absolute [[lo, hi], [lo, hi]] rad for dancing with the star open (stage.json star.dance_antenna_rad):
        the pack's antenna swings around upright, each side of it scaled on its own, kept as self.ant_open."""
        L = limits or {}
        rest = np.asarray(L.get("antenna_rest_rad", [0.0, 0.0]), float)
        rel, body, ant = self.rel0.copy(), self.body0.copy(), self.ant0.copy()  # the pack's antennas move around upright (0)
        scales = {}

        def squeeze(x, lo_hi, name):
            lo, hi = lo_hi
            s = 1.0
            if x.max() > hi > 0:
                s = min(s, hi / x.max())
            if x.min() < lo < 0:
                s = min(s, lo / x.min())
            if s < 0.999:
                scales[name] = round(float(s), 3)
            return np.clip(x * s, lo, hi)

        for i, a in enumerate(AXES):
            key = f"{a}_deg" if i < 3 else f"{a}_mm"
            if key in L:
                rel[:, i] = squeeze(rel[:, i], L[key], a)
        if "body_deg" in L:
            body = np.radians(squeeze(np.degrees(body), L["body_deg"], "body"))
        if "antenna_rad" in L:
            for k, side in enumerate(("right", "left")):
                ant[:, k] = squeeze(ant[:, k], L["antenna_rad"][k], f"antenna_{side}")
        self.rel, self.body, self.ant, self.scales = rel, body, ant + rest, scales  # ... ours around where the star closes
        self.ant_open = None
        if open_antennas is not None:
            a = self.ant0.copy()
            for k in range(2):
                lo, hi = open_antennas[k]
                x = a[:, k]
                up = hi / x.max() if x.max() > hi > 0 else 1.0
                down = lo / x.min() if x.min() < lo < 0 else 1.0
                a[:, k] = np.clip(np.where(x > 0, x * min(up, 1.0), x * min(down, 1.0)), lo, hi)
            self.ant_open = a
        return scales

    def pose(self, t, star_open=False):
        """(head 4x4 in the world, [right, left] antennas, body yaw rad) at t seconds into the dance (held at both ends).
        star_open: the antennas dance (ant_open); else they hold the closed star."""
        t = min(max(t, 0.0), float(self.t[-1]))
        i = min(int(np.searchsorted(self.t, t, "right")) - 1, len(self.t) - 2)
        w = (t - self.t[i]) / (self.t[i + 1] - self.t[i])
        rel = self.rel[i] * (1 - w) + self.rel[i + 1] * w
        body = float(self.body[i] * (1 - w) + self.body[i + 1] * w)
        A = self.ant_open if star_open and self.ant_open is not None else self.ant
        ant = A[i] * (1 - w) + A[i + 1] * w
        head = np.eye(4)
        r = np.radians(rel[:3])
        head[:3, :3] = rz(body) @ matrix(*r)
        head[:3, 3] = rz(body) @ (rel[3:] / 1000)
        return head, [float(ant[0]), float(ant[1])], body

    def peaks(self):
        """Extremes after fitting, for logs and checks: {axis: [min, max]}."""
        out = {a: [round(float(self.rel[:, i].min()), 1), round(float(self.rel[:, i].max()), 1)] for i, a in enumerate(AXES)}
        out["body"] = [round(float(np.degrees(self.body).min()), 1), round(float(np.degrees(self.body).max()), 1)]
        out["antennas"] = [round(float(self.ant.min()), 2), round(float(self.ant.max()), 2)]
        return out


def load(limits=None, kind="carol", open_antennas=None):
    """{id: Carol} of the downloaded pack, fitted; kind None for every dance, beat_check included."""
    carols = {}
    for p in sorted((HERE / "carols").glob("*.json")):
        c = Carol(p)
        if kind is None or c.kind == kind:
            c.fit(limits or {}, open_antennas)
            carols[c.id] = c
    return carols


def main():
    stage = json.loads(Path(sys.argv[2] if sys.argv[1:2] == ["--limits"] else HERE / "stage.json").read_text())
    L = stage["limits"]
    bad = 0
    for c in load(L, kind=None).values():
        # every frame, through pose() and back: the world head must decompose into the limits again
        for t in np.arange(0, c.t[-1], 0.02):
            head, ant, body = c.pose(t)
            rel = rz(-body) @ head[:3, :3]
            r = np.degrees(euler(rel))
            xyz = rz(-body) @ head[:3, 3] * 1000
            for v, key in zip([*r, *xyz], [f"{a}_deg" for a in AXES[:3]] + [f"{a}_mm" for a in AXES[3:]]):
                lo, hi = L[key]
                bad += not (lo - 0.01 <= v <= hi + 0.01)
        print(f"{c.id:24} {c.seconds:5.1f}s  factors {c.scales}")
    print("frames outside the limits:", bad)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
