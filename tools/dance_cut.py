"""Cut the dance clips, map their beats and write each song's choreography, in the order that keeps a live session safe.

Only a few seconds of each piece are read (a span for a long song). Clips, then the character's move_sounds.json, then its stage.json, each replaced at once:
a session starting at any point finds a consistent set. Prints a table of limits and of how well the head lands on the
beats (calculated, from the plan; run with --write to change anything).

usage: dance_cut.py MUSIC_DIR [--write]
"""

import hashlib
import json
import os
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import beat_map as B  # noqa: E402
import dance as D  # noqa: E402
import character  # noqa: E402

RATE, TARGET_S = 24000, 10.0
LEVEL_DB, PEAK_DB, VOICE_DB = -18.0, -1.0, -14.0
LEAD_S, FADE_S = 0.35, 0.6
GAIN_MAX_DB = 6.0
HALF_BPM = 140.0
SLOW = set()
SLOW_PULSE_S = (1.4, 2.6)  # Lacrimosa, 12/8: about 30 bars in 233 s, so about 2 s a dotted crotchet, the pulse a head can sway to
LONG_FADE_S = 2.5

# number, piece (null: the clip already there), candidate starts in s or a fixed span, beats a step, steps, what it is
PLAN = json.loads((character.DIR / "songs.json").read_text())


def read(path, start=None, seconds=None):
    with wave.open(str(path)) as w:
        rate = w.getframerate()
        if start is not None:
            w.setpos(min(int(start * rate), w.getnframes() - 1))
        n = w.getnframes() if seconds is None else int(seconds * rate)
        return rate, np.frombuffer(w.readframes(n), np.int16).astype(np.float32) / 32768


def beats_of(x, rate):
    env = B.onsets(x, rate)
    period, pulse = B.tempo(env)
    if period is None:
        return env, None, 0.0, 0.0, 1.0
    beats = B.track(env, period)
    gaps = np.diff(beats)
    return env, beats, pulse, B.contrast(env, beats), float(gaps.std() / gaps.mean())


def whole(piece, span, folder):
    """A fixed part of a piece, its slow pulse (SLOW_PULSE_S) tracked right through it."""
    start, end = span
    rate, x = read(folder / f"{piece}.wav", start, end - start)
    env = B.onsets(x, rate)
    e = env - env.mean()
    spectrum = np.fft.rfft(e, 2 * len(e))
    ac = np.fft.irfft(spectrum * np.conj(spectrum))[:len(e)]
    lo, hi = (int(s * B.FPS) for s in SLOW_PULSE_S)
    period = lo + int(np.argmax(ac[lo:hi]))
    beats = B.track(env, period)
    gaps = np.diff(beats)
    return x, beats / B.FPS, start, float(ac[period] / ac[0]), B.contrast(env, beats), float(gaps.std() / gaps.mean())


def swell(steps, t, y):
    """As the music grows, so does she: small in the soft opening, whole at the climax."""
    level = np.array([np.sqrt((y[int(a * RATE):int(b * RATE)] ** 2).mean()) for a, b in zip(t[:-1], t[1:])])
    top = np.percentile(level, 95)
    at = 0
    for s in steps:
        s["scale"] = round(s["scale"] * float(0.4 + 0.6 * min(1.0, level[at:at + s["beats"]].mean() / top)), 3)
        at += s["beats"]
    return steps


def excerpt(piece, starts, bar, folder):
    """The candidate with the clearest pulse, cut from an accented beat, whole bars, about TARGET_S long."""
    best = None
    for start in starts:
        rate, x = read(folder / f"{piece}.wav", start, 13.0)
        if len(x) < 12 * rate or np.sqrt((x ** 2).mean()) < 1e-3:
            continue
        env, beats, pulse, contrast, irregular = beats_of(x, rate)
        if beats is None or len(beats) < 8:
            continue
        score = pulse * min(contrast, 6.0) * (1 - min(4 * irregular, 0.9))
        if best is None or score > best[0]:
            best = (score, start, x, env, beats, pulse, contrast, irregular)
    _, start, x, env, beats, pulse, contrast, irregular = best
    first, _ = B.bar_phase(env, beats, bar)
    t = beats / B.FPS
    begin = max(t[first] - LEAD_S, 0.0)
    fit = [i for i in range(first + bar, len(t), bar) if t[i] - begin <= TARGET_S + 1.5]
    last = min(fit, key=lambda i: abs(t[i] - begin - TARGET_S))
    y = x[int(begin * RATE):int((t[last] + FADE_S) * RATE)].copy()
    return y, t[first:last + 1] - begin, start + begin, pulse, contrast, irregular


def levelled(y, fade=FADE_S):
    fi, fo = int(0.015 * RATE), int(fade * RATE)
    y[:fi] *= np.linspace(0, 1, fi)
    y[-fo:] *= np.cos(np.linspace(0, np.pi / 2, fo)) ** 2
    rms = 20 * np.log10(np.sqrt((y ** 2).mean()))
    gain = min(LEVEL_DB - rms, PEAK_DB - 20 * np.log10(np.abs(y).max()))
    return y * 10 ** (gain / 20), gain


def over_300(y):
    spec = np.abs(np.fft.rfft(y)) ** 2
    freq = np.fft.rfftfreq(len(y), 1 / RATE)
    return 10 * np.log10(2 * spec[freq >= 300].sum() / len(y) ** 2 + 1e-12)


def steps_for(names, beats_a_step, seconds_per_beat):
    steps = []
    for name in names:
        shift = D.best_shift(name)
        steps.append({"move": name, "beats": beats_a_step, "shift": shift,
                      "scale": round(D.safe_scale(name, seconds_per_beat, shift), 3)})
    return steps


def on_beat(dance):
    """Share of the head's turning points within 80 ms of a beat, and the same for a dance with no idea of the beat."""
    t = np.arange(0.5, dance.seconds - FADE_S, 0.02)
    p = np.array([dance.pose(float(x))[:3] for x in t])
    s = np.abs(p).max(0).argmax()
    v = np.diff(p[:, s])
    turns = t[1:-1][(v[:-1] * v[1:] < 0) & (np.abs(p[1:-1, s]) > 0.3 * np.abs(p[:, s]).max())]
    if not len(turns):
        return 0.0, 0.0
    gap = np.median(np.diff(dance.beats))
    near = float(np.mean(np.min(np.abs(turns[:, None] - dance.beats), 1) <= 0.08))
    return near, min(1.0, 0.16 / gap)


def main():
    folder, write = Path(sys.argv[1]), "--write" in sys.argv
    clips_dir = character.DIR / "sounds/halloween"
    pairs = json.loads((character.DIR / "move_sounds.json").read_text())
    stage = json.loads((character.DIR / "stage.json").read_text())
    rows = [r for r in json.loads((character.DIR / "sounds/sounds.json").read_text())
            if r.get("moment") != "dance" or int(r["file"].split("_")[-1].split(".")[0]) <= 3]
    sources = json.loads((folder / "sources.json").read_text()) if (folder / "sources.json").exists() else {}
    entries, gains, items = [], {}, []
    for song in PLAN:
        number, piece, bar, names, what = song["number"], song["piece"], song["beats_a_step"], song["steps"], song["what"]
        starts = tuple(song["span"]) if song.get("span") else song.get("starts")
        out = clips_dir / f"dance_{number}.wav"
        if piece is None:
            _, x = read(out)
            y, gain, row = x, 0.0, None
            env, beats, pulse, contrast, irregular = beats_of(x, RATE)
            t = beats / B.FPS
        else:
            if not (folder / f"{piece}.wav").exists() or piece not in sources:
                print(number, piece, "not downloaded: left out")
                continue
            fixed = isinstance(starts, tuple)
            y, t, at, pulse, contrast, irregular = whole(piece, starts, folder) if fixed else excerpt(piece, starts, bar, folder)
            y, gain = levelled(y, LONG_FADE_S if fixed else FADE_S)
            s = sources[piece]
            row = {"file": f"halloween/dance_{number}.wav", "set": "halloween", "moment": "dance",
                   "origin": s["title"] + " " + s["url"], "license": s["license"], "artist": s["artist"],
                   "start_s": round(float(at), 2), "seconds": round(len(y) / RATE, 2), "gain_db": round(float(gain), 1),
                   "source_sha256": s["sha256"]}
        seconds = len(y) / RATE
        if 60 / float(np.median(np.diff(t))) > HALF_BPM or piece in SLOW:  # a head cannot turn this often: every second beat
            t = t[::2]
        gap = float(np.median(np.diff(t)))
        if piece and isinstance(starts, tuple):  # a long piece: the steps in turn to its end, growing with the music
            count = (len(t) - 1) // bar
            steps = swell(steps_for([names[i % len(names)] for i in range(count)], bar, 0.75 * gap), t, y)
        else:
            steps = steps_for(names, bar, 0.75 * gap)  # a conductor speeding up
        d = D.BeatDance(t, steps, seconds)
        peak = np.array([d.pose(float(x)) for x in np.arange(0, seconds, 0.02)])
        near, chance = on_beat(d)
        print(f"{number} {piece or 'clip':9} {seconds:5.1f}s {60 / gap:5.0f} bpm pulse {pulse:.2f} contrast {contrast:5.1f} irreg {irregular:.3f} "
              f"roll {np.abs(peak[:, 0]).max():4.1f} pitch {peak[:, 1].min():5.1f} {peak[:, 1].max():4.1f} yaw {peak[:, 2].min():5.1f} {peak[:, 2].max():4.1f} "
              f"mm {np.abs(peak[:, 3:6]).max():4.1f} ant {np.abs(peak[:, 6:]).max():.2f} on-beat {near:.0%} (chance {chance:.0%}) scales {[s['scale'] for s in steps]}")
        if write:
            if row:
                pcm = (y * 32767).astype(np.int16).tobytes()
                tmp = out.with_suffix(".new")
                with wave.open(str(tmp), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(RATE)
                    w.writeframes(pcm)
                os.replace(tmp, out)
                row["sha256"] = hashlib.sha256(out.read_bytes()).hexdigest()
                rows = [r for r in rows if r.get("file") != row["file"]] + [row]
            gains[f"dance:H{number}"] = stage["clip_gain_db"].get(f"dance:H{number}") if piece is None else \
                round(float(np.clip(VOICE_DB - over_300(y), 0.0, GAIN_MAX_DB)), 1)
            items.append(f"dance:H{number}")
        entries.append({"motion": names, "why": what, "bpm": round(60 / gap, 1), "seconds": round(seconds, 3),
                        "beats": [round(float(b), 3) for b in t], "steps": steps})
    if write:
        pairs["halloween"]["dance"] = entries
        stage["moments"]["dance"] = items
        stage["clip_gain_db"].update(gains)
        for path, data, indent in ((character.DIR / "sounds/sounds.json", rows, 1), (character.DIR / "move_sounds.json", pairs, 2),
                                   (character.DIR / "stage.json", stage, 2)):
            tmp = path.with_suffix(".new")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent))
            os.replace(tmp, path)
        print("written:", items)


if __name__ == "__main__":
    main()
