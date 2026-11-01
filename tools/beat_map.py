"""Find the beats of a recording, offline, so a dance can follow the music (numpy only, nothing runs at show time).

Onset strength from a log-band spectral flux, tempo from its autocorrelation, beats by dynamic programming (Ellis 2007),
which follows a conductor who slows down instead of drifting off a fixed grid. Used by tools/dance_cut.py.

    onsets(x, rate)                      onset strength at FPS frames per second
    scan(env, length_s)                  best windows of a piece: steadiest strong pulse
    track(env, period_frames)            beat frames
    contrast(env, beats)                 onset strength on the beats / halfway between them (1 = the beats explain nothing)
    bar_phase(env, beats, n)             which of n beats gets the accent, and how clearly
"""

import numpy as np

FPS = 100
LOW_BPM, HIGH_BPM = 45.0, 220.0
TACTUS_LOW, TACTUS_HIGH = 56.0, 132.0  # a head can nod to this; a faster pulse is danced at half speed


def onsets(x, rate, bands=24):
    """Positive change of the log spectrum, in frames of 1/FPS s, with the slow level taken out."""
    n, hop = 1024, rate // FPS
    frames = (len(x) - n) // hop
    freq = np.fft.rfftfreq(n, 1 / rate)
    edges = np.geomspace(60, min(8000, rate / 2 - 1), bands + 1)
    masks = [(freq >= a) & (freq < b) for a, b in zip(edges[:-1], edges[1:])]
    window, parts = np.hanning(n).astype(np.float32), []
    for start in range(0, frames, 500):  # small blocks, bands only: light enough to run beside everything else
        idx = hop * np.arange(start, min(start + 500, frames))[:, None] + np.arange(n)
        mag = np.abs(np.fft.rfft(x[idx] * window, axis=1))
        parts.append(np.stack([mag[:, m].sum(1) for m in masks], 1))
    band = np.vstack(parts)
    log = np.log1p(band / (np.median(band) + 1e-9))
    flux = np.maximum(np.diff(log, axis=0), 0).sum(1)
    flux = np.convolve(flux, np.hanning(5) / np.hanning(5).sum(), "same")
    level = np.convolve(flux, np.ones(3 * FPS) / (3 * FPS), "same")
    return np.maximum(flux - level, 0)


def tempo(env):
    """(period in frames, pulse strength 0..1) of an onset envelope, the period picked inside the tactus range."""
    e = env - env.mean()
    spectrum = np.fft.rfft(e, 2 * len(e))
    ac = np.fft.irfft(spectrum * np.conj(spectrum))[:len(e)]
    if ac[0] <= 0:
        return None, 0.0
    ac = ac / ac[0] * len(e) / (len(e) - np.arange(len(e)))  # unbiased: long lags have fewer pairs
    lo, hi = int(60 * FPS / TACTUS_HIGH), int(60 * FPS / TACTUS_LOW)
    lags = np.arange(lo, min(hi, len(ac) // 3))
    weight = np.exp(-0.5 * (np.log2(lags / (60 * FPS / 92)) / 0.9) ** 2)  # mild pull towards a walking tempo
    # a true period also shows at twice and three times itself
    salience = ac[lags] + 0.5 * ac[np.minimum(2 * lags, len(ac) - 1)] + 0.33 * ac[np.minimum(3 * lags, len(ac) - 1)]
    best = lags[int(np.argmax(salience * weight))]
    return int(best), float(np.clip(ac[best], 0, 1))


def track(env, period, tightness=120.0):
    """Beat frames: best chain of strong onsets about one period apart."""
    period = float(period)
    env = env / (env.std() + 1e-9)
    score, back = env.copy(), -np.ones(len(env), int)
    for i in range(int(period / 2), len(env)):
        prev = np.arange(max(0, i - int(2 * period)), i - int(period / 2) + 1)
        if not len(prev):
            continue
        cost = -tightness * np.log((i - prev) / period) ** 2
        j = int(np.argmax(score[prev] + cost))
        score[i] += score[prev[j]] + cost[j]
        back[i] = prev[j]
    tail = len(env) - int(2 * period)
    i = tail + int(np.argmax(score[tail:]))
    beats = [i]
    while back[beats[-1]] >= 0:
        beats.append(int(back[beats[-1]]))
    return np.array(beats[::-1])


def contrast(env, beats):
    if len(beats) < 3:
        return 0.0
    near = lambda frames: np.max([env[np.clip(frames + d, 0, len(env) - 1)] for d in (-2, -1, 0, 1, 2)], 0)
    between = ((beats[:-1] + beats[1:]) / 2).astype(int)
    return float(near(beats).mean() / (near(between).mean() + 1e-9))


def scan(env, length_s, step_s=1.0):
    """Windows of the piece, strongest steady pulse first: (start_s, bpm, pulse, contrast, irregularity of the beats)."""
    rows = []
    n = int(length_s * FPS)
    for start in range(0, len(env) - n, int(step_s * FPS)):
        win = env[start:start + n]
        period, pulse = tempo(win)
        if period is None or pulse < 0.05:
            continue
        beats = track(win, period)
        gaps = np.diff(beats)
        if len(gaps) < 4:
            continue
        rows.append((start / FPS, 60 * FPS / float(np.median(gaps)), pulse, contrast(win, beats),
                     float(gaps.std() / gaps.mean())))
    return sorted(rows, key=lambda r: -(r[2] * r[3] * (1 - min(r[4] * 4, 0.9))))


def bar_phase(env, beats, n):
    """(index of the first accented beat, its strength over the others) for bars of n beats."""
    strength = np.array([env[max(0, b - 2):b + 3].max() for b in beats])
    means = np.array([strength[k::n].mean() for k in range(n)])
    k = int(np.argmax(means))
    return k, float(means[k] / (np.delete(means, k).mean() + 1e-9))
