"""The melody of each carol, as note times, so the antennas can strike once per sung note (owner, 2026-12-15: «TAN tan tan»
of "jin-gle bells" is left, right, left; the next one right, left, right).

Sources, first found wins: characters/christmas/melodies.json (our transcriptions of the public-domain tunes the pack has no
score for), the pack's own source/carols/scores.py (fetched with the pack, read with ast as data and never run), else None.
Note times follow the pack's synthesizer (source/carols/music.py): the melody starts pickup_quarters before the end of the
intro bars, each note lasts 4 / denominator / quarters_per_beat beats (1.5 times if dotted), times are beats x 60 / bpm.

usage: carol_melody.py check   (each melody against its recording: the share of the melody's time where the top voice of the
                                audio has the same pitch class)
"""

import ast
import json
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1] / "characters/christmas"
SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def pack_scores():
    """{id: score dict} from the pack's scores.py, parsed as literals (never executed)."""
    p = HERE / "carols/source/carols/scores.py"
    if not p.exists():
        return {}
    fields = ["title", "description", "bpm", "beats_per_bar", "quarters_per_beat", "intro_bars", "pickup_quarters",
              "tail_beats", "intro_chords", "chords", "melody"]
    out = {}
    for node in ast.walk(ast.parse(p.read_text())):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and isinstance(v, ast.Call) and getattr(v.func, "id", "") == "Score":
                    vals = [ast.literal_eval(a) for a in v.args]
                    s = dict(zip(fields, vals))
                    out[k.value] = {"bpm": s["bpm"], "quarters_per_beat": s["quarters_per_beat"],
                                    "beats_per_bar": s["beats_per_bar"],
                                    "start_beat": s["intro_bars"] * s["beats_per_bar"] - s["pickup_quarters"] / s["quarters_per_beat"],
                                    "melody": s["melody"]}
    return out


def ours():
    return {k: v for k, v in json.loads((HERE / "melodies.json").read_text()).items() if not k.startswith("_")}


def score_for(cid):
    return ours().get(cid) or pack_scores().get(cid)


def notes(score):
    """[(seconds, midi, beats)] of a score, rests left out."""
    beat_s, at, length, out = 60.0 / score["bpm"], float(score["start_beat"]), 1.0, []
    for token in score["melody"].replace("|", " ").split():
        pitch, slash, den = token.partition("/")
        if slash:
            length = 4 / int(den.rstrip(".")) / score["quarters_per_beat"] * (1.5 if den.endswith(".") else 1.0)
        if pitch != "-":
            midi = 12 * (int(pitch[-1]) + 1) + SEMITONES[pitch[0]] + pitch.count("#") - pitch.count("b")
            out.append((round(at * beat_s, 3), midi, length))
        at += length
    return out


def top_voice(wav):
    """(times, midi or -1) of the highest strong pitch between 250 and 1100 Hz, every 10 ms."""
    w = wave.open(str(wav))
    rate = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    n, hop = 4096, rate // 100  # numpy only (the robot's environment has no scipy)
    x = np.concatenate([np.zeros(n // 2, np.float32), x, np.zeros(n // 2, np.float32)])
    starts = np.arange(0, len(x) - n + 1, hop)
    win = np.hanning(n).astype(np.float32)
    A = np.abs(np.fft.rfft(np.stack([x[s:s + n] * win for s in starts]), axis=1)).T
    f, t = np.fft.rfftfreq(n, 1 / rate), starts / rate
    band = (f >= 250) & (f < 1100)
    fb, Ab = f[band], A[band]
    thr = np.percentile(Ab.max(axis=0), 30)
    midi = np.full(A.shape[1], -1)
    for i in range(A.shape[1]):
        col = Ab[:, i]
        m = col.max()
        if m < thr:
            continue
        pk = [k for k in range(1, len(col) - 1) if col[k] > 0.35 * m and col[k] >= col[k - 1] and col[k] >= col[k + 1]]
        hz = fb[max(pk)] if pk else fb[int(np.argmax(col))]
        midi[i] = int(round(69 + 12 * np.log2(hz / 440)))
    return t, midi


def heard_notes(wav, min_s=0.12, gap_s=0.06):
    """For a carol with no written melody: a note starts where the audio's top voice changes pitch or comes back after a gap
    (a legato repeat with no gap stays one note). [(seconds, midi, beats=None)]."""
    t, m = top_voice(wav)
    hop = float(t[1] - t[0])
    out, start = [], None
    for i in range(len(m) + 1):
        cur = m[i] if i < len(m) else -1
        if start is None:
            if cur >= 0:
                start = i
            continue
        if cur != m[start]:
            if (i - start) * hop >= min_s:
                out.append((round(float(t[start]), 3), int(m[start]), None))
            start = i if cur >= 0 else None
    merged = []  # a gap shorter than gap_s inside one pitch is not a new note
    for n in out:
        if merged and n[1] == merged[-1][1] and n[0] - merged[-1][0] < gap_s:
            continue
        merged.append(n)
    return merged


def melody_notes(cid, wav):
    """The carol's melody notes: written if we have them, else heard in its audio."""
    sc = score_for(cid)
    return notes(sc) if sc else heard_notes(wav)


def check(cid):
    """Share of the melody's sounding time where the audio's top voice has the same pitch class."""
    sc = score_for(cid)
    if not sc:
        return None
    t, m = top_voice(HERE / "carols" / f"{cid}.wav")
    beat_s, hit, tot = 60.0 / sc["bpm"], 0, 0
    for at, midi, beats in notes(sc):
        sel = (t >= at + 0.05) & (t < at + beats * beat_s * 0.8)
        hit += int(np.sum((m[sel] >= 0) & (m[sel] % 12 == midi % 12)))
        tot += int(sel.sum())
    return hit / max(tot, 1)


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        ids = sorted(json.loads((HERE / "carols.json").read_text())["carols"])
        for cid in ids:
            sc = score_for(cid)
            src = "ours" if cid in ours() else ("pack" if cid in pack_scores() else "none")
            r = check(cid)
            print(f"{cid:24} melody: {src:5} {len(notes(sc)) if sc else 0:4} notes   matches the recording: "
                  + (f"{r * 100:.0f}%" if r is not None else "-"))
