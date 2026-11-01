"""Walk the LED matrix through every state for a visual check (host -> router -> sketch).

Each state is held for --seconds (states with a scrolling text get long enough to finish it). SPEAKING first runs
the sketch's own talking loop, then a simulated lip sync (mouth levels 1-4 at 10 Hz). ERROR shows E4.
At the end the demo stops sending, so the sketch must switch to HOST_STALE ("H?") by itself after 3 s.

usage: python3 led_demo.py [--seconds 6] [--only NAME ...]
"""

import argparse
import json
import math
import time

import glyphs
from led_client import STATE_BY_NAME, LedClient

ORDER = ["BOOT", "WAIT_ROBOT", "LOADING", "IDLE", "SEEKING", "GREETING", "LISTENING", "THINKING", "SPEAKING",
         "ERROR", "HOT", "SLEEP"]


def hold(led, state, arg, seconds, period=0.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        led.send_state(STATE_BY_NAME[state], arg)
        time.sleep(period)


def message_seconds(name, arg):
    num = STATE_BY_NAME[name]
    text = f"E{arg} {glyphs.ERRORS[arg]}" if name == "ERROR" else glyphs.MESSAGES.get(num, (None,))[0]
    if not text:
        return 0
    anim = sum(ms for _, ms in glyphs.ANIMS[num]) * glyphs.MESSAGES[num][1]
    return (anim + (len(text) * 5 + 13) * glyphs.SCROLL_MS) / 1000 + 0.5


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=float, default=6.0)
    p.add_argument("--only", nargs="*")
    a = p.parse_args()
    led = LedClient()
    for name in a.only or ORDER:
        arg = 4 if name == "ERROR" else 0
        secs = max(a.seconds, message_seconds(name, arg))
        print(json.dumps({"state": name, "arg": arg, "seconds": round(secs, 1)}), flush=True)
        if name == "SPEAKING":
            hold(led, name, 0, secs / 2)
            t0 = time.monotonic()
            while time.monotonic() - t0 < secs / 2:
                t = time.monotonic() - t0
                v = max(0.0, math.sin(t * 2 * math.pi * 4.2)) * (0.55 + 0.45 * math.sin(t * 1.3))
                led.send_state(STATE_BY_NAME[name], 1 if v < .12 else 2 if v < .4 else 3 if v < .7 else 4)
                time.sleep(0.1)
        else:
            hold(led, name, arg, secs)
    print(json.dumps({"state": "stop sending", "expect": "HOST_STALE after 3 s"}), flush=True)


if __name__ == "__main__":
    main()
