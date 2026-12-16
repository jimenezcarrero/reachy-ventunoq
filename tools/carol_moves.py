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


def zv_shape(t, x, hz, damping):
    """A zero-vibration input shaper (two impulses half a damped swing apart, weighted so the second cancels the swing the
    first starts) for a joint that rings at hz with this damping (fitted to the recorded head, 2026-12-16). Computed
    ahead, so the shaper's mean delay is taken out: the path keeps its timing."""
    wn = 2 * np.pi * hz
    wd = wn * np.sqrt(1 - damping ** 2)
    k = np.exp(-damping * np.pi / np.sqrt(1 - damping ** 2))
    half = np.pi / wd
    a1, a2 = 1 / (1 + k), k / (1 + k)
    shift = a2 * half
    return a1 * np.interp(t + shift, t, x) + a2 * np.interp(t + shift - half, t, x)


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
        sm = L.get("smooth_s", 0.0)
        if sm > 0:  # zero-phase Gaussian smoothing of the head and body paths: softer turns overshoot less, no delay
            dt = float(np.median(np.diff(self.t)))
            k = np.arange(-int(3 * sm / dt), int(3 * sm / dt) + 1) * dt
            g = np.exp(-0.5 * (k / sm) ** 2)
            g /= g.sum()
            pad = len(g) // 2
            def smooth(x):
                return np.convolve(np.pad(x, pad, mode="edge"), g, mode="valid")
            for i in range(rel.shape[1]):
                rel[:, i] = smooth(rel[:, i])
            body = smooth(body)
            for i, a in enumerate(AXES):  # the limits still hold after smoothing
                key = f"{a}_deg" if i < 3 else f"{a}_mm"
                if key in L:
                    rel[:, i] = np.clip(rel[:, i], *L[key])
            if "body_deg" in L:
                body = np.clip(body, *np.radians(L["body_deg"]))
        sh = L.get("shape_roll")
        if sh:  # zero-vibration input shaper for the side tilt, which rings at about 1.4 Hz under the skin's weight
            rel[:, 0] = zv_shape(self.t, rel[:, 0], sh["hz"], sh["damping"])
            if "roll_deg" in L:
                rel[:, 0] = np.clip(rel[:, 0], *L["roll_deg"])
        if "cheek" in L and "yaw_deg" in L:
            # a sideways tilt with a turn the same way swings the lowered cheek forward onto the body (measured): the turn
            # allowed falls from the plain yaw limit at no tilt to yaw_max_*_cheek_deg at roll_at_deg of tilt
            C, roll, yaw = L["cheek"], rel[:, 0], rel[:, 2]
            k = np.clip(np.abs(roll) / C["roll_at_deg"], 0.0, 1.0)
            full = max(abs(L["yaw_deg"][0]), abs(L["yaw_deg"][1]))
            for side, sign, key in (("left", -1, "yaw_max_left_cheek_deg"), ("right", 1, "yaw_max_right_cheek_deg")):
                forward = (np.sign(roll) == sign) & (np.sign(yaw) == sign)
                cap = full - (full - C[key]) * k
                over = forward & (np.abs(yaw) > cap)
                if over.any():
                    scales[f"cheek_{side}_frames"] = int(over.sum())
                rel[:, 2] = np.where(over, sign * cap, rel[:, 2])
        if "nape" in L:
            # looking up while turned: the back of the head met the costume (What Child Is This?, 2026-12-16, real turn 34
            # deg with 14-16 up). NOT MEASURED: a cautious cap, the look-up allowed falls once the turn passes yaw_from_deg.
            N, yaw, pitch = L["nape"], np.abs(rel[:, 2]), rel[:, 1]
            k = np.clip((yaw - N["yaw_from_deg"]) / (N["yaw_to_deg"] - N["yaw_from_deg"]), 0.0, 1.0)
            up_max = -(N["up_at_from_deg"] - (N["up_at_from_deg"] - N["up_at_to_deg"]) * k)  # pitch up is negative
            over = pitch < up_max
            if over.any():
                scales["nape_frames"] = int(over.sum())
            rel[:, 1] = np.where(over, up_max, pitch)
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


def beat_antennas(carol, beats, cfg):
    """Our own antenna part for the open star, locked to the music's beats (the pack's antenna track is 85-100 % slow sweeps,
    which in our +-30 deg range became a slow drift). On each beat one antenna flicks outwards and eases back, right and left
    taking turns; on the first beat of each bar both flick. Between flicks they rest in a slight open V. Returns absolute
    [right, left] rad per frame, inside cfg["dance_antenna_rad"]. cfg: beat_flick_deg, beat_base_deg, beat_rise_s,
    beat_decay_s, antenna_lead_s, beats_per_bar, gentle (carol ids) with gentle_flick_deg."""
    t = carol.t
    amp = cfg.get("gentle_flick_deg", 12.0) if carol.id in cfg.get("gentle", []) else cfg.get("beat_flick_deg", 22.0)
    rise, decay, lead = cfg.get("beat_rise_s", 0.08), cfg.get("beat_decay_s", 0.18), cfg.get("antenna_lead_s", 0.1)
    bar = int(cfg.get("beats_per_bar", 4))
    pulse = np.zeros((len(t), 2))
    for i, tb in enumerate(beats):
        x = t - (tb - lead)  # seconds since this beat's flick began
        shape = np.where(x < 0, 0.0, np.where(x < rise, 0.5 - 0.5 * np.cos(np.pi * x / rise), np.exp(-(x - rise) / decay)))
        sides = (0, 1) if i % bar == 0 else ((0,) if i % 2 == 0 else (1,))
        for k in sides:
            pulse[:, k] = np.maximum(pulse[:, k], shape)
    lim = np.asarray(cfg["dance_antenna_rad"], float)  # absolute rad, [[lo, hi], [lo, hi]]
    out = np.array([-1.0, 1.0])  # outwards: right antenna towards negative, left towards positive
    ant = np.radians(cfg.get("beat_base_deg", 5.0)) * out + np.radians(amp) * pulse * out
    for k in range(2):
        ant[:, k] = np.clip(ant[:, k], lim[k][0], lim[k][1])
    return ant


def note_antennas(carol, notes, beats, cfg):
    """The antennas as a drummer's two sticks (owner, 2026-12-15: 'like a drumstick touching the drum with each note'): each
    note (time, strength 0..1) is a stroke that reaches the lowest point (outwards) exactly when the note sounds, then
    bounces back up to the open V; right and left alternate note by note, both strike on the first beat of a bar. The
    motors follow about antenna_hit_lead_s late (measured), so each commanded stroke bottoms out that much early.
    Returns absolute [right, left] rad per frame inside cfg["dance_antenna_rad"]."""
    t = carol.t
    gentle = carol.id in cfg.get("gentle", [])
    up = np.radians(cfg.get("beat_base_deg", 10.0))
    depth = np.radians(cfg.get("gentle_flick_deg", 20.0) if gentle else cfg.get("beat_flick_deg", 35.0))
    lead = cfg.get("antenna_hit_lead_s", 0.14)
    down_s, up_s = cfg.get("stroke_down_s", 0.12), cfg.get("stroke_up_s", 0.18)
    beats = np.asarray(beats, float)
    bar = int(cfg.get("beats_per_bar", 4))
    downbeats = beats[::bar] if len(beats) else beats
    stroke = np.zeros((len(t), 2))
    hand = int(cfg.get("first_hand", 1))  # 1 = left first: «TAN tan tan» is left, right, left (owner)
    last_hit = [-1e9, -1e9]
    for tn, strength in notes:
        both = cfg.get("both_on_downbeat", False) and len(downbeats) and np.min(np.abs(downbeats - tn)) < 0.06
        sides = (0, 1) if both else (hand,)
        if not both:
            hand = 1 - hand
        h = tn - lead  # the commanded bottom of the stroke
        for k in sides:
            gap = h - last_hit[k]  # time since this stick's last hit: a quick note gets a shorter stroke
            dn = min(down_s, max(0.05, 0.45 * gap))
            x = t - h
            s_ = np.where((x >= -dn) & (x < 0), ((x + dn) / dn) ** 2,  # accelerating down
                          np.where((x >= 0) & (x < up_s), 1 - (x / up_s) * (2 - x / up_s), 0.0))  # bouncing up, easing
            stroke[:, k] = np.maximum(stroke[:, k], s_ * (0.6 + 0.4 * strength))
            last_hit[k] = h
    lim = np.asarray(cfg["dance_antenna_rad"], float)
    out = np.array([-1.0, 1.0])  # outwards (lower star): right negative, left positive
    ant = up * out + depth * stroke * out
    for k in range(2):
        ant[:, k] = np.clip(ant[:, k], lim[k][0], lim[k][1])
    return ant
