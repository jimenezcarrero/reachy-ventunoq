"""A simulated visitor for muted night runs (run/fake, backend/supervisor.sh): scripted text in her TTS, fed straight into
live_talk's input instead of the mic, and presence instead of the camera, so the whole conversation path runs with nobody
there and nothing from the speaker. Two processes, same script: both read the wall clock, cycle by cycle.
  fake_visitor.py mic    16 kHz int16 on stdout, in real time
  fake_visitor.py eyes   presence.py --watch lines on stdout
  fake_visitor.py render her TTS for every line, once, before the run (run/fake_lines)
A cycle: nobody, someone arrives, three turns (one of them talking over her), watches quietly, leaves.
A number in run/fake_babble (the gain, re-read each cycle) adds children chatting among themselves while people are there:
several of those lines at once, pitched up by different amounts. Simulated: her TTS, not real children, and no real room.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
CACHE = HERE.parent / "run/fake_lines"
RATE, CHUNK_S = 16000, 0.02
CYCLE_S = 210
ARRIVE_S, LEAVE_S = 30, 135
BABBLE = HERE.parent / "run/fake_babble"
TALKERS, BABBLE_S = 4, 60
TURNS = (42, 62, 80)  # seconds into the cycle; replies are short, so some fall on her voice: barge-in
LINES = [
    ("es", ["¡Truco o trato!", "Cuéntame una adivinanza.", "No sé, dime la solución."]),
    ("ca", ["Hola! Com et dius?", "M'agrada molt la teva carbassa.", "Explica'm una història de por."]),
    ("es", ["Voy de vampiro, ¿te doy miedo?", "¿Qué comen las calabazas?", "Otra, otra."]),
    ("en", ["Trick or treat! Can you speak English?", "What is your favourite monster?", "Thank you, goodbye!"]),
    ("es", ["Tengo siete años y me da un poco de miedo.", "¿Eres de verdad?", "Adiós, calabaza."]),
    ("ca", ["Bona nit! De què vas disfressada?", "Vols un caramel?", "Adéu, fins aviat!"]),
    ("es", ["¿Qué ves?", "¡Baila!", "¿Qué es lo que ves?"]),
    ("ca", ["Què veus?", "Balla!", "Què estàs veient?"]),
]


def cycle():
    now = time.time()
    return int(now // CYCLE_S), now % CYCLE_S


def speech(text, lang):
    f = CACHE / (hashlib.sha256(f"{lang}{text}".encode()).hexdigest()[:16] + ".pcm")
    if not f.exists():
        import urllib.request
        body = json.dumps({"model": "lfm3-omni-tts", "input": f"[{lang}] {text}", "voice": "female", "response_format": "pcm",
                           "language": lang}).encode()  # the tag: the shim drops English in a Spanish reply
        req = urllib.request.Request("http://127.0.0.1:8092/v1/audio/speech", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            x = np.frombuffer(r.read(), np.int16).astype(np.float32)
        n = int(len(x) * RATE / 24000)
        pcm = (np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x) * 0.5).astype(np.int16)  # a voice from a metre away
        CACHE.mkdir(exist_ok=True)
        f.write_bytes(pcm.tobytes())
    return f.read_bytes()


def render():
    """Every line once, before the run: a render during a conversation would touch her language state in the shim."""
    for lang, lines in LINES:
        for text in lines:
            speech(text, lang)


def babble_gain():
    try:
        return float(BABBLE.read_text())
    except (OSError, ValueError):
        return 0.0


def chatter():
    """BABBLE_S of TALKERS children talking, not listening to each other."""
    rng = np.random.default_rng(2)
    lines = [np.frombuffer(f.read_bytes(), np.int16).astype(np.float32) for f in sorted(CACHE.glob("*.pcm"))]
    mix = np.zeros(BABBLE_S * RATE, np.float32)
    for _ in range(TALKERS):
        pitch, at = rng.uniform(1.1, 1.45), int(rng.uniform(0, RATE))
        while at < len(mix):
            x = lines[rng.integers(len(lines))]
            x = np.interp(np.arange(0, len(x) - 1, pitch), np.arange(len(x)), x)[:len(mix) - at]
            mix[at:at + len(x)] += x
            at += len(x) + int(rng.uniform(0.15, 1.2) * RATE)
    return mix


def mic():
    room = np.random.default_rng(1)
    noise, pos = chatter(), 0
    block, said = int(RATE * CHUNK_S) * 2, None
    queue, next_t = bytearray(), time.monotonic()
    while True:
        n, t = cycle()
        for i, at in enumerate(TURNS):
            if at <= t < at + 1 and said != (n, i):
                said = (n, i)
                lang, lines = LINES[-2 + n % 2] if (HERE.parent / "run/fake_look").exists() else LINES[n % len(LINES)]
                queue += speech(lines[i], lang)
        pcm = room.normal(0, 25, block // 2).astype(np.float32)
        if queue:
            data, queue = bytes(queue[:block]), queue[block:]
            pcm = np.frombuffer(data.ljust(block, b"\0"), np.int16).astype(np.float32)
        if ARRIVE_S <= t < LEAVE_S:
            pcm = pcm + noise[pos:pos + block // 2] * babble_gain()
            pos = (pos + block // 2) % (len(noise) - block)
        sys.stdout.buffer.write(np.clip(pcm, -32768, 32767).astype(np.int16).tobytes())
        sys.stdout.buffer.flush()
        next_t += CHUNK_S
        time.sleep(max(0.0, next_t - time.monotonic()))


def camera_frames():
    """The real camera for «¿qué ves?», the newest frame in memory, as presence.py would have it."""
    import presence
    frames = presence.Frames(presence.camera(), 1)
    while (frame := frames.read()) is not None:
        camera_frames.latest = frame


def eyes():
    import base64
    import select
    import threading
    camera_frames.latest = None
    threading.Thread(target=camera_frames, daemon=True).start()
    frames = 0
    while True:
        if select.select([sys.stdin], [], [], 0)[0] and sys.stdin.readline().strip() == "snap" and camera_frames.latest is not None:
            import presence
            print(json.dumps({"present": True, "snap": base64.b64encode(presence.png(camera_frames.latest[91:325])).decode()}),
                  flush=True)
        n, t = cycle()
        here = ARRIVE_S <= t < LEAVE_S
        people = (3 if n % 3 == 2 or babble_gain() else 1) if here else 0
        row = {"present": here, "people": people}
        if here:
            row.update(yaw=round(6 * np.sin(t / 9), 1), pitch=round(2 * np.sin(t / 7), 1))
        print(json.dumps(row), flush=True)
        frames += 1
        if frames % 120 == 0:
            print(json.dumps({"present": here, "light": 0.0}), flush=True)
        time.sleep(0.5)


if __name__ == "__main__":
    {"mic": mic, "eyes": eyes, "render": render}[sys.argv[1]]()
