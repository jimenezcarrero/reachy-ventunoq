"""Speech loudness for a small speaker: feed-forward compressor + make-up gain + soft peak limiter (mono float).

Gain is computed on 2 ms blocks (attack/release on the block peak envelope) and interpolated per sample, so it
is cheap enough for the live TTS stream. State carries across chunks.
Defaults match the setting the owner picked by ear on the robot (2026-10-29: sample-wise thr -42, ratio 12,
make-up 31 -> RMS -14.6 dBFS on es_f_greet); block-wise needs make-up 35 for the same RMS (-14.4, 0.36% in limiter).
"""

import numpy as np


class Loudness:
    def __init__(self, rate, threshold_db=-42.0, ratio=12.0, attack_ms=5.0, release_ms=80.0,
                 makeup_db=35.0, ceiling_db=-1.0, block_ms=2.0):
        self.thr, self.slope, self.makeup = threshold_db, 1 - 1 / ratio, makeup_db
        self.block = max(1, int(rate * block_ms / 1000))
        self.a_att = np.exp(-block_ms / attack_ms)
        self.a_rel = np.exp(-block_ms / release_ms)
        self.ceiling = 10 ** (ceiling_db / 20)
        self.env = 0.0
        self.last_gain = 10 ** (makeup_db / 20)
        self.pending = np.empty(0, np.float32)

    def process(self, x):
        """Return the processed samples available so far (whole blocks); the remainder waits for the next call."""
        x = np.concatenate((self.pending, np.asarray(x, np.float32)))
        n = len(x) // self.block * self.block
        self.pending = x[n:]
        if n == 0:
            return np.empty(0, np.float32)
        peaks = np.abs(x[:n]).reshape(-1, self.block).max(axis=1)
        gains = np.empty(len(peaks), np.float32)
        env = self.env
        for i, p in enumerate(peaks):
            a = self.a_att if p > env else self.a_rel
            env = a * env + (1 - a) * p
            over = max(20 * np.log10(env + 1e-9) - self.thr, 0.0)
            gains[i] = 10 ** ((self.makeup - over * self.slope) / 20)
        self.env = env
        # per-sample gain: linear ramp from the previous block's gain to this block's
        prev = np.concatenate(([self.last_gain], gains[:-1]))
        ramp = np.linspace(0, 1, self.block, endpoint=False, dtype=np.float32)
        g = (prev[:, None] + (gains - prev)[:, None] * ramp[None, :]).reshape(-1)
        self.last_gain = float(gains[-1])
        return self._limit(x[:n] * g)

    def flush(self):
        """Process the remainder (end of stream)."""
        x, self.pending = self.pending, np.empty(0, np.float32)
        return self._limit(x * self.last_gain) if len(x) else x

    def _limit(self, out):
        c, k = self.ceiling, 0.8 * self.ceiling
        a = np.abs(out)
        knee = a > k
        out[knee] = np.sign(out[knee]) * (k + (c - k) * np.tanh((a[knee] - k) / (c - k)))
        return out.astype(np.float32)
