"""Live spoken conversation through the local realtime backend, without the official app (whose audio needs the
daemon media server, not available on this board yet). Same session as the app sends (app_session.py JSON:
instructions + greeting prompt, no tools), robot mic in, robot speaker out, LED states on the matrix.

Mic: PipeWire node matching $AUDIO_MATCH (default Reachy_Mini_Audio), downmixed to 16 kHz mono like the morning AEC
tests. Playback: the reply PCM (16 kHz int16 deltas) piped to GStreamer (fdsrc ! rawaudioparse ! pulsesink) on the
robot speaker. While Reachy's voice is playing the server receives silence instead of the mic: the server re-opens
listening as soon as it has sent a reply, long before the speaker finishes it, and the tail of Reachy's own voice
then counted as a visitor (docs/lab-notebook/m5-live.md: 14/14 turns self-interrupted). Barge-in is decided locally with the
app's own SileroVAD (audio/local_vad.py, barge-in candidate p >= 0.6): outside the first ONSET_GUARD_S of each
reply's playback (the on-chip AEC re-adapts at onset, docs/lab-notebook/m1-audio.md), after BARGE_IN_MS of candidate speech the
playback stops, the last PREROLL_MS of real mic audio and then the live mic go to the server, and any further audio
of the interrupted reply is dropped. The mic stays gated for the whole response (response.created .. last sample
played), not only while samples play: TTS is slower than real time, playback gaps re-opened the mic and the server
then cancelled the rest of the reply (live_4: "3 or 4 words"). Playback starts after PREBUFFER_S of audio or at
response.done, whichever comes first. (pw-cat 1.0.5 has no --raw: the first version used it and played nothing, docs/lab-notebook/m5-robot.md.) A player that
exits on its own is logged with its exit code, never hidden.
Before the session, tools/audio_recover.py recover makes sure the audio board answers, the speaker opens and the
master volume is 100 % (rebooting the board's chip if needed).
Privacy: nothing is recorded or logged except event metadata (times, counts, detected states). No transcripts.

Proactivity (owner 2026-10-29: a person watching quietly should not be left waiting): SILENCE_S after Reachy
finished with nobody speaking, a stage direction from proactive.json (in the language the shim detected for the visitor's
last transcript; only the code) asks the model to continue, twice; then an attention phrase and move every
ATTENTION_S, ATTENTION_MAX times, then attention moves only. Anyone speaking resets it. No camera yet: silence alone
decides (M4 presence will tell a quiet watcher from an empty doorway).
Moves (--moves): a silent Pollen emotion at each reply start, scaled (default 0.5) inside the costume; see Mover.

usage: live_talk.py SESSION_JSON [--url ws://127.0.0.1:8765/v1/realtime] [--minutes 10] [--no-greeting]
                    [--moves [--scale 0.5]]
"""

import argparse
import asyncio
import base64
import collections
import json
import math
import os
import queue
import random
import re
import urllib.request
import subprocess
import sys
import threading
import time
import traceback
import wave
from pathlib import Path

import numpy as np
from openai import AsyncOpenAI

from reachy_mini_conversation_app.audio.local_vad import SileroVAD

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "led"))
os.environ.setdefault("AUDIO_MATCH", "Reachy_Mini_Audio")
from audio_levels import node  # noqa: E402
import character  # noqa: E402

RATE = 16000
CHUNK = RATE // 50 * 2  # 20 ms of int16
BARGE_IN_MS = 700  # 400 stopped Reachy on short reactions ("ah", "sí"; owner, live_7); deliberate interruptions are longer
BARGE_GROUP_MS = 2500  # several people in view: chatter among themselves must not stop her at every word
# one visitor turn at most, then she answers what she heard: chatter has no pauses and each new sound cancels the reply being
# prepared (38 s of listening in a real test, 110 s with simulated children, docs/lab-notebook/m11-chatter.md). A judgement, to tune by ear.
LISTEN_MAX_S = 10.0
LISTEN_HOLD_S = 15.0  # how long the mic stays closed waiting for that reply
BARGE_OVER_MOVE_MS = 1000  # over a move: emotions reached 820 ms of speech-like noise, in the real room over 700 (docs/lab-notebook/m9-stage.md)
ONSET_GUARD_S = 0.8  # the board's AEC re-adapts when playback starts: Silero p 0.97 on Reachy's own voice (live_3)
PREROLL_MS = 600  # covers the BARGE_IN_MS of speech that triggered the barge-in, plus its onset
PLAYOUT_TAIL_S = 0.35  # player latency + room tail after the last sample
PREBUFFER_S = 1.0  # TTS runs ~0.8x real time here: start playback with a lead so it does not run dry (live_4)
REBUFFER_S = 1.5  # TTS is slower than real time (0.6-0.8x): after playback runs dry, hold this much before resuming ...
SENTENCE_GAP_S = 0.4  # ... or play what is held once no audio arrived for this long (the sentence ended)
SILENCE_S = 7.0  # visitor quiet this long after Reachy finished -> Reachy takes the lead (proactive.json)
ATTENTION_S = 30.0  # after the continue prompts, one attention phrase + move every ATTENTION_S ...
ATTENTION_MAX = 3  # ... at most this many, then only an attention move every ATTENTION_S until someone speaks
PROACTIVE = json.loads((character.DIR / "proactive.json").read_text())
STAGE = json.loads((character.DIR / "stage.json").read_text())  # read at each session: look and sound moments
LOOK_HZ = 10
LOOK_EASE = 0.12  # share of the way to the goal per tick: about 1 s to arrive
SEE_GAIN = 0.5  # of the camera's correction per frame (2 fps, and the head is still moving)
DEADBAND_DEG = 3.0  # someone nearly in the middle: leave the head still
HEAR_MIN_DEG = 15.0  # the mic array's direction is rough: only a voice clearly to one side turns her
HEAR_HOLD_S = 1.5  # after a heard direction the camera does not pull her back
SCAN_DEG, SCAN_S = 8.0, 14.0  # nobody in view: a slow look from side to side
BREATH_MM, BREATH_HZ = 3.0, 0.15
LISTEN_ROLL_DEG, LISTEN_ANTENNA_RAD = 6.0, 0.26  # the head tilt and raised antennas of someone listening
THINK_PITCH_DEG, THINK_ANTENNA_RAD = -4.0, 0.18  # eyes up, one antenna raised: she heard and is thinking
THINK_MAX_S = 12.0
SWAY_HOP_S = 0.05  # reachy_mini.motion.speech_tapper.HOP_MS
SWAY_LATENCY_S = 0.1  # from the player's write to the speaker
TOTAL_ROLL_MAX_DEG = 8.0  # listening tilt + sway
MOVE_TAIL_S = 0.4  # the motors settle after a move: they sounded like speech to Silero and to the server (docs/lab-notebook/m9-stage.md)
NOD_DEG, NOD_S = 6.0, 0.6
NOD_AFTER_S = 0.8  # of speech: a cough or a door gets no nod
VOICE_GAP_S = 0.7  # of quiet ends a turn for the nod (speech-to-speech reports its end only when the reply starts)
GOODBYE_QUIET_S = 10.0  # the camera says they left, and no voice for this long either
SCARE_FRESH_S, SCARE_GAP_S = 25.0, 60.0  # the laugh counts for this long; at most one scare moment this often
DANCE_FRESH_S = 12.0  # she said let's dance in this reply: the music and the dance follow it
CHEER_FRESH_S = 12.0  # she said well done in the reply that just ended
FLAP_HZ = 1.0  # the bat antennas while she talks
SHIM = "http://127.0.0.1:8092"  # backend/tts_shim.py: language of the latest transcription (lingua), no text
ROBOT_MISSES = 3  # one check per second: 3 s without a running daemon means the robot is off or unplugged
ROBOT_LOST_EXIT = 3
GEMMA = "http://127.0.0.1:8096"
MODEL_POLL_S = 2.0
MODEL_FROZEN_EXIT = 4
MODEL_STILL_S = 12.0  # Gemma working with no new token for this long is frozen (longest healthy first token: 7.6 s)
STALL_GAP_S = 4.0  # between her acts while Gemma restarts
STALL_ANSWER_S = 8.0  # time to guess a riddle before she tells it
NEW_VISITOR_S = 15.0  # nobody in view for this long, then someone: a new arrival
EMPTY_S = 45.0  # nobody in view for this long after a conversation: the visitor left, the session ends
RIDDLE_THINK_S = 20.0  # someone watching quietly: time for the riddle's answer before Reachy goes on
SHOW_FLAG = HERE.parent / "run/show"
SLEEP_FLAG = HERE.parent / "run/sleep"  # backend/sleep.sh or the Pause key: end the session, the head goes down


def speak(text, lang):
    """Reachy's voice for text the client says itself (riddles): the shim's TTS, 24 kHz int16 -> RATE int16."""
    body = json.dumps({"model": "lfm3-omni-tts", "input": text, "voice": "female", "response_format": "pcm", "verbatim": True,
                       "language": lang}).encode()
    req = urllib.request.Request(SHIM + "/v1/audio/speech", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        x = np.frombuffer(r.read(), np.int16).astype(np.float32)
    n = int(len(x) * RATE / 24000)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.int16).tobytes()


def daemon_state():
    """The robot daemon's state only (its full status holds the robot's hardware id); None if it does not answer."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/api/daemon/status", timeout=1.0) as r:
            return json.load(r).get("state")
    except (OSError, ValueError):
        return None


def heard_direction():
    """Head yaw towards a voice in degrees (left positive), from the mic array (0 left, pi/2 front, pi right), or None
    when it hears no speech."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/api/state/doa", timeout=0.5) as r:
            doa = json.load(r)
    except (OSError, ValueError):
        return None
    return math.degrees(math.pi / 2 - doa["angle"]) if doa and doa.get("speech_detected") else None


def lowpass(x, rate, cutoff=7400.0, taps=63):
    """Windowed sinc: without it, downsampling folds a clip's highs back as hiss."""
    t = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * cutoff / rate * t) * np.hamming(taps)
    return np.convolve(x, h / h.sum(), "same")


def clip_pcm(item):
    """16 kHz int16 of a sound moment's clip (MOMENT:H1 -> sounds/halloween/MOMENT_1.wav, R: robot), levelled
    against her voice by STAGE clip_gain_db, a soft limit keeping the peaks."""
    moment, code = item.split(":")
    kind = "robot" if code[0] == "R" else "halloween"
    with wave.open(str(character.DIR / "sounds" / kind / f"{moment}_{code[1:]}.wav")) as w:
        rate, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
    gain = 10 ** (STAGE.get("clip_gain_db", {}).get(item, 0.0) / 20)
    x = 32767 * np.tanh(lowpass(x, rate) * gain / 32767)
    n = int(len(x) * RATE / rate)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.int16).tobytes()


def model_progress():
    """(Gemma has a request, tokens made so far) from its slot, which answers even when it is frozen; None if it does not."""
    try:
        with urllib.request.urlopen(GEMMA + "/slots", timeout=2.0) as r:
            slot = json.load(r)[0]
    except (OSError, ValueError, IndexError):
        return None
    token = slot.get("next_token") or [{}]
    return slot.get("is_processing"), (token[0] if isinstance(token, list) else token).get("n_decoded"), slot.get("id_task")



def mood_ages():
    """Seconds since she spoke her villain laugh and since she said well done (the shim saw them in the TTS text), or None."""
    try:
        with urllib.request.urlopen(SHIM + "/v1/last_scare", timeout=1.0) as r:
            ages = json.load(r)
    except (OSError, ValueError):
        return None, None, None, None, None, None
    return (ages.get("age_s"), ages.get("cheer_age_s"), ages.get("dance_age_s"), ages.get("look_age_s"),
            ages.get("asked_age_s"), ages.get("song_age_s"))


def describe(shot, lang):
    """One sentence about a camera frame from Gemma's vision, or None. The frame goes to it on this board and no further."""
    body = json.dumps({"max_tokens": 60, "temperature": 0.3, "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + shot}},
        {"type": "text", "text": PROACTIVE["look_prompt"][lang]}]}]}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(GEMMA + "/v1/chat/completions", body,
                                                           {"Content-Type": "application/json"}), timeout=LOOK_TIMEOUT_S) as r:
            text = " ".join(json.load(r)["choices"][0]["message"]["content"].replace("*", "").split())
    except (OSError, ValueError, KeyError, IndexError):
        return None
    sentence = re.match(r"[^.!?]*[.!?]", text)
    text = (sentence.group(0) if sentence else text)[:170]
    return None if not text or LOOK_RUDE.search(text) else text


def shim_language(previous):
    """es/en/ca of the visitor's latest turn from the shim's detector, else the previous language."""
    try:
        with urllib.request.urlopen(SHIM + "/v1/last_language", timeout=1.0) as r:
            language = json.load(r).get("language")
    except (OSError, ValueError):
        return previous
    return language if language in PROACTIVE["continue"] else previous


def log(event, **kw):
    print(json.dumps({"t": time.strftime("%H:%M:%S"), "event": event, **kw}), flush=True)


class Led:
    """Matrix states through led_client.py --stdin under the system python (it has msgpack; the venvs do not).
    The helper repeats the current state every second, so the sketch's 3 s stale check stays satisfied."""

    def __init__(self):
        self.state = None
        self.proc = subprocess.Popen(["/usr/bin/python3", str(HERE.parent / "led/led_client.py"), "--stdin",
                                      "--period", "1.0"], stdin=subprocess.PIPE, text=True)

    def set(self, state, arg=0):
        self.state = state
        try:
            self.proc.stdin.write(f"{state} {arg}\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, ValueError):
            log("led_unavailable", code=self.proc.poll())

    def close(self):
        try:
            self.proc.stdin.close()
        except BrokenPipeError:
            pass
        self.proc.wait(timeout=5)


class Mover:
    """Silent Pollen emotions while Reachy talks (--moves), scaled around neutral (move_sound_trial.Scaled) so they
    stay inside the costume. One SDK client in its own thread; a request while a move plays is skipped, not queued,
    so moves never lag behind the conversation. Needs a running daemon (backend/daemon_ctl.sh start).
    Between moves (STAGE look) the same thread keeps her alive at LOOK_HZ: the head eases towards a goal set by see
    (camera), hear (mic array) or idle, breathes, tilts while listening and nods. One client, one thread: a look never
    fights a move. Angles stay within STAGE yaw_range_deg and pitch_range_deg, the range the owner approved in the costume."""

    GREETING = ["welcoming1", "welcoming2", "cheerful1"]
    TALKING = ["cheerful1", "enthusiastic1", "inquiring1", "proud1", "yes1", "understanding1", "laughing1",
               "success2", "helpful1", "oops1", "oops2", "surprised2"]  # peaks at scale 0.5 inside the head limits, antennas <= 0.46
    # without welcoming2 and enthusiastic2: most of the 15 false voices in two empty-room runs came with them
    ATTENTION = ["come1", "inquiring2", "inquiring3", "surprised1", "electric1"]
    CHEER = ["proud1", "enthusiastic1", "cheerful1"]
    MAX_S = 5.0  # longer emotions (curious1 is 11.8 s) would outlast most replies

    def __init__(self, scale):
        from dance import BeatDance
        from move_sound_trial import NEUTRAL, PAIRS, Scaled, build
        from reachy_mini import ReachyMini
        from reachy_mini.motion.recorded_move import RecordedMoves
        from reachy_mini.motion.speech_tapper import SwayRollRT
        from reachy_mini.utils import create_head_pose

        self.scale, self.Scaled, self.neutral, self.build = scale, Scaled, NEUTRAL, build
        self.pose, self.empty = create_head_pose, queue.Empty
        self.yaw, self.pitch, self.goal = 0.0, 0.0, (0.0, 0.0)
        self.tilt, self.listening, self.nod_t, self.seen_t, self.heard_t = 0.0, False, 0.0, 0.0, 0.0
        self.think, self.thinking, self.moved_t, self.flap = 0.0, False, 0.0, 0.0
        self.tapper, self.sway, self.wobble = SwayRollRT(sample_rate=RATE), collections.deque(), np.zeros(4)
        self.emotions = RecordedMoves("pollen-robotics/reachy-mini-emotions-library")
        self.mini = ReachyMini(host="localhost", connection_mode="localhost_only", media_backend="no_media")
        self.mini.enable_motors()
        self.mini.goto_target(NEUTRAL, antennas=[0.0, 0.0], duration=1.5, body_yaw=0.0)
        self.queue, self.busy = queue.Queue(maxsize=1), False
        self.dances = {f"dance:H{i}": BeatDance(d["beats"], d["steps"], d["seconds"])
                       for i, d in enumerate(PAIRS["halloween"]["dance"], 1) if "beats" in d}
        self.dance_off = False
        threading.Thread(target=self._run, daemon=True).start()

    def request(self, kind):
        names = [n for n in {"greeting": self.GREETING, "attention": self.ATTENTION, "cheer": self.CHEER}.get(kind, self.TALKING)
                 if self.emotions.get(n).duration <= self.MAX_S]
        if self.busy or self.queue.full():
            return
        self.queue.put_nowait(names[np.random.randint(len(names))])

    def noisy(self):
        return self.busy or time.monotonic() - self.moved_t < MOVE_TAIL_S

    def speak(self, pcm, at):
        """Her head sways with her voice, as in the official app (speech_tapper): pcm starts playing at monotonic time at."""
        if STAGE["look"] and STAGE.get("sway_scale"):
            hops = self.tapper.feed(np.frombuffer(pcm, np.int16).astype(np.float32) / 32768)
            self.sway.extend((at + SWAY_LATENCY_S + i * SWAY_HOP_S, hop) for i, hop in enumerate(hops))

    def hush(self):
        self.sway.clear()
        self.tapper.reset()
        self.dance_off = True  # the music was cut: no dancing to silence

    def play(self, item):
        """A sound moment's motion (MOMENT:H1); skipped, not queued, while a move plays."""
        if not self.busy and not self.queue.full():
            self.queue.put_nowait(item)

    def dance(self, item, at):
        """A dance on its clip's beats: the music's first sample leaves the speaker at monotonic time at."""
        if not self.busy and not self.queue.full():
            self.dance_off = False
            self.queue.put_nowait((item, at))

    def _dance(self, item, at):
        """The clock is the music's, not this loop's, so a late tick cannot drift off the beat. Also compares where the head
        really went: how late it follows (stage dance_lead_s makes up for it) and its real peaks, for the costume."""
        from reachy_mini.utils.rotation import Rotation as R

        dance, yaw, pitch, lead = self.dances[item], self.yaw, self.pitch, STAGE.get("dance_lead_s", 0.0)
        asked, real = [], []
        while not self.dance_off:
            t = time.monotonic() - at + lead
            if t >= dance.seconds:
                break
            p = dance.pose(t)
            rest = max(0.0, 1 - max(t, 0.0) / 0.4)  # from where she was looking
            self.mini.set_target(head=self.pose(p[3], p[4], p[5], p[0], p[1] + pitch * rest, p[2] + yaw * rest, mm=True,
                                                degrees=True), antennas=[p[6], p[7]])
            asked.append(p[:3])
            real.append(R.from_matrix(self.mini.get_current_head_pose()[:3, :3]).as_euler("xyz", degrees=True))
            time.sleep(DANCE_TICK_S)
        asked, real = np.array(asked), np.array(real)
        if len(asked) > 100:
            a, r = (x[25:] - x[25:].mean(0) for x in (asked, real))
            lags = range(0, 16)  # ticks
            lag = max(lags, key=lambda k: float((a[:len(a) - k] * r[k:]).sum()))
            log("dance", item=item, seconds=round(len(asked) * DANCE_TICK_S, 1), cut=self.dance_off,
                lag_ms=round(lag * 1000 * DANCE_TICK_S), roll=[round(float(real[:, 0].min()), 1), round(float(real[:, 0].max()), 1)],
                pitch=[round(float(real[:, 1].min()), 1), round(float(real[:, 1].max()), 1)],
                yaw=[round(float(real[:, 2].min()), 1), round(float(real[:, 2].max()), 1)])

    def _limit(self, yaw, pitch):
        """Commanded angles such that the real head, which goes past them, stays in the approved range (docs/lab-notebook/m9-stage.md)."""
        return float(np.clip(yaw, *STAGE["yaw_range_deg"])), float(np.clip(pitch, *STAGE["pitch_range_deg"]))

    def see(self, yaw, pitch):
        """The camera's correction towards the nearest person, in degrees from where the head is now."""
        now = time.monotonic()
        self.seen_t = now
        if self.busy or now - self.heard_t < HEAR_HOLD_S:
            return
        yaw, pitch = (0.0 if abs(e) < DEADBAND_DEG else SEE_GAIN * e for e in (yaw, pitch))
        self.goal = self._limit(self.yaw + yaw, self.pitch + pitch)

    def hear(self, yaw):
        if abs(yaw) >= HEAR_MIN_DEG:
            self.heard_t = time.monotonic()
            self.goal = self._limit(yaw, self.goal[1])

    def idle(self, seen):
        """Nobody to look at: a slow search if the camera says the doorway is empty, else straight ahead."""
        now = time.monotonic()
        if now - self.seen_t > GONE_LOOK_S and now - self.heard_t > HEAR_HOLD_S:
            self.goal = (SCAN_DEG * math.sin(2 * math.pi * now / SCAN_S) if seen is False else 0.0, 0.0)

    def _head(self, now=None):
        now = time.monotonic() if now is None else now
        since_nod = now - self.nod_t
        nod = NOD_DEG * math.sin(math.pi * since_nod / NOD_S) if since_nod < NOD_S else 0.0
        z = BREATH_MM * math.sin(2 * math.pi * BREATH_HZ * now)
        hop = None
        while self.sway and self.sway[0][0] <= now:
            hop = self.sway.popleft()[1]
        if hop:
            goal = STAGE["sway_scale"] * np.array([math.degrees(hop["pitch_rad"]), math.degrees(hop["yaw_rad"]),
                                                   math.degrees(hop["roll_rad"]), hop["z_mm"]])
        else:
            goal = np.zeros(4) if not self.sway else self.wobble
        self.wobble = self.wobble + (goal - self.wobble) * 0.6
        pitch, yaw, roll, dz = self.wobble
        yaw, pitch = self._limit(self.yaw + yaw, self.pitch + nod + pitch + self.think * THINK_PITCH_DEG)
        roll = float(np.clip(self.tilt * LISTEN_ROLL_DEG + roll, -TOTAL_ROLL_MAX_DEG, TOTAL_ROLL_MAX_DEG))
        return self.pose(0, 0, z + dz, roll, pitch, yaw, mm=True, degrees=True)

    def _look(self):
        self.yaw += (self.goal[0] - self.yaw) * LOOK_EASE
        self.pitch += (self.goal[1] - self.pitch) * LOOK_EASE
        self.tilt += (float(self.listening) - self.tilt) * LOOK_EASE
        self.think += (float(self.thinking) - self.think) * LOOK_EASE
        self.flap += (float(bool(self.sway)) - self.flap) * LOOK_EASE * 2
        wing = self.flap * STAGE.get("antenna_flap_rad", 0.0) * math.sin(2 * math.pi * FLAP_HZ * time.monotonic())
        lift = self.tilt * LISTEN_ANTENNA_RAD + wing
        try:
            self.mini.set_target(head=self._head(), antennas=[-lift - self.think * THINK_ANTENNA_RAD, lift])
        except Exception:  # noqa: BLE001 - robot_watch ends the session if the robot is really gone
            pass

    def _run(self):
        while True:
            try:
                name = self.queue.get(timeout=1 / LOOK_HZ)
            except self.empty:
                if STAGE["look"]:
                    self._look()
                continue
            if name is None:
                return
            self.busy = True
            try:
                if isinstance(name, tuple):
                    self._dance(*name)
                    name = name[0]
                else:
                    move = (self.build(name, self.emotions, self.scale, False)[0] if ":" in name
                            else self.Scaled(self.emotions.get(name), self.scale, None))
                    self.mini.play_move(move, initial_goto_duration=0.5, sound=False)
                self.tilt = self.think = 0.0
                self.mini.goto_target(self._head(), antennas=[0.0, 0.0], duration=0.8, body_yaw=0.0)
                log("move", name=name)
            except (Exception, asyncio.CancelledError) as e:  # noqa: BLE001 - a move failure must not end the conversation
                log("move_failed", name=name, error=type(e).__name__)  # (cancelled: the session closed during a move)
            finally:
                self.moved_t, self.busy = time.monotonic(), False

    def close(self):
        try:
            self.queue.put(None, timeout=10)
            self.mini.goto_target(self.neutral, antennas=[0.0, 0.0], duration=1.0, body_yaw=0.0)
        finally:
            self.mini.__exit__(None, None, None)


SNAP_WAIT_S = 2.5
COLOUR_FRESH_S = 3.0
COLOUR_CALL_GAP_S = 90.0  # at most one "¡Ey, tú!" in this long
COLOUR_QUIET_S = 25.0  # only to someone who has not been talking to her: in a conversation it would come from nowhere
DANCE_TICK_S = 0.02
NAMED_SONG = STAGE.get("named_song", {}).get("item")  # a song she starts by name, the Lacrimosa for the pumpkin
LONG_SONG_S = 30.0
LOOK_FRESH_S = 12.0
LOOK_ASKED_S = 6.0
LOOK_LINE = PROACTIVE["look_line"]
LOOK_TIMEOUT_S = 25.0
LOOK_RUDE = re.compile(r"\b(gord|gras|fe[oa]\b|lleig|flac|prim[oa]?\b|calv|viej|vell|fat\b|ugly|skinny|bald|old\b)", re.IGNORECASE)
GONE_LOOK_S = 2.0  # no person seen for this long: stop looking at where they were


class Eyes:
    """Anonymous presence (on unless --no-eyes): tools/presence.py --watch in its own process on the A55 cores, only while a session
    runs. seen: True, False, or None when the camera is not answering, and then silence alone decides, as without it.
    arrival: someone appeared after NEW_VISITOR_S with nobody, or was already there when the session began."""

    def __init__(self, target=None, fake=False):
        from presence import die_with_parent

        self.seen, self.arrival, self.target, self.people = None, False, target, 0
        self.shot, self.shot_ready = None, threading.Event()
        self.worn, self.worn_t = None, 0.0  # what colour the nearest person wears: said, never logged
        self.since = time.monotonic() - NEW_VISITOR_S
        watch = ["fake_visitor.py", "eyes"] if fake else ["presence.py", "--watch"]
        self.proc = subprocess.Popen(["taskset", "-c", "4-7", sys.executable, str(HERE / watch[0]), *watch[1:]],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                     preexec_fn=die_with_parent)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            state = json.loads(line)
            if "snap" in state:
                self.shot = state["snap"]
                self.shot_ready.set()
                continue
            seen = state["present"]
            if "light" in state:
                log("light", value=state["light"], boxes=state.get("boxes"))
            self.people = state.get("people", self.people)
            if "colour" in state:
                self.worn, self.worn_t = state["colour"], time.monotonic()
            if self.target and "yaw" in state:
                self.target(state["yaw"], state["pitch"])
            if seen == self.seen:
                continue
            now = time.monotonic()
            if seen and now - self.since >= NEW_VISITOR_S:
                self.arrival = True
            if self.seen is not None:
                self.since = now
            self.seen = seen
            log("presence", present=seen)
        self.seen = None
        log("presence_lost")

    def snap(self):
        """The camera's next frame as base64 PNG, or None. The camera process owns it: asked here, kept nowhere."""
        self.shot, _ = None, self.shot_ready.clear()
        try:
            self.proc.stdin.write("snap\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, ValueError, OSError):
            return None
        self.shot_ready.wait(SNAP_WAIT_S)
        shot, self.shot = self.shot, None
        return shot

    def colour(self):
        """The colour worn by whoever is in front of her now, if the camera could tell in the last seconds."""
        return self.worn if self.seen and time.monotonic() - self.worn_t < COLOUR_FRESH_S else None

    def close(self):
        self.proc.terminate()


class Player:
    """Raw 16 kHz int16 playback on the robot speaker; restartable for barge-in. mute: same timing, no sound."""

    def __init__(self, sink, mute=False, mover=None):
        self.sink, self.mute, self.proc, self.mover = sink, mute, None, mover
        self.until = 0.0  # monotonic time the queued audio ends playing
        self.started = 0.0  # monotonic time the current playback started
        self.pending = bytearray()  # held back until PREBUFFER_S (first) / REBUFFER_S (after running dry) is queued
        self.last_in = 0.0  # monotonic time audio last arrived
        self.pipe = None  # to the player's writer thread

    def playing(self):
        return time.monotonic() < self.until + PLAYOUT_TAIL_S

    def command(self):
        return ["gst-launch-1.0", "-q", "fdsrc", "fd=0", "!", "rawaudioparse", "use-sink-caps=false", "format=pcm",
                "pcm-format=s16le", f"sample-rate={RATE}", "num-channels=1", "!", "audioconvert", "!",
                "audioresample", "!", *(["fakesink", "sync=true"] if self.mute else ["pulsesink", f"device={self.sink}"])]

    def write(self, pcm):
        """Queue reply audio. Playback starts after PREBUFFER_S; when it runs dry mid-reply (TTS slower than real
        time, live_11: stops inside words), it resumes after REBUFFER_S or at the end of the sentence (poll)."""
        self.last_in = time.monotonic()
        need = PREBUFFER_S if self.proc is None else REBUFFER_S
        if (self.proc is None or self.last_in >= self.until) and len(self.pending) + len(pcm) < need * 2 * RATE:
            self.pending += pcm
            return
        if self.pending:
            pcm, self.pending = bytes(self.pending) + pcm, bytearray()
        self._play(pcm)

    def poll(self):
        """Play held audio once the TTS paused for SENTENCE_GAP_S (end of a sentence): nothing more is coming soon."""
        if self.pending and time.monotonic() - self.last_in > SENTENCE_GAP_S:
            pcm, self.pending = bytes(self.pending), bytearray()
            self._play(pcm)

    def sounding(self):
        return time.monotonic() < self.until

    @staticmethod
    def _writer(proc, pipe):
        """Writes to the player in its own thread: a long clip fills the OS pipe, and a write from the event loop then
        stopped everything for seconds, barge-in included, during every riddle."""
        try:
            while (pcm := pipe.get()) is not None:
                proc.stdin.write(pcm)
                proc.stdin.flush()
            proc.stdin.close()
        except (BrokenPipeError, ValueError, OSError):
            if proc.poll() is None or proc.returncode > 0:  # not ours: Player.stop kills it on purpose
                log("player_exited", code=proc.poll())

    def _play(self, pcm, voice=True):
        if self.proc is not None and self.proc.poll() is not None:
            log("player_exited", code=self.proc.returncode)
            self.proc = None
        if self.proc is None:
            self.proc = subprocess.Popen(self.command(), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
            self.pipe = queue.SimpleQueue()
            threading.Thread(target=self._writer, args=(self.proc, self.pipe), daemon=True).start()
        now = time.monotonic()
        if not self.playing():
            self.started = now
        if self.mover and voice:
            self.mover.speak(pcm, max(now, self.until))
        self.until = max(now, self.until) + len(pcm) / (2 * RATE)
        self.pipe.put(pcm)

    def finish(self):
        """Play what is held back, then let queued audio play out (close stdin: EOS, the pipeline drains, exits)."""
        if self.pending:
            pcm, self.pending = bytes(self.pending), bytearray()
            self._play(pcm)
        if self.proc is not None:
            self.pipe.put(None)
        self.proc = None

    def clip(self, pcm):
        """A sound moment: plays at once, her head leaves it to the moment's move."""
        self._play(pcm, voice=False)
        self.finish()

    def stop(self):
        self.until = 0.0
        self.pending = bytearray()
        if self.mover:
            self.mover.hush()
        if self.proc is not None:
            self.pipe.put(None)
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait()
        self.proc = None


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("session")
    p.add_argument("--url", default="ws://127.0.0.1:8765/v1/realtime")
    p.add_argument("--minutes", type=float, default=10.0)
    p.add_argument("--no-greeting", dest="greeting", action="store_false")
    p.add_argument("--moves", action="store_true", help="silent emotions while Reachy talks (needs the daemon)")
    p.add_argument("--scale", type=float, default=0.5)
    p.add_argument("--no-eyes", dest="eyes", action="store_false", help="no camera: silence alone decides the proactive talk")
    p.add_argument("--mute", action="store_true", help="everything but the sound, for night tests")
    p.add_argument("--fake-visitor", action="store_true", help="tools/fake_visitor.py instead of mic and camera, with --mute")
    a = p.parse_args()
    assert 0 < a.scale <= 1.0, "scale must be in (0, 1]"
    assert a.mute or not a.fake_visitor, "the simulated visitor is for muted runs"
    session = json.loads(Path(a.session).read_text())
    led = Led()
    led.set("LOADING")
    audio = subprocess.run([sys.executable, str(HERE / "audio_recover.py"), "recover"], capture_output=True, text=True)
    state = json.loads(audio.stdout.strip().splitlines()[-1]) if audio.stdout.strip() else {}
    log("audio_check", healthy=state.get("healthy"), actions=state.get("actions"), seconds=state.get("seconds"))
    if not state.get("healthy"):
        led.set("ERROR", 4)
        log("audio_unrecoverable")
        await asyncio.sleep(3)
        led.close()
        return
    mover = Mover(a.scale) if a.moves else None
    robot = {"lost": False, "model_frozen": False}
    log("moves", enabled=a.moves, scale=a.scale if a.moves else None)
    player = Player(node("alsa_output"), a.mute, mover)
    eyes = Eyes(mover.see if mover and STAGE["look"] else None, a.fake_visitor) if a.eyes else None
    a.greeting = a.greeting and not eyes  # with the camera she greets who arrives, not an empty doorway at start-up
    clips = {item: clip_pcm(item) for items in STAGE["moments"].values() for item in items}
    mic = subprocess.Popen([sys.executable, str(HERE / "fake_visitor.py"), "mic"] if a.fake_visitor else
                           ["gst-launch-1.0", "-q", "pulsesrc", f"device={node('alsa_input')}", "!", "audioconvert",
                            "!", "audioresample", "!", f"audio/x-raw,format=S16LE,rate={RATE},channels=1", "!",
                            "fdsink", "fd=1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    base = a.url.removesuffix("/realtime")
    client = AsyncOpenAI(base_url=base.replace("ws://", "http://"), websocket_base_url=base, api_key="local")
    t_end = time.monotonic() + a.minutes * 60
    try:
        async with client.realtime.connect(model="local") as conn:
            await conn.session.update(session={
                "type": "realtime", "instructions": session["instructions"],
                "audio": {"input": {"format": {"type": "audio/pcm", "rate": None},
                                    "transcription": {"model": "gpt-4o-transcribe"},
                                    "turn_detection": {"type": "server_vad", "interrupt_response": True}},
                          "output": {"format": {"type": "audio/pcm", "rate": None}}},
            })
            log("session_open")
            led.set("IDLE")
            if a.greeting:
                await conn.conversation.item.create(item={"type": "message", "role": "user", "content": [
                    {"type": "input_text", "text": session["greeting"]}]})
                await conn.response.create()
                led.set("THINKING")

            vad = SileroVAD()
            preroll = collections.deque(maxlen=(PREROLL_MS + BARGE_OVER_MOVE_MS - BARGE_IN_MS) // 20)
            dropped = set()  # response ids interrupted locally: ignore their remaining audio
            current = {"response": None, "active": False, "greeting": a.greeting,  # greeting: gated until generated
                       "speaking": False, "last": time.monotonic(), "lang": "es", "nudges": 0, "kind": "talking",
                       "talked": False, "bye": False, "scare": False, "scare_t": -SCARE_GAP_S,
                       "audio": False, "voice_t": None,  # voice_t: last mic frame the local VAD called speech
                       "over_move": False, "pending_t": None, "replies": 0,  # pending_t: a visitor's turn awaits its reply
                       "stalling": False,  # Gemma is restarting: she performs and does not listen
                       "colour_t": -COLOUR_CALL_GAP_S,
                       "show": 0, "song_done": -60.0, "look": False, "looking": False, "look_done": -LOOK_FRESH_S,  # she said she would look
                       "dance": False,  # she said let's dance: music and dance when her voice ends
                       "turn_t": None, "capped": False}  # turn_t: this visitor turn began; capped: LISTEN_MAX_S ended it
            dance_bag = []
            arrivals, attentions, colour_calls = {}, {}, {}  # per session: each opening once before any repeat

            async def send(pcm):
                await conn.input_audio_buffer.append(audio=base64.b64encode(pcm).decode())

            async def send_mic():
                loop = asyncio.get_running_loop()
                candidate_ms, gated_by_move = 0, False
                silence = bytes(CHUNK)
                while time.monotonic() < t_end:
                    pcm = await loop.run_in_executor(None, mic.stdout.read, CHUNK)
                    if not pcm:
                        log("mic_closed")
                        return
                    if current["greeting"] or current["show"]:
                        await send(silence)
                        continue
                    # her motors sound like speech (13 false visitors in 80 min, docs/lab-notebook/m9-stage.md): during a move the server
                    # gets silence, as during her voice, and someone talking over it comes through by barge-in
                    moving = bool(mover) and mover.noisy()
                    current["over_move"] = current["over_move"] and moving
                    playing = current["active"] or player.playing() or (moving and not current["over_move"])
                    if current["stalling"]:
                        await send(silence)
                        continue
                    turn_t = current["turn_t"]
                    if turn_t and time.monotonic() - turn_t > LISTEN_MAX_S:
                        if not current["capped"]:
                            current["capped"] = True
                            led.set("THINKING")
                            log("listen_cap")
                        if time.monotonic() - turn_t < LISTEN_MAX_S + LISTEN_HOLD_S:
                            await send(silence)  # the end of the turn: nothing more cancels the reply
                            continue
                        current.update(turn_t=None, capped=False)  # no reply came: back to listening
                    vad.process(np.frombuffer(pcm, np.int16), RATE, detect_barge_in=playing)
                    if not playing and vad.speech_probability >= 0.5:
                        current["voice_t"] = time.monotonic()
                    if not playing:
                        candidate_ms = 0
                        current["capped"] = False
                        if gated_by_move and not current["over_move"]:
                            preroll.clear()  # that was her motors, and in one burst it reads as speech (docs/lab-notebook/m9-stage.md)
                        while not current["over_move"] and len(preroll) > PREROLL_MS // 20:
                            preroll.popleft()
                        gated_by_move = False
                        if preroll:
                            for held in preroll:
                                await send(held)
                            preroll.clear()
                        await send(pcm)
                        continue
                    gated_by_move = moving
                    preroll.append(pcm)
                    in_onset = time.monotonic() - player.started < ONSET_GUARD_S
                    candidate_ms = candidate_ms + 20 if vad.barge_in_candidate and not in_onset else 0
                    over_move = moving and not (current["active"] or player.playing())
                    needed = BARGE_OVER_MOVE_MS if over_move else BARGE_GROUP_MS if eyes and eyes.people > 1 else BARGE_IN_MS
                    if candidate_ms >= needed and not current["capped"]:  # after a cut turn it is chatter: she finishes
                        while not over_move and len(preroll) > PREROLL_MS // 20:
                            preroll.popleft()
                        if current["response"]:
                            dropped.add(current["response"])
                        current["active"] = False  # the mic must reach the server now (live_6: 4 barge-ins, words lost)
                        # the visitor is speaking: no proactive prompt now (live_8: one fired on top of a barge-in)
                        current.update(speaking=True, last=time.monotonic(), nudges=0, over_move=over_move)
                        player.stop()
                        led.set("LISTENING")
                        log("barge_in", p=round(vad.speech_probability, 2), over_move=over_move)
                        candidate_ms = 0
                        continue  # next loop iteration is "not playing": preroll goes out first
                    await send(silence)

            async def receive():
                t_user_done = None
                async for ev in conn:
                    if ev.type == "input_audio_buffer.speech_started":
                        current.update(speaking=True, last=time.monotonic(), nudges=0)
                        current["turn_t"] = current["turn_t"] or time.monotonic()
                        player.stop()
                        led.set("LISTENING")
                        current["talked"] = True
                        log("visitor_speaking")
                    elif ev.type == "input_audio_buffer.speech_stopped":
                        t_user_done = time.monotonic()
                        current.update(speaking=False, last=t_user_done)
                        led.set("THINKING")
                        log("visitor_stopped")
                    elif ev.type == "conversation.item.input_audio_transcription.completed":
                        current["lang"] = await asyncio.get_running_loop().run_in_executor(
                            None, shim_language, current["lang"])
                        log("transcribed", chars=len(ev.transcript), lang=current["lang"])
                    elif ev.type == "response.created":
                        if current["stalling"]:  # speech-to-speech retrying on the frozen model: left active, she stayed mute
                            dropped.add(ev.response.id)
                            continue
                        current["response"], current["active"], current["audio"] = ev.response.id, True, False
                        current["last"] = time.monotonic()
                    elif ev.type == "response.output_audio.delta":
                        if ev.response_id in dropped or current["stalling"]:
                            continue
                        if not current["audio"]:
                            current["audio"] = True
                            # after_voice_end_s: from the visitor's last voiced mic frame (local VAD), the wait the
                            # visitor hears. after_visitor_s (from speech_stopped) leaves out the hearing time:
                            # speech-to-speech sends speech_stopped only when the reply starts (docs/lab-notebook/m6-models.md).
                            now = time.monotonic()
                            log("reply_audio_start", after_visitor_s=round(now - t_user_done, 2) if t_user_done else None,
                                after_voice_end_s=round(now - current["voice_t"], 2)
                                if t_user_done and current["voice_t"] else None)
                            t_user_done = None  # a later prompted reply (silence, riddle) is not a visitor turn
                            current["pending_t"] = current["turn_t"] = None
                            kind = "greeting" if current["greeting"] else current["kind"]
                            current["replies"] += 1
                            # while she talks her head follows her voice and stays on the visitor: an emotion only now and then
                            _, _, dance, look_age, *_ = await asyncio.get_running_loop().run_in_executor(None, mood_ages)
                            current["dance"] = kind == "talking" and dance is not None and dance < DANCE_FRESH_S
                            current["look"] = (kind == "talking" and look_age is not None and look_age < LOOK_FRESH_S
                                               and time.monotonic() - current["look_done"] > LOOK_FRESH_S)
                            if mover and not current["dance"] and not current["look"] and (kind != "talking" or not STAGE.get("sway_scale")
                                          or (current["replies"] - 1) % STAGE.get("talk_emotion_every", 1) == 0):
                                mover.request(kind)
                        player.write(base64.b64decode(ev.delta))
                    elif ev.type == "response.done":
                        if ev.response.id in dropped or current["stalling"]:
                            continue  # interrupted locally: its playback is already stopped
                        current["greeting"] = current["active"] = False  # playback gating covers the rest
                        current.update(last=max(time.monotonic(), player.until), kind="talking")
                        age, cheer, _, look_age, *_ = await asyncio.get_running_loop().run_in_executor(None, mood_ages)
                        current["look"] = current["look"] or (look_age is not None and look_age < LOOK_FRESH_S
                                                              and time.monotonic() - current["look_done"] > LOOK_FRESH_S)
                        current["scare"] = age is not None and age < SCARE_FRESH_S
                        if mover and cheer is not None and cheer < CHEER_FRESH_S:
                            mover.request("cheer")
                        # with Gemma hearing the audio itself there is no transcript: the shim then reports the
                        # language of the reply it just spoke
                        current["lang"] = await asyncio.get_running_loop().run_in_executor(
                            None, shim_language, current["lang"])
                        player.finish()
                        log("reply_done", playout_left_s=round(max(0.0, player.until - time.monotonic()), 2))
                        asyncio.get_running_loop().call_later(
                            max(0.0, player.until - time.monotonic()),
                            lambda: led.state in ("SPEAKING", "THINKING") and not current["active"]
                            and not current["speaking"] and led.set("IDLE"))
                    elif ev.type == "error":
                        message = str(getattr(ev.error, "message", ev.error))[:120]
                        log("server_error", message=message)

            async def pacer():
                """Every 0.1 s: release held audio at sentence ends; the LED shows SPEAKING only while sound plays
                and THINKING while a reply waits for the TTS (live_11: talking face over silence)."""
                while time.monotonic() < t_end:
                    await asyncio.sleep(0.1)
                    player.poll()
                    if ((current["active"] and current["audio"]) or player.sounding()) and led.state in ("SPEAKING", "THINKING"):
                        want = "SPEAKING" if player.sounding() else "THINKING"
                        if led.state != want:
                            led.set(want)

            riddles = {lang: [] for lang in PROACTIVE["riddles"]}  # per session: each riddle once before any repeat

            async def say_riddle(lang):
                """Reachy says a riddle from proactive.json itself (the model invents ones without sense, and
                answers a riddle given in a stage direction as if the visitor had asked it). It goes into the
                conversation as Reachy's words with the solution in brackets (never spoken), so the model can tell
                a right guess or give the answer."""
                riddles[lang] = riddles[lang] or random.sample(PROACTIVE["riddles"][lang], len(PROACTIVE["riddles"][lang]))
                riddle, answer = riddles[lang].pop()
                said = PROACTIVE["riddle_intro"][lang] + riddle
                await conn.conversation.item.create(item={"type": "message", "role": "assistant", "content": [
                    {"type": "output_text", "text": f"{said} ({PROACTIVE['solution'][lang]}: {answer}.)"}]})
                led.set("THINKING")
                pcm = await asyncio.get_running_loop().run_in_executor(None, speak, said, lang)
                if current["speaking"] or current["active"]:
                    return None  # the visitor spoke meanwhile: their turn wins
                if mover:
                    mover.request("talking")
                player.write(pcm)
                player.finish()
                current["last"] = max(time.monotonic(), player.until)
                log("riddle", lang=lang, audio_s=round(len(pcm) / (2 * RATE), 2))
                asyncio.get_running_loop().call_later(
                    max(0.0, player.until - time.monotonic()),
                    lambda: led.state in ("SPEAKING", "THINKING") and not current["active"]
                    and not current["speaking"] and led.set("IDLE"))
                return answer

            def rotate(used, lang, options):
                """One of the options, each once before any repeat: the model opens every line alike if told the same."""
                used[lang] = used.get(lang) or random.sample(options, len(options))
                return used[lang].pop()

            async def moment(kind):
                """A sound and its move (owner option 2), through the same player as her voice, so the echo canceller,
                the mic gating and barge-in all apply. Seconds of sound, or 0 if there is nothing to play."""
                if not (mover and STAGE["moments_on"] and STAGE["moments"].get(kind)):
                    return 0
                if kind == "dance":
                    if not dance_bag:  # every song once before any comes back
                        dance_bag.extend(random.sample(STAGE["moments"][kind], len(STAGE["moments"][kind])))
                    item = dance_bag.pop()
                    if len(clips[item]) / (2 * RATE) > LONG_SONG_S and not current["show"]:
                        current["show"] = 1  # too special to be cut: the mic stays shut to its end
                    for _ in range(20):  # a talking move on its way out: the dance starts with the music, not 10 s of nothing
                        if not mover.busy:
                            break
                        await asyncio.sleep(0.1)
                    if item in mover.dances:
                        mover.dance(item, time.monotonic() + STAGE.get("dance_audio_s", 0.3))
                    else:
                        mover.play(item)
                else:
                    item = random.choice(STAGE["moments"][kind])
                    mover.play(item)
                player.clip(clips[item])
                log("moment", kind=kind, item=item)
                seconds = len(clips[item]) / (2 * RATE)
                if kind == "dance":
                    led.set("DANCING")
                    asyncio.get_running_loop().call_later(seconds, lambda: led.state == "DANCING" and led.set("IDLE"))
                return seconds

            async def gestures():
                """Lean in while a voice is heard, nod when it stops, turn towards it if it comes from one side. From the
                local VAD: speech-to-speech only reports the end of speech when the reply starts, 3 s too late to show
                she heard."""
                began, ticks = None, 0
                while time.monotonic() < t_end:
                    await asyncio.sleep(0.1)
                    ticks += 1
                    now = time.monotonic()
                    voice = current["voice_t"]
                    hearing = voice is not None and now - voice < VOICE_GAP_S and not player.playing()
                    if hearing and began is None:
                        began = now
                    elif not hearing and began is not None:
                        if now - began - VOICE_GAP_S >= NOD_AFTER_S:
                            mover.nod_t = current["pending_t"] = now
                        began = None
                    mover.listening = hearing
                    pending = current["pending_t"]
                    mover.thinking = pending is not None and now - pending < THINK_MAX_S and not player.playing()
                    if hearing and ticks % 3 == 0:
                        direction = await asyncio.get_running_loop().run_in_executor(None, heard_direction)
                        if direction is not None:
                            mover.hear(direction)

            async def proactive():
                """Visitor quiet for SILENCE_S after Reachy finished: Reachy continues (len(continue) prompts),
                then tries to catch attention every ATTENTION_S (ATTENTION_MAX phrases, then moves only).
                Anyone speaking resets it. With the camera: an arrival gets a greeting, someone watching quietly gets the
                conversation (never the attention phrases), and an empty doorway only the attention phrases and moves.
                Without the camera silence alone decides."""
                while time.monotonic() < t_end:
                    await asyncio.sleep(0.5)
                    if current["stalling"]:
                        continue
                    now = time.monotonic()
                    busy = current["greeting"] or current["active"] or current["speaking"] or player.playing()
                    if current["speaking"] and now - current["last"] > 30:
                        current["speaking"] = False  # a lost speech_stopped must not block this forever
                    n_continue = len(PROACTIVE["continue"]["es"])
                    if mover:
                        mover.idle(eyes.seen if eyes else None)
                    if eyes and led.state in ("IDLE", "SEEKING"):
                        led.set("SEEKING" if eyes.seen is False else "IDLE")
                    if eyes and eyes.seen:
                        current["bye"] = False
                    if SHOW_FLAG.exists():  # every song once, in order, or the one named in it, the mic shut: run/show
                        one = SHOW_FLAG.read_text().strip()
                        SHOW_FLAG.unlink(missing_ok=True)
                        if mover and STAGE["moments"].get("dance"):
                            dance_bag[:] = [one] if one in clips else STAGE["moments"]["dance"][::-1]
                            current["show"] = len(dance_bag) + 1
                            log("show", songs=len(dance_bag))
                    if current["show"]:
                        if not busy and not mover.busy:
                            current["show"] -= 1
                            if current["show"]:
                                current["last"] = now + await moment("dance")
                        continue
                    asked, song = (await asyncio.get_running_loop().run_in_executor(None, mood_ages))[4:]
                    if (song is not None and song < LOOK_ASKED_S and now - current["song_done"] > 30 and mover
                            and NAMED_SONG in clips and not current["greeting"]):
                        current.update(song_done=now, dance=False, look=False)  # «baila Lacrimosa»: asked for by name
                        player.stop()
                        dance_bag.append(NAMED_SONG)
                        current["show"] = 2
                        log("song_asked", item=NAMED_SONG)
                        continue
                    if (asked is not None and asked < LOOK_ASKED_S and now - current["look_done"] > LOOK_FRESH_S
                            and not current["greeting"]):
                        # Whisper heard the question: at once, not at the end of the turn. In a talking room that end
                        # came with the 10 s cap, past the request's age, and two of three questions got nothing
                        player.stop()
                        await look(say=True)
                        continue
                    if current["look"] and not busy:
                        current["look"] = False
                        await look()
                        continue
                    if current["dance"] and not busy:
                        current["dance"] = False
                        current["last"] = now + await moment("dance")
                        continue
                    if current["scare"] and not busy:
                        current["scare"] = False
                        if now - current["scare_t"] >= SCARE_GAP_S:
                            current["scare_t"] = now
                            current["last"] = now + await moment("scare")
                            continue
                    heard_s = now - (current["voice_t"] or 0.0)
                    if (eyes and eyes.seen is False and current["talked"] and not current["bye"] and not busy
                            and heard_s > GOODBYE_QUIET_S):
                        current["bye"] = True
                        current["last"] = now + await moment("goodbye")
                        continue
                    if eyes and eyes.arrival and current["speaking"]:
                        eyes.arrival = False  # they spoke first: their turn wins
                    if eyes and eyes.arrival and not busy:  # busy: it waits, someone who arrives mid-sentence is still greeted
                        eyes.arrival = False
                        if eyes.seen:
                            current.update(nudges=0, last=now, kind="talking", talked=True)  # talked: a visit, spoken or not
                            led.set("GREETING")
                            # the model starts with the sound, not after it: the clip fills the wait for her voice
                            clip_s = await moment("greeting")
                            loop = asyncio.get_running_loop()
                            loop.call_later(clip_s, lambda: led.state == "GREETING" and led.set("THINKING"))
                            lang, group = current["lang"], eyes.people > 1
                            text = rotate(arrivals, lang, PROACTIVE["arrival_group" if group else "arrival"][lang])
                            await direction(text, lang)
                            log("arrival", people=eyes.people, said=text.startswith("say:"))
                            continue
                    seen = eyes.seen if eyes else None
                    if seen is False and current["nudges"] < n_continue:
                        current["nudges"] = n_continue
                    elif seen and current["nudges"] >= n_continue and now - current["last"] >= RIDDLE_THINK_S:
                        current["nudges"] = 0
                    wait = SILENCE_S if current["nudges"] < n_continue else ATTENTION_S
                    if busy or now - current["last"] < wait:
                        continue
                    n = current["nudges"]
                    current["nudges"] += 1
                    current["last"] = now
                    if n >= n_continue + ATTENTION_MAX:
                        if (n - n_continue) % STAGE.get("attention_sound_every", 2) or not await moment("attention"):
                            if mover:
                                mover.request("attention")
                            log("attention_move")
                        continue
                    kind, i = ("continue", n) if n < n_continue else ("attention", 0)
                    current["kind"] = "attention" if kind == "attention" else "talking"
                    worn = eyes.colour() if eyes and n == 0 and heard_s > COLOUR_QUIET_S else None
                    if worn and now - current["colour_t"] >= COLOUR_CALL_GAP_S:
                        current["colour_t"] = now
                        lang = current["lang"]
                        call = rotate(colour_calls, lang, PROACTIVE["colour_call"][lang])
                        await direction("say:" + call.format(PROACTIVE["colours"][lang][worn]), lang)
                        if mover:
                            mover.request("attention")
                        log("colour_call", lang=lang)  # which colour stays out of the log
                        continue
                    text = (rotate(attentions, current["lang"], PROACTIVE["attention"][current["lang"]]) if kind == "attention"
                            else PROACTIVE[kind][current["lang"]][i])
                    if text == "{riddle}":
                        await say_riddle(current["lang"])
                        continue
                    led.set("THINKING")
                    await direction(text, current["lang"])
                    log("nudge", kind=kind, n=n, lang=current["lang"], said=text.startswith("say:"))

            async def robot_watch():
                """The power button or an unplugged USB cable cut the motors, not the USB-powered mic and speaker,
                so Reachy kept talking (owner 2026-10-30). The daemon's state goes to error at once: end the session
                with ROBOT_LOST_EXIT for supervisor.sh, which shows WAIT_ROBOT until the robot answers again."""
                misses = 0
                while time.monotonic() < t_end:
                    await asyncio.sleep(1.0)
                    if SLEEP_FLAG.exists():
                        log("sleep_requested")
                        return
                    state = await asyncio.get_running_loop().run_in_executor(None, daemon_state)
                    misses = 0 if state == "running" else misses + 1
                    if misses >= ROBOT_MISSES:
                        robot["lost"] = True
                        log("robot_lost", state=state)
                        return

            async def line(text, lang):
                """She says something by herself, with no model, after any clip still playing. Seconds of speech."""
                pcm = await asyncio.get_running_loop().run_in_executor(None, speak, text, lang)
                await asyncio.sleep(max(0.0, player.until - time.monotonic()))
                player.write(pcm)
                player.finish()
                current["last"] = max(time.monotonic(), player.until)
                asyncio.get_running_loop().call_later(
                    max(0.0, player.until - time.monotonic()),
                    lambda: led.state in ("SPEAKING", "THINKING") and not current["active"]
                    and not current["speaking"] and led.set("IDLE"))
                return len(pcm) / (2 * RATE)

            async def look(say=False):
                """«¿Qué ves?»: one frame, one sentence from Gemma, said word for word. The matrix shows the big eye while
                it works. say: Whisper caught the question, so her line comes from here, while the shim drops Gemma's. What
                she saw stays out of the log; the frame is gone when this returns."""
                loop = asyncio.get_running_loop()
                lang, t0 = current["lang"], time.monotonic()
                led.set("LOOKING")
                current.update(look=False, looking=True)
                try:
                    if say:
                        loop.create_task(line(LOOK_LINE[lang], lang))
                    shot = await loop.run_in_executor(None, eyes.snap) if eyes else None
                    text = await loop.run_in_executor(None, describe, shot, lang) if shot else None
                finally:
                    current["looking"] = False
                    current["look_done"] = time.monotonic()
                log("look", seconds=round(time.monotonic() - t0, 1), shot=shot is not None, described=text is not None,
                    said_line=say)
                await asyncio.sleep(max(0.0, player.until - time.monotonic()))
                led.set("SPEAKING")  # even with someone talking: in a noisy room waiting for quiet meant never answering
                await direction("say:" + (text or PROACTIVE["look_fail"][lang]), lang)

            async def direction(text, lang):
                """A stage direction for the model, or a 'say:' line of proactive.json, spoken word for word and kept in
                the conversation as hers."""
                if text.startswith("say:"):
                    await conn.conversation.item.create(item={"type": "message", "role": "assistant", "content": [
                        {"type": "output_text", "text": text[4:]}]})
                    await line(text[4:], lang)
                    return
                await conn.conversation.item.create(item={"type": "message", "role": "user", "content": [
                    {"type": "input_text", "text": text}]})
                await conn.response.create()

            async def stall():
                """Gemma froze: only Gemma restarts, about a minute, and her voice and this session stay up. She apologises
                and keeps the doorway entertained with riddles she solves herself, moves and sounds; the conversation
                goes on afterwards. False if the restart failed."""
                loop = asyncio.get_running_loop()
                t0 = time.monotonic()
                current.update(stalling=True, active=False, speaking=False, greeting=False, pending_t=None, turn_t=None,
                               capped=False)
                player.stop()
                led.set("THINKING")
                restart = await asyncio.create_subprocess_exec(str(HERE.parent / "backend/stack_ctl.sh"), "restart-gemma",
                                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                lang = current["lang"]
                acts, solution, next_t = 0, None, time.monotonic() + await line(PROACTIVE["stall"]["sorry"][lang], lang) + STALL_GAP_S
                ended = loop.create_task(restart.wait())
                while not ended.done():
                    await asyncio.wait([ended], timeout=0.5)
                    now = time.monotonic()
                    if now < next_t or player.playing():
                        continue
                    if solution:
                        said, solution = await line(PROACTIVE["stall"]["answer"][lang].format(solution), lang), None
                        next_t = time.monotonic() + said + STALL_GAP_S
                    elif acts % 2:
                        said = await moment("attention")
                        if not said and mover:
                            mover.request("attention")
                        next_t, acts = time.monotonic() + said + STALL_GAP_S, acts + 1
                    else:
                        solution, acts = await say_riddle(lang), acts + 1
                        next_t = max(player.until, time.monotonic()) + STALL_ANSWER_S
                ok = restart.returncode == 0
                while player.playing():
                    await asyncio.sleep(0.2)
                log("model_back" if ok else "model_restart_failed", seconds=round(time.monotonic() - t0, 1))
                if current["response"]:
                    dropped.add(current["response"])  # the reply the freeze cut: whatever is left of it stays out
                current.update(stalling=False, active=False, speaking=False, nudges=0, last=time.monotonic(), kind="talking")
                led.set("IDLE")
                return ok

            async def model_watch():
                """Gemma froze on 2026-10-30 (20:13, 21:00) and at 00:27 with nothing but text requests: waiting on the NPU
                for good, cause unknown (docs/lab-notebook/m10-freeze.md). Its slot is watched directly, as speech-to-speech says nothing
                until it has audio. stall() restarts it; if that fails, MODEL_FROZEN_EXIT asks supervisor.sh to restart
                the models."""
                seen, still_t = None, time.monotonic()
                while time.monotonic() < t_end:
                    await asyncio.sleep(MODEL_POLL_S)
                    state = await asyncio.get_running_loop().run_in_executor(None, model_progress)
                    now = time.monotonic()
                    if state != seen or (state and not state[0]) or current["looking"]:  # a picture takes it longer
                        seen, still_t = state, now
                    elif now - still_t > MODEL_STILL_S:
                        log("model_frozen", still_s=round(now - still_t, 1), answers=state is not None)
                        if not await stall():
                            robot["model_frozen"] = True
                            return
                        seen, still_t = None, time.monotonic()

            async def visitor_gone():
                """Nobody in view for EMPTY_S after a conversation: the session ends, which drops the visitor's history
                (AGENTS.md privacy), and supervisor.sh starts the next one."""
                while time.monotonic() < t_end:
                    await asyncio.sleep(1.0)
                    now = time.monotonic()
                    heard = current["voice_t"] or 0.0  # someone the camera cannot see (dark, out of frame) is still there
                    if (current["talked"] and eyes.seen is False and now - max(eyes.since, heard) > EMPTY_S
                            and not current["speaking"] and not current["active"] and not player.playing()
                            and not current["stalling"]):
                        log("visitor_gone")
                        return

            tasks = [send_mic(), receive(), proactive(), pacer(), model_watch()] + ([robot_watch()] if mover else [])
            tasks += [visitor_gone()] if eyes else []
            tasks += [gestures()] if mover and STAGE["look"] else []
            done, pending = await asyncio.wait([asyncio.create_task(c) for c in tasks],
                                               return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
    finally:
        player.stop()
        mic.kill()
        if eyes:
            eyes.close()
        if mover and not robot["lost"]:  # with the robot gone, its goto would only wait for a timeout
            mover.close()
        led.set("IDLE")
        led.close()
        log("session_closed")
        if robot["lost"]:
            sys.stdout.flush()
            os._exit(ROBOT_LOST_EXIT)  # the SDK client's threads would keep waiting for the robot
        if robot["model_frozen"]:
            sys.stdout.flush()
            os._exit(MODEL_FROZEN_EXIT)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception:  # noqa: BLE001 - the SDK client's threads would keep a dead session alive, and the supervisor waiting
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
