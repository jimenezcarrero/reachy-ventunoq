"""The Christmas tree: a carol on the hour, like a clock, from stage.json first_hour to last_hour, and asleep between.

Day: the LED matrix twinkles and takes turns with two panels, the minutes to the next carol (NEXT) and the days to
Christmas or Reyes (DAYS), or that day's greeting. On the hour the bell rings the hour (a 12-hour dial), the carol's
title scrolls, she dances the pack's choreography fitted to the skin (tools/carol_moves.py) against the music's clock,
and the bulbs flash on its beats. Between carols she rests with the motors off.
Asked: «canta», «villancico», «nadala», "sing", "carol" (tools/carol_ears.py) start the next carol, at most one every
on_demand_gap_min; one asked shortly before the hour stands in for that hour's. «basta», «prou», «para la música»,
"stop" end it. Someone comes into an empty room: the tree lights up, she looks at them for a few seconds and, if no
carol played for a while, sings one (stage.json "arrival").
Night (after the last carol until the first): motors off, mic and camera off, a dim outline on the matrix.
The clock comes from the network (the board keeps no time across a power cut): until it is synchronised there are no
countdowns and no hourly carols; asked carols still play.

The robot is never sent to the SDK's sleep pose (its antennas swing to +-175 degrees, into the stars): she rests at
stage.json "rest", and the supervisor stops the daemon with goto_sleep=false. Logs: metadata only, one JSON line each.
Exit 3: the robot stopped answering. Exit 0: the sleep flag (run/sleep) or SIGTERM, after resting.

usage: carol_clock.py [--mute] [--no-eyes] [--no-ears]
       carol_clock.py --play jingle_bells [--strokes 1] [--no-eyes --no-ears]   (one carol now, then exit: a test)
       carol_clock.py --sim 2026-12-24T07:50 [--sim-hours 16] [--events events.json]   (no robot, sound or LED)
"""

import argparse
import collections
import datetime as dt
import json
import math
import os
import queue
import random
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("CHARACTER", "christmas")
os.environ.setdefault("AUDIO_MATCH", "Reachy_Mini_Audio")
import character  # noqa: E402
from carol_moves import euler, load, matrix, rz  # noqa: E402

STAGE = json.loads((character.DIR / "stage.json").read_text())
sys.path.insert(0, str(character.DIR))
import glyphs  # noqa: E402

RUN = ROOT / "run"
SLEEP_FLAG = RUN / "sleep"
TICK_S, DANCE_TICK_S = 0.1, 0.02
WAKE_BEFORE_MIN, SLEEP_AFTER_MIN = 3, 5  # awake from first_hour - 3 min; asleep at last_hour + 5 min, once the carol is over
ROBOT_MISSES, ROBOT_LOST_EXIT = 3, 3
HEARD_S = 1.5  # the note on the matrix, for a word that changes nothing
GOTO_FIRST_S, REST_S = 1.5, 1.2
CENTER_STEP = 5.0  # the most a centring nudge moves, in degrees or mm
LOOK_EASE, SEE_GAIN, DEADBAND_DEG = 0.25, 0.5, 3.0
TITLES = sorted(json.loads((character.DIR / "carols.json").read_text())["carols"])  # CAROL arg = index here


def log(event, **kw):
    print(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, **kw}), flush=True)


# ---- time: the real one, or a simulated one that jumps --------------------------------------------------------------
class Clock:
    def now(self):
        return dt.datetime.now()

    def mono(self):
        return time.monotonic()

    def sleep(self, s):
        time.sleep(s)

    def synced(self):
        r = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True, text=True)
        return r.stdout.strip() == "yes"


class SimClock(Clock):
    def __init__(self, start):
        self.t, self.start, self.unsynced = 0.0, start, []

    def now(self):
        return self.start + dt.timedelta(seconds=self.t)

    def mono(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def synced(self):
        return not any(a <= self.now() < b for a, b in self.unsynced)


# ---- the calendar (pure) --------------------------------------------------------------------------------------------
class Calendar:
    def __init__(self, stage):
        h = stage["hours"]
        self.first, self.last, self.ring = h["first_hour"], h["last_hour"], h.get("strokes", True)
        self.gain0, self.quiet = stage.get("gain", 0.7), stage.get("quiet_hours", {})
        s = stage["season"]
        self.xmas, self.reyes, self.from_ = (tuple(map(int, s[k].split("-"))) for k in ("christmas", "reyes", "countdown_from"))

    def awake(self, now):
        m = now.hour * 60 + now.minute
        return self.first * 60 - WAKE_BEFORE_MIN <= m < self.last * 60 + SLEEP_AFTER_MIN

    def due(self, now, done):
        """The hour whose carol is due now (its first 50 s), or None."""
        if now.minute == 0 and now.second < 50 and self.first <= now.hour <= self.last and (now.date(), now.hour) not in done:
            return now.hour
        return None

    def next_carol(self, now):
        """The next hourly carol's time after now, or None after the last of the day."""
        for h in range(now.hour + 1, self.last + 1):
            if h >= self.first:
                return now.replace(hour=h, minute=0, second=0, microsecond=0)
        if now.hour < self.first:
            return now.replace(hour=self.first, minute=0, second=0, microsecond=0)
        return None

    def minutes_to_next(self, now):
        nxt = self.next_carol(now)
        return None if nxt is None else max(0, math.ceil((nxt - now).total_seconds() / 60))

    def strokes(self, hour):
        return (hour % 12 or 12) if self.ring else 1

    def gain(self, hour):
        return float(self.quiet.get(str(hour), self.gain0))

    def season(self, now):
        """("greeting", index in glyphs.GREETINGS) on the day, ("days", icon index, days) in the countdowns, else None."""
        d = now.date()
        xmas = dt.date(d.year, *self.xmas)
        reyes = dt.date(d.year + (1 if d.month == 12 else 0), *self.reyes)
        names = list(glyphs.GREETINGS)
        if d == xmas:
            return ("greeting", names.index("christmas"))
        if d == reyes:
            return ("greeting", names.index("reyes"))
        if (d.month, d.day) == (1, 1):
            return ("greeting", names.index("new_year"))
        if dt.date(d.year, *self.from_) <= d < xmas:
            return ("days", list(glyphs.ICONS).index("gift"), (xmas - d).days)
        if (d.month == 12 and d > xmas) or (d.month == 1 and d < reyes):  # after Christmas, across New Year
            return ("days", list(glyphs.ICONS).index("crown"), (reyes - d).days)
        return None


# ---- the robot -------------------------------------------------------------------------------------------------------
def low_pose():
    """(head 4x4, None, body yaw) where the head rests limp in the skin (stage rest_low): lowered here before the motors go
    off, so it never drops, and lifted from here (stage lift_s) when she wakes."""
    r = STAGE["rest_low"]
    body = math.radians(STAGE["rest"].get("body_deg", 0.0))
    head = np.eye(4)
    head[:3, :3] = rz(body) @ matrix(*np.radians([r["roll_deg"], r["pitch_deg"], r["yaw_deg"]]))
    head[:3, 3] = rz(body) @ (np.array([r["x_mm"], r["y_mm"], r["z_mm"]]) / 1000)
    return head, None, body


def rel_of(head, body):
    """[roll, pitch, yaw deg, x, y, z mm] of a world head pose relative to the body, rounded."""
    r = np.degrees(euler(rz(-body) @ head[:3, :3]))
    return np.concatenate([r, rz(-body) @ head[:3, 3] * 1000]).round(1).tolist()


def rest_pose(yaw=0.0, pitch=0.0, trim=None):
    """(head 4x4, antennas, body yaw rad) of stage.json rest, plus a look in degrees, kept inside the limits; trim, a dict
    like stage center_trim, is added on top (roll/pitch/yaw deg, x/y/z mm)."""
    r, L = dict(STAGE["rest"]), STAGE["limits"]
    if trim:
        for k, v in trim.items():
            if not k.startswith("_"):
                r[k] = r.get(k, 0.0) + v
    yaw = float(np.clip(r.get("yaw_deg", 0) + yaw, *L["yaw_deg"]))
    pitch = float(np.clip(r.get("pitch_deg", 0) + pitch, *L["pitch_deg"]))
    body = math.radians(r.get("body_deg", 0.0))
    head = np.eye(4)
    head[:3, :3] = rz(body) @ matrix(*np.radians([r.get("roll_deg", 0.0), pitch, yaw]))
    head[:3, 3] = rz(body) @ (np.array([r.get("x_mm", 0.0), r.get("y_mm", 0.0), r.get("z_mm", 0.0)]) / 1000)
    return head, list(L.get("antenna_rest_rad", [0.0, 0.0])), body


class Robot:
    """One SDK client. Motors on only to move; off at rest (stage "motors_off_between", default true)."""

    def __init__(self):
        from reachy_mini import ReachyMini

        self.mini = ReachyMini(host="localhost", connection_mode="localhost_only", media_backend="no_media")
        self.on = False

    def wake(self):
        if not self.on:
            self.mini.enable_motors()  # every target pinned where it is first: nothing jumps
            self.on, self.low = True, False
            head, _, body = rest_pose()
            self.goto(head, None, body, STAGE.get("lift_s", 6.0))  # the skin's weight: a quicker lift lags 12 deg
            time.sleep(0.3)
            if not self.close_star():  # knocked open meanwhile: the magnets need the slow close, not a goto
                log("star_open_at_wake")

    def goto(self, head, ant, body, seconds):
        self.mini.goto_target(head, antennas=ant, duration=seconds, body_yaw=body)  # blocks until the move is done

    def measure(self):
        """(head 4x4, body yaw, [right, left] antennas) where the robot really is."""
        joints, ant = self.mini.get_current_joint_positions()
        return np.array(self.mini.get_current_head_pose()), float(joints[0]), list(ant)

    def open_star(self):
        """The quick pull; if the star holds (about 1 in 10, 2026-12-15/16), once more a little harder (stage star.retry)."""
        import star
        if star.open_star(self.mini, STAGE):
            return True
        log("star_open_retry")
        stronger = {**STAGE, "star": {**STAGE["star"], **STAGE["star"].get("retry", {})}}
        return star.open_star(self.mini, stronger)

    def close_star(self):
        """The fast close (the SDK sleep move's pace: one smooth move in close_fast_s), and the slow close if it did not seat."""
        import star
        if star.is_closed(self.mini, STAGE):
            return True
        S = STAGE["star"]
        if star.close_star_fast(self.mini, STAGE, duration=S.get("close_fast_s", 2.0), past_deg=S.get("close_past_deg", 2.0)):
            return True
        log("star_fast_close_missed")
        return star.close_star(self.mini, STAGE)

    def frame(self, head, ant, body):
        self.mini.set_target(head=head, antennas=ant, body_yaw=body)

    def center(self):
        """The head centred and upright on a straight body, antennas left as they are. Friction leaves it a few degrees
        off, differently after each dance (2026-12-16: a fixed trim helped the turn and worsened the tilt), so it is
        measured and nudged by the difference, up to center_passes times, each nudge at most CENTER_STEP."""
        if self.on:
            head, _, body = rest_pose()
            self.goto(head, None, body, STAGE.get("center_s", 1.5))
            self.low = False
            aim = {"roll_deg": 0.0, "pitch_deg": 0.0, "yaw_deg": 0.0, "x_mm": 0.0, "y_mm": 0.0, "z_mm": 0.0}
            for _ in range(int(STAGE.get("center_passes", 2))):
                time.sleep(0.4)
                hm, bm, _ = self.measure()
                err = dict(zip(aim, rel_of(hm, bm)))
                if max(abs(err[k]) for k in ("roll_deg", "pitch_deg", "yaw_deg")) < 0.7 and \
                        max(abs(err[k]) for k in ("x_mm", "y_mm", "z_mm")) < 1.0:
                    break
                for k in aim:  # aim the other way by what is left, a little at a time
                    aim[k] = float(np.clip(aim[k] - err[k], -CENTER_STEP, CENTER_STEP))
                head, _, body = rest_pose(trim=aim)
                self.goto(head, None, body, 0.6)

    def lower(self):
        """The head down to where it rests limp in the skin, motors still on."""
        if self.on and not getattr(self, "low", False):
            self.goto(*low_pose(), STAGE.get("lower_s", 2.0))
            self.low = True

    def rest(self):
        if self.on:
            if STAGE.get("motors_off_between", True):
                self.lower()  # down to where it rests limp: it never drops
                self.mini.disable_motors()
                self.on = False

    def close(self):
        try:
            self.rest()
        finally:
            self.mini.__exit__(None, None, None)


class SimRobot:
    """Checks every commanded pose against the limits, relative to the body, as the skin sees it."""

    def __init__(self):
        self.on, self.frames, self.outside, self.peaks, self.star_open = False, 0, 0, {}, False
        self.opens = self.closes = 0

    def wake(self):
        self.on = True

    def open_star(self):
        self.star_open, self.opens = True, self.opens + 1
        return True

    def lower(self):
        pass  # the resting pose is below the dance limits on purpose: not a dance frame

    def center(self):
        head, _, body = rest_pose()
        self.frame(head, None, body)

    def measure(self):
        return (*self.last, self.last_ant)

    def close_star(self):
        if self.star_open:
            self.closes += 1
        self.star_open = False
        return True

    def goto(self, head, ant, body, seconds):
        self.frame(head, ant, body)

    def frame(self, head, ant, body):
        self.last, self.last_ant = (head, body), (ant if ant is not None else [0.0, 0.0])
        L = STAGE["limits"]
        rel = np.degrees(euler(rz(-body) @ head[:3, :3]))
        xyz = rz(-body) @ head[:3, 3] * 1000
        vals = dict(zip(("roll_deg", "pitch_deg", "yaw_deg", "x_mm", "y_mm", "z_mm"), [*rel, *xyz]))
        vals["body_deg"] = math.degrees(body)
        for k, v in vals.items():
            lo, hi = L[k]
            self.outside += not (lo - 0.01 <= v <= hi + 0.01)
            a, b = self.peaks.get(k, (v, v))
            self.peaks[k] = (min(a, v), max(b, v))
        if ant is not None:
            rest = L.get("antenna_rest_rad", [0, 0])
            for k in range(2):
                if self.star_open:  # dancing: absolute range, never near the star
                    lo, hi = STAGE["star"]["dance_antenna_rad"][k]
                    self.outside += not (lo - 1e-4 <= ant[k] <= hi + 1e-4)
                else:
                    lo, hi = L["antenna_rad"][k]
                    self.outside += not (lo - 0.01 <= ant[k] - rest[k] <= hi + 0.01)
        self.frames += 1

    def rest(self):
        head, _, body = rest_pose()
        self.frame(head, None, body)
        self.on = False

    def close(self):
        self.rest()


def daemon_state():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/api/daemon/status", timeout=1.0) as r:
            return json.load(r).get("state")  # the state only: the full status holds the robot's hardware id
    except (OSError, ValueError):
        return None


# ---- sound ----------------------------------------------------------------------------------------------------------
def bell_wav(path, rate=24000):
    """One stroke of a church-like bell, additive synthesis (inharmonic partials, each with its own decay). Made here."""
    if path.exists():
        return path
    t = np.arange(int(rate * 2.4)) / rate
    f0 = 523.25
    y = sum(a * np.exp(-t / d) * np.sin(2 * np.pi * f0 * r * t) for r, a, d in
            ((0.5, 0.35, 1.8), (1.0, 1.0, 1.4), (1.19, 0.55, 0.9), (1.56, 0.45, 0.8), (2.0, 0.4, 0.7), (2.51, 0.28, 0.5),
             (2.66, 0.22, 0.45), (3.0, 0.18, 0.4), (4.07, 0.1, 0.25)))
    y *= np.minimum(t / 0.004, 1.0)
    y = (0.6 * y / np.abs(y).max() * 32767).astype(np.int16)
    path.parent.mkdir(exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(y.tobytes())
    return path


def wav_seconds(path):
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


class Sound:
    def __init__(self, mute=False):
        from audio_levels import node

        self.sink, self.mute = (None if mute else node("alsa_output")), mute

    def play(self, wav, gain):
        """Starts wav at volume gain; returns the player (to stop) and the monotonic time it was started."""
        out = ["fakesink", "sync=true"] if self.mute else ["pulsesink", f"device={self.sink}"]
        cmd = ["gst-launch-1.0", "-q", "filesrc", f"location={wav}", "!", "wavparse", "!", "audioconvert", "!",
               "audioresample", "!", "volume", f"volume={gain:.3f}", "!", *out]
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), time.monotonic()

    def stop(self, proc):
        if proc.poll() is None:
            proc.kill()
        proc.wait()


class MonitorClock:
    """When sound really reaches the speaker: the sink's monitor read continuously in 10 ms pieces, each stamped with the
    monotonic clock on arrival (tools/sound_delay.py measured the player's start at 0.15-0.27 s, median 0.24, varying by
    up to 60 ms from one play to the next). onset_after(t0) is the first sample above THRESHOLD after t0, or None."""

    THRESHOLD, PIECE = 300, 160  # int16 at 16 kHz: about -40 dBFS; 10 ms

    def __init__(self, sink):
        self.pieces, self.lock = collections.deque(maxlen=600), threading.Lock()
        self.proc = subprocess.Popen(["gst-launch-1.0", "-q", "pulsesrc", f"device={sink}.monitor", "latency-time=10000",
                                      "buffer-time=20000", "!", "audioconvert", "!", "audioresample", "!",
                                      "audio/x-raw,format=S16LE,rate=16000,channels=1", "!", "fdsink", "fd=1", "sync=false"],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            b = self.proc.stdout.read(self.PIECE * 2)
            if not b:
                return
            with self.lock:
                self.pieces.append((time.monotonic(), np.frombuffer(b, np.int16)))

    def onset_after(self, t0):
        with self.lock:
            pieces = [p for p in self.pieces if p[0] > t0]
        for arrival, x in pieces:
            hit = np.nonzero(np.abs(x) > self.THRESHOLD)[0]
            if len(hit):
                return arrival - (len(x) - hit[0]) / 16000
        return None

    def close(self):
        self.proc.kill()


def first_sound_s(wav, gain, threshold=MonitorClock.THRESHOLD):
    """Seconds into a WAV of its first sample that reaches the monitor threshold at this gain."""
    with wave.open(str(wav)) as w:
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(min(w.getnframes(), rate * 3)), np.int16).astype(np.float32) * gain
    hit = np.nonzero(np.abs(x) > threshold)[0]
    return hit[0] / rate if len(hit) else 0.0


class SimSound:
    def play(self, wav, gain):
        return None, None

    def stop(self, proc):
        pass


# ---- the matrix -----------------------------------------------------------------------------------------------------
class Led:
    """led/led_client.py --stdin under the system python (msgpack): repeats the state each second as the heartbeat."""

    def __init__(self, sim=False):
        self.sim, self.state, self.proc, self.seen = sim, None, None, {}
        if not sim:
            self.proc = subprocess.Popen(["/usr/bin/python3", str(ROOT / "led/led_client.py"), "--stdin", "--period", "1.0"],
                                         stdin=subprocess.PIPE, text=True)

    def set(self, state, arg=0):
        if (state, arg) == self.state:
            return
        self.state = (state, arg)
        if self.sim:
            self.seen.setdefault(state, set()).add(arg % 1000)
            return
        try:
            self.proc.stdin.write(f"{state} {arg}\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, ValueError):
            log("led_unavailable")

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()
            except BrokenPipeError:
                pass
            self.proc.wait(timeout=5)


# ---- ears and eyes: separate processes, so a failure there cannot stop the clock ------------------------------------
class Ears:
    """tools/carol_ears.py in the speech venv, on the A78C cores: words only, while she is awake."""

    def __init__(self):
        self.proc, self.words = None, queue.Queue()

    def start(self):
        if self.proc and self.proc.poll() is None:
            return
        py = ROOT / ".venv-s2s/bin/python"
        env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
        self.proc = subprocess.Popen(["taskset", "-c", "0-3", str(py), str(HERE / "carol_ears.py")], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, env=env)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        log("ears", on=True)

    def _read(self, proc):
        for line in proc.stdout:
            try:
                self.words.put(json.loads(line)["word"])
            except (ValueError, KeyError):
                pass

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=10)
            log("ears", on=False)
        self.proc = None

    def get(self):
        try:
            return self.words.get_nowait()
        except queue.Empty:
            return None


class Eyes:
    """tools/presence.py --watch on the A55 cores while she is awake: present or not, and the head correction towards
    the nearest person. Anonymous: counts and directions, never who; nothing is stored."""

    def __init__(self):
        self.proc, self.present, self.err, self.err_t = None, None, (0.0, 0.0), 0.0

    def start(self):
        if self.proc and self.proc.poll() is None:
            return
        self.proc = subprocess.Popen(["taskset", "-c", "4-7", sys.executable, str(HERE / "presence.py"), "--watch"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        log("eyes", on=True)

    def _read(self, proc):
        for line in proc.stdout:
            try:
                s = json.loads(line)
            except ValueError:
                continue
            if "present" in s:
                self.present = bool(s["present"])
            if "yaw" in s:
                self.err, self.err_t = (float(s["yaw"]), float(s["pitch"])), time.monotonic()
        self.present = None

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=10)
            log("eyes", on=False)
        self.proc, self.present = None, None


class SimSenses:
    """Ears and eyes from an events file: [{"at": "HH:MM[:SS]", "word": "sing"} | {"at": ..., "present": true}
    | {"at": ..., "ntp": false, "until": "HH:MM"}]."""

    def __init__(self, events, clock):
        self.events, self.clock, self.present, self.err, self.err_t = [], clock, False, (0.0, 0.0), 0.0
        day = clock.start.date()
        for e in events:
            at = dt.datetime.combine(day, dt.time.fromisoformat(e["at"]))
            if "ntp" in e:
                clock.unsynced.append((at, dt.datetime.combine(day, dt.time.fromisoformat(e["until"]))))
            else:
                self.events.append((at, e))
        self.events.sort(key=lambda x: x[0])

    def start(self):
        pass

    def stop(self):
        pass

    def poll(self):
        while self.events and self.events[0][0] <= self.clock.now():
            _, e = self.events.pop(0)
            if "present" in e:
                self.present = e["present"]
            if "word" in e:
                return e["word"]
        return None

    get = poll


# ---- the show --------------------------------------------------------------------------------------------------------
class Tree:
    def __init__(self, a):
        self.a, self.sim = a, bool(a.sim)
        self.clock = SimClock(dt.datetime.fromisoformat(a.sim)) if self.sim else Clock()
        self.cal = Calendar(STAGE)
        star_cfg = STAGE.get("star", {})
        self.carols = load(STAGE["limits"], open_antennas=star_cfg.get("dance_antenna_rad") if star_cfg.get("open_for_carols") else None)
        self.beats = carol_beats(self.carols)
        star_cfg = STAGE.get("star", {})
        if star_cfg.get("open_for_carols") and star_cfg.get("antennas") == "beats":
            from carol_moves import beat_antennas
            for cid, c in self.carols.items():
                c.ant_open = beat_antennas(c, self.beats.get(cid, []), star_cfg)
        elif star_cfg.get("open_for_carols") and star_cfg.get("antennas") == "notes":
            from carol_moves import note_antennas
            notes = carol_notes(self.carols)
            for cid, c in self.carols.items():
                c.ant_open = note_antennas(c, notes.get(cid, []), self.beats.get(cid, []), star_cfg)
        elif star_cfg.get("open_for_carols") and star_cfg.get("antennas") == "melody":
            from carol_moves import note_antennas
            melodies = carol_melodies(self.carols)
            # the whole frame, antennas included, is already commanded sync.lead_s early (for the head): the antennas
            # only need what their own delay adds beyond that (2026-12-16: both leads at once struck 0.11 s early)
            cfg = {**star_cfg, "antenna_hit_lead_s": star_cfg.get("antenna_lag_s", 0.11) - STAGE["sync"].get("lead_s", 0.0)}
            for cid, c in self.carols.items():
                c.ant_open = note_antennas(c, melodies.get(cid, []), self.beats.get(cid, []), cfg)
        self.led = Led(self.sim)
        self.monitor = None
        if self.sim:
            self.robot, self.sound = SimRobot(), SimSound()
            senses = SimSenses(json.loads(Path(a.events).read_text()) if a.events else [], self.clock)
            self.ears = self.eyes = senses
        else:
            self.robot, self.sound = Robot(), Sound(a.mute)
            self.monitor = None if a.mute else MonitorClock(self.sound.sink)
            self.ears = None if a.no_ears else Ears()
            self.eyes = None if a.no_eyes else Eyes()
        self.bell = bell_wav(RUN / "bell.wav")
        self.bag, self.done = [], set()
        self.last_carol = -1e9  # monotonic
        self.absent_since, self.was_present = self.clock.mono(), False
        self.synced, self.synced_t = None, -1e9
        self.led_phase_t, self.led_phase = self.clock.mono(), 0
        self.awake = None
        self.misses, self.robot_t = 0, -1e9
        self.played = []
        self.stopping = False
        self.rec, self.rec_ticks = ([] if getattr(a, "record", None) else None), []

    # -- helpers --
    def clock_ok(self):
        now = self.clock.mono()
        if now - self.synced_t >= 60:
            ok = self.clock.synced()
            if ok != self.synced:
                log("clock", synced=ok)
            self.synced, self.synced_t = ok, now
        return self.synced

    def word(self):
        return self.ears.get() if self.ears else None

    def robot_ok(self):
        if self.sim:
            return True
        now = self.clock.mono()
        if now - self.robot_t >= 1.0:
            self.robot_t = now
            self.misses = 0 if daemon_state() == "running" else self.misses + 1
        return self.misses < ROBOT_MISSES

    def next_carol_id(self):
        if not self.bag:
            self.bag = random.sample(list(self.carols), len(self.carols))  # each once before any repeats
            if len(self.bag) > 1 and self.played and self.bag[-1] == self.played[-1][1]:
                self.bag.insert(0, self.bag.pop())  # never the same carol twice in a row
        return self.bag.pop()

    def audio_ok(self):
        """tools/audio_recover.py recover: the audio board answers, the speaker opens, the volume is at 100 %."""
        if self.sim or self.a.mute:
            return True
        r = subprocess.run([sys.executable, str(HERE / "audio_recover.py"), "recover"], capture_output=True, text=True)
        try:
            ok = bool(json.loads(r.stdout.strip().splitlines()[-1]).get("healthy"))
        except (ValueError, IndexError):
            ok = False
        if not ok:
            log("audio_unhealthy")
            self.led.set("ERROR", 4)
        return ok

    def senses(self, on):
        for s in {id(x): x for x in (self.ears, self.eyes) if x}.values():
            s.start() if on else s.stop()

    def show_idle(self, now):
        """Twinkle, then minutes to the next carol, twinkle, then the season's panel; round and round."""
        L = STAGE["led"]
        mono = self.clock.mono()
        panels = []
        mins = self.cal.minutes_to_next(now) if self.clock_ok() else None
        if mins is not None:
            panels.append(("NEXT", min(mins, 99)))
        season = self.cal.season(now) if self.clock_ok() else None
        if season and season[0] == "days":
            panels.append(("DAYS", season[1] * 100 + min(season[2], 99)))
        elif season:
            panels.append(("GREETING", season[1]))
        seq = [("IDLE", 0, L["idle_s"])]
        for p in panels:
            seq += [(p[0], p[1], L["panel_s"] if p[0] != "GREETING" else 3 * L["panel_s"]), ("IDLE", 0, L["idle_s"])]
        self.led_phase %= len(seq)
        if mono - self.led_phase_t >= seq[self.led_phase][2]:
            self.led_phase, self.led_phase_t = (self.led_phase + 1) % len(seq), mono
        name, arg, _ = seq[self.led_phase]
        self.led.set(name, arg)

    # -- acts --
    def perform(self, reason, strokes):
        if not self.audio_ok():
            log("carol_skipped", reason=reason, why="audio")
            return "audio"
        cid = self.next_carol_id()
        carol = self.carols[cid]
        started = self.clock.now()
        hour = started.hour
        gain = self.a.gain if getattr(self.a, "gain", None) else self.cal.gain(hour)
        log("carol_start", carol=cid, reason=reason, strokes=strokes, gain=gain)
        self.robot.wake()
        cut = None
        for k in range(strokes):  # the clock rings the hour
            self.led.set("CHIME")
            proc, _ = self.sound.play(self.bell, gain)
            t_end = self.clock.mono() + STAGE["hours"].get("chime_gap_s", 1.6)
            while self.clock.mono() < t_end:
                if self.word() == "stop":
                    cut = "word"
                self.clock.sleep(TICK_S)
            if cut:
                break
        opened = False
        if not cut:
            title = TITLES.index(cid)
            self.led.set("CAROL", title)
            if STAGE.get("star", {}).get("open_for_carols"):
                opened = self.robot.open_star()
                log("star_open", ok=opened)
            self.robot.goto(*carol.pose(0.0, opened), GOTO_FIRST_S)
            proc, t0 = self.sound.play(carol.wav, gain)
            t_sound = (t0 if t0 is not None else self.clock.mono()) + STAGE["sync"]["audio_out_s"]
            synced, offset = self.monitor is None, (first_sound_s(carol.wav, gain) if self.monitor else 0.0)
            lead, beats, bi = STAGE["sync"].get("lead_s", 0.0), self.beats.get(cid, []), 0
            while True:
                if not synced and self.clock.mono() - t0 < 2.0:  # the music clock from the speaker itself
                    onset = self.monitor.onset_after(t0)
                    if onset is not None:
                        new = onset - offset
                        log("sound_sync", delay_s=round(onset - offset - t0, 3), moved_ms=round((new - t_sound) * 1000))
                        t_sound, synced = new, True
                elif not synced:
                    synced = True
                    log("sound_sync", delay_s=None)
                t = self.clock.mono() - t_sound
                if t + lead >= carol.seconds:
                    break
                if self.word() == "stop":
                    cut = "word"
                elif SLEEP_FLAG.exists():
                    cut = "sleep"
                elif not self.robot_ok():
                    cut = "robot"
                elif self.stopping:
                    cut = "signal"
                if cut:
                    break
                frame = carol.pose(max(t + lead, 0.0), opened)
                self.robot.frame(*frame)
                if self.rec is not None and (n_tick := len(self.rec_ticks)) % 5 == 0:
                    hm, bm, am = self.robot.measure()
                    self.rec.append((round(t, 2), rel_of(frame[0], frame[2]), rel_of(hm, bm),
                                     round(math.degrees(frame[2]), 1), round(math.degrees(bm), 1),
                                     np.degrees(frame[1]).round(1).tolist(), np.degrees(am).round(1).tolist()))
                self.rec_ticks.append(0)
                while bi < len(beats) and beats[bi] <= t:
                    self.led.set("CAROL", title + 1000 * (1 + bi % 2))
                    bi += 1
                self.clock.sleep(DANCE_TICK_S)
            if proc is not None:
                self.sound.stop(proc)
            seconds = round(self.clock.mono() - t_sound, 1)
        else:
            seconds = 0.0
        if opened and cut != "robot":
            self.robot.center()  # the head centred and upright, the star closes at the top, then the head goes down (owner)
            if hasattr(self.robot, "mini"):  # how upright it really is, after it settles (owner: not quite vertical)
                self.clock.sleep(0.5)
                hm, bm, _ = self.robot.measure()
                log("centred", head=rel_of(hm, bm), body_deg=round(math.degrees(bm), 1))
            closed = self.robot.close_star()
            log("star_close", ok=closed)
        self.robot.rest()
        self.last_carol = self.clock.mono()
        self.played.append((started.strftime("%H:%M"), cid, reason, cut))
        log("carol_end", carol=cid, seconds=seconds, cut=cut, factors=carol.scales)
        self.led_phase, self.led_phase_t = 0, self.clock.mono()
        return cut

    def look(self, seconds):
        """Someone came in: she lights up and looks at them for a while, then rests."""
        self.led.set("HELLO")
        self.robot.wake()
        yaw = pitch = 0.0
        t_end = self.clock.mono() + seconds
        while self.clock.mono() < t_end:
            if self.eyes and time.monotonic() - getattr(self.eyes, "err_t", 0.0) < 1.0:
                ey, ep = self.eyes.err
                yaw += 0.0 if abs(ey) < DEADBAND_DEG else SEE_GAIN * ey * LOOK_EASE
                pitch += 0.0 if abs(ep) < DEADBAND_DEG else SEE_GAIN * ep * LOOK_EASE
                head, ant, body = rest_pose(yaw, pitch)
                self.robot.goto(head, ant, body, 0.3)
            self.clock.sleep(TICK_S * 3)
        self.robot.rest()

    # -- the loop --
    def run(self):
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "stopping", True))
        until = self.clock.now() + dt.timedelta(hours=self.a.sim_hours) if self.sim else None
        heard_t = -1e9
        try:
            while not self.stopping:
                now = self.clock.now()
                if until and now >= until:
                    return 0
                if SLEEP_FLAG.exists():
                    log("sleep_flag")
                    return 0
                if not self.robot_ok():
                    log("robot_lost")
                    return ROBOT_LOST_EXIT
                awake = self.cal.awake(now)
                if awake != self.awake:
                    self.awake = awake
                    log("day" if awake else "night")
                    self.senses(awake)
                    if not awake:
                        self.robot.rest()
                        self.led.set("SLEEP")
                if not awake:
                    self.clock.sleep(self.a.sim_tick if self.sim else 1.0)
                    continue
                word = self.word()
                present = self.eyes.present if self.eyes else None
                hour = self.cal.due(now, self.done) if self.clock_ok() else None
                mins = self.cal.minutes_to_next(now) if self.clock_ok() else None
                if hour is not None:
                    self.done.add((now.date(), hour))
                    self.perform("hour", self.cal.strokes(hour))
                elif word == "sing":
                    if self.clock.mono() - self.last_carol >= 60 * STAGE["on_demand_gap_min"]:
                        if mins is not None and mins <= STAGE["replace_hourly_within_min"]:
                            nxt = self.cal.next_carol(now)
                            self.done.add((nxt.date(), nxt.hour))  # this one stands in for the hour's
                        self.perform("asked", 0)
                    else:
                        log("asked_too_soon")
                        self.led.set("HEARD")
                        heard_t = self.clock.mono()
                elif present is not None:
                    if present and not self.was_present:
                        empty = self.clock.mono() - self.absent_since
                        if empty >= 60 * STAGE["arrival"]["empty_min"]:
                            log("arrival", empty_min=round(empty / 60))
                            self.look(STAGE["arrival"]["look_s"])
                            A = STAGE["arrival"]
                            if (A.get("carol") and self.clock.mono() - self.last_carol >= 60 * A["carol_gap_min"]
                                    and (mins is None or mins > STAGE["replace_hourly_within_min"])):
                                self.perform("arrival", 0)
                    if not present and self.was_present:
                        self.absent_since = self.clock.mono()
                    self.was_present = present
                if self.clock.mono() - heard_t > HEARD_S:
                    self.show_idle(now)
                self.clock.sleep(self.a.sim_tick if self.sim else TICK_S)
            return 0
        finally:
            self.senses(False)
            if self.monitor:
                self.monitor.close()
            self.robot.close()
            self.led.set("SLEEP")
            self.led.close()


def carol_melodies(carols):
    """{id: [(seconds, strength 1.0)]}: one stroke per melody note (tools/carol_melody.py: written scores, else the notes
    heard in the top voice). Cached in run/ for the heard ones (the written ones are quick)."""
    import carol_melody

    cache_p = RUN / "carol_melodies.json"
    try:
        cache = json.loads(cache_p.read_text())
    except (OSError, ValueError):
        cache = {}
    out = {}
    for cid, c in carols.items():
        key = f"{cid}:{c.wav.stat().st_size}:{(character.DIR / 'melodies.json').stat().st_mtime_ns}"
        if key not in cache:
            cache[key] = [(t, 1.0) for t, _, _ in carol_melody.melody_notes(cid, c.wav)]
        out[cid] = cache[key]
    RUN.mkdir(exist_ok=True)
    cache_p.write_text(json.dumps(cache))
    return out


def carol_notes(carols, min_gap_s=0.16):
    """The notes of each carol: [(seconds from the music's start, strength 0..1)], from the attacks in its own audio
    (tools/beat_map.py onset strength), at least min_gap_s apart (the antennas cannot strike faster). Cached in run/."""
    from beat_map import FPS, onsets

    cache_p = RUN / "carol_notes.json"
    try:
        cache = json.loads(cache_p.read_text())
    except (OSError, ValueError):
        cache = {}
    out = {}
    for cid, c in carols.items():
        key = f"{cid}:{c.wav.stat().st_size}:{min_gap_s}"
        if key not in cache:
            with wave.open(str(c.wav)) as w:
                rate = w.getframerate()
                x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
            env = np.asarray(onsets(x, rate), float)
            thr = np.median(env) + 2.0 * np.median(np.abs(env - np.median(env)))  # well above the background
            top = np.percentile(env, 99.5) or 1.0
            peaks = [i for i in range(1, len(env) - 1) if env[i] > thr and env[i] >= env[i - 1] and env[i] > env[i + 1]]
            notes = []
            for i in sorted(peaks, key=lambda i: -env[i]):  # strongest first, so a weak echo never hides a note
                if all(abs(i - j) / FPS >= min_gap_s for j, _ in notes):
                    notes.append((i, min(float(env[i] / top), 1.0)))
            cache[key] = [(round(i / FPS, 3), round(s, 2)) for i, s in sorted(notes)]
        out[cid] = cache[key]
    RUN.mkdir(exist_ok=True)
    cache_p.write_text(json.dumps(cache))
    return out


def carol_beats(carols):
    """Beat times (s from the music's start) of each carol, from its own audio and bpm: tools/beat_map.py, cached in run/."""
    from beat_map import FPS, onsets, track

    cache_p = RUN / "carol_beats.json"
    try:
        cache = json.loads(cache_p.read_text())
    except (OSError, ValueError):
        cache = {}
    out = {}
    for cid, c in carols.items():
        key = f"{cid}:{c.wav.stat().st_size}"
        if key not in cache:
            with wave.open(str(c.wav)) as w:
                rate = w.getframerate()
                x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
            env = onsets(x, rate)
            beats = track(env, 60.0 / (c.bpm or 100) * FPS)
            cache[key] = [round(float(b) / FPS, 3) for b in beats]
        out[cid] = cache[key]
    RUN.mkdir(exist_ok=True)
    cache_p.write_text(json.dumps(cache))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mute", action="store_true", help="same timing, no sound")
    ap.add_argument("--no-eyes", action="store_true")
    ap.add_argument("--no-ears", action="store_true")
    ap.add_argument("--sim", help="simulate from this local time (ISO), no robot, sound or LED")
    ap.add_argument("--sim-hours", type=float, default=16.0)
    ap.add_argument("--sim-tick", type=float, default=1.0)
    ap.add_argument("--events", help="simulated words, presence and clock losses (see SimSenses)")
    ap.add_argument("--play", help="play this carol now, then exit (a test with someone watching)")
    ap.add_argument("--strokes", type=int, default=1, help="--play: strokes of the bell first")
    ap.add_argument("--gain", type=float, default=None, help="--play: music level instead of the hour's (stage gain, quiet_hours)")
    ap.add_argument("--record", help="--play: write the commanded and measured head, relative to the body, 10 times a second, here")
    ap.add_argument("--first", help="--play all: start with this carol")
    a = ap.parse_args()
    tree = Tree(a)
    if a.play:
        # SIGTERM: the music stops at once, then the star closes and the head goes down before the motors go off
        # (2026-12-16: without this a stop killed the test at once and left the motors holding her mid-dance)
        signal.signal(signal.SIGTERM, lambda *_: setattr(tree, "stopping", True))
        ids = sorted(tree.carols) if a.play == "all" else a.play.split(",")
        if a.play == "all" and a.first:
            ids = [a.first] + [i for i in ids if i != a.first]
        missing = [i for i in ids if i not in tree.carols]
        if missing:
            raise SystemExit(f"no carol {missing}: {sorted(tree.carols)}")
        cut = None
        try:
            for k, cid in enumerate(ids):
                tree.bag, tree.rec, tree.rec_ticks = [cid], ([] if a.record else None), []
                cut = tree.perform("test", a.strokes if k == 0 else 0)
                if a.record:
                    out = Path(a.record if len(ids) == 1 else f"{a.record}-{cid}.json")
                    out.write_text(json.dumps({"carol": cid, "columns": "music s, commanded rel, measured rel (roll, pitch down +,"
                                               " yaw deg, x, y, z mm), body commanded, body measured deg, antennas commanded,"
                                               " antennas measured deg", "rows": tree.rec}))
                if cut or tree.stopping:
                    break
        finally:
            tree.robot.close()
            if tree.monitor:
                tree.monitor.close()
            tree.led.set("IDLE")
            tree.led.close()
        if tree.sim:
            print(json.dumps({"played": tree.played, "frames": tree.robot.frames, "outside_limits": tree.robot.outside,
                              "star_opens": tree.robot.opens, "star_closes": tree.robot.closes}))
        return 0 if cut is None else 1
    code = tree.run()
    if tree.sim:
        print(json.dumps({"played": tree.played, "frames": tree.robot.frames, "outside_limits": tree.robot.outside,
                          "star_opens": tree.robot.opens, "star_closes": tree.robot.closes,
                          "led": {k: sorted(v)[:12] for k, v in tree.led.seen.items()},
                          "peaks": {k: [round(v[0], 1), round(v[1], 1)] for k, v in tree.robot.peaks.items()}}))
    return code


if __name__ == "__main__":
    sys.exit(main())
