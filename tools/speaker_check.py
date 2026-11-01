"""Play one WAV on the robot speaker (PipeWire node matching $AUDIO_MATCH, default Reachy_Mini_Audio) and report
whether the player finished, without printing device names (they contain the audio board's serial number).

usage: speaker_check.py [WAV] [--timeout 8]
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("AUDIO_MATCH", "Reachy_Mini_Audio")
from audio_levels import node  # noqa: E402

wav = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else str(
    Path(__file__).resolve().parents[1] / "characters/pumpkin/sounds/halloween/greeting_1.wav")
timeout = float(sys.argv[sys.argv.index("--timeout") + 1]) if "--timeout" in sys.argv else 8.0
t0 = time.monotonic()
player = subprocess.Popen(["pw-play", "--target", node("alsa_output"), wav],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    status = f"exit {player.wait(timeout=timeout)}"
except subprocess.TimeoutExpired:
    player.kill()
    player.wait()
    status = "hung (stopped)"
print(json.dumps({"wall": time.strftime("%H:%M:%S"), "file": Path(wav).name, "player": status,
                  "seconds": round(time.monotonic() - t0, 2)}))
