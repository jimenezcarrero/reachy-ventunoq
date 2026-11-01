"""LED matrix states, animations and messages for the reachy-led Arduino App.

Single source of truth for the state numbers (imported by the host client), the 8x13 animation frames
(per-frame durations), the mouth shapes used for speech, and the scrolling texts. Run it to regenerate
arduino-app/reachy-led/sketch/glyphs.h, or with --json to export the same data for a preview page.
Levels: '#'=7, '*'=5, '+'=3, ':'=1, '.'=0.

A state plays its frames in a loop. States with a message play their frames `cycles` times, then scroll the
message once (5x7 font, ArduinoGraphics), and repeat. ERROR scrolls "E<arg> <ERRORS[arg]>". SPEAKING shows
MOUTHS[arg] when the host sends a mouth level (arg 1..4), else its own talking loop.
"""

import json
import math
import sys
from pathlib import Path

ROWS, COLS = 8, 13
LEVEL = {"#": 7, "*": 5, "+": 3, ":": 1, ".": 0}

STATES = {}  # num -> name
ANIMS = {}  # num -> [(rows, ms)]
MESSAGES = {}  # num -> (text, cycles before the text)


def grid(s):
    rows = s.split()
    assert len(rows) == ROWS and all(len(r) == COLS for r in rows), s
    return rows


def dim(rows, ch):
    """Same picture with every lit pixel at level `ch` (candle flicker)."""
    return ["".join(ch if c != "." else "." for c in r) for r in rows]


def shift(rows, dx, keep=()):
    """Shift columns by dx (blank fill), leaving rows in `keep` untouched."""
    out = []
    for i, r in enumerate(rows):
        if i in keep:
            out.append(r)
        elif dx > 0:
            out.append("." * dx + r[:-dx])
        elif dx < 0:
            out.append(r[-dx:] + "." * -dx)
        else:
            out.append(r)
    return out


def overlay(base, top):
    return ["".join(t if t != "." else b for b, t in zip(br, tr)) for br, tr in zip(base, top)]


def state(num, name, frames, message=None, cycles=1):
    STATES[num] = name
    ANIMS[num] = [(grid(f) if isinstance(f, str) else f, ms) for f, ms in frames]
    if message:
        MESSAGES[num] = (message, cycles)


# ---- shared pieces ---------------------------------------------------------------------------------------
# The faces are carved inside a dim pumpkin outline with a stem; only the carving glows and flickers.
PUMPKIN = grid("""
......*:.....
..++++*++++..
.+.........+.
+...........+
+...........+
+...........+
.+.........+.
..+++++++++..
""")
EYES = grid("""
.............
.............
...#.....#...
..###...###..
.............
.............
.............
.............
""")
MOUTH_GRIN = grid("""
.............
.............
.............
.............
......#......
..#.......#..
...##.#.##...
.............
""")


def carved(*parts, glow="#", skin=PUMPKIN):
    """Pumpkin outline with the carved parts at level `glow` (candle flicker)."""
    top = parts[0]
    for p in parts[1:]:
        top = overlay(top, p)
    return overlay(skin, dim(top, glow))


FACE = carved(EYES, MOUTH_GRIN)

# mouth shapes for speech, from closed (1) to wide open (4); index 0 unused
MOUTH_SHAPES = [grid(m) for m in ("""
.............
.............
.............
.............
.............
...#######...
.............
.............
""", """
.............
.............
.............
.............
.....###.....
....#...#....
.....###.....
.............
""", """
.............
.............
.............
.............
....#####....
...#.....#...
....#####....
.............
""", """
.............
.............
.............
.............
...#######...
..#:::::::#..
...#######...
.............
""")]
MOUTHS = [None] + [overlay(carved(EYES), m) for m in MOUTH_SHAPES]

# ---- states (numbers are the protocol: keep them stable) -------------------------------------------------
# boot: the pumpkin outline is traced clockwise from the stem, then the carved face lights up, flashes,
# flickers like a candle and fades out before the next loop (IDLE is the same face without the drawing)


def traced(n, head=3):
    """First n outline pixels in clockwise order from the stem; the newest `head` ones bright."""
    pts = sorted(((y, x) for y in range(ROWS) for x in range(COLS) if PUMPKIN[y][x] != "."),
                 key=lambda p: (math.atan2(p[1] - 6, -(p[0] - 4.5)) % (2 * math.pi), p[0]))
    rows = [list("." * COLS) for _ in range(ROWS)]
    for i, (y, x) in enumerate(pts[:n]):
        rows[y][x] = "#" if i >= n - head else PUMPKIN[y][x]
    return ["".join(r) for r in rows], len(pts)


_, N_OUTLINE = traced(0)
BOOT = [(traced(n)[0], 60) for n in range(2, N_OUTLINE + 2, 2)] + [(PUMPKIN, 250)]
BOOT += [(carved(EYES, glow=c), 110) for c in ":+*#"]
BOOT += [(overlay(carved(EYES), dim(MOUTH_GRIN, c)), 90) for c in ":+*#"]
BOOT += [(dim(FACE, "#"), 180)]  # flash
BOOT += [(carved(EYES, MOUTH_GRIN, glow=c), ms)
         for c, ms in (("#", 500), ("*", 120), ("#", 300), ("+", 90), ("#", 600), ("*", 150), ("#", 400))]
BOOT += [(dim(FACE, c), 140) for c in "+:"] + [(["." * COLS] * ROWS, 350)]
state(0, "BOOT", BOOT)

R_Q = """
.............
.##.....###..
.#.#...#...#.
.##.......#..
.#.#.....#...
.#.#.........
.........#...
.............
"""
R_ONLY = [r[:6] + "." * 7 for r in grid(R_Q)]  # the "?" blinks
state(1, "WAIT_ROBOT", [(R_Q, 500), (R_ONLY, 400)], message="CONNECT REACHY: USB + POWER", cycles=2)

BUBBLES = ["""
.....:.......
.......+.....
....+........
""", """
.......:.....
....:........
......+..+...
""", """
....:........
......:..:...
.......+.....
""", """
......:..:...
.......+.....
....+...+....
"""]
CAULDRON = """
.###########.
..#*******#..
..#*******#..
...#######...
...#.....#...
"""
state(2, "LOADING", [(grid(b + CAULDRON), 250) for b in BUBBLES])

# idle: carved face with an irregular candle flicker and an occasional glance
flicker = [("#", 400), ("*", 120), ("#", 900), ("*", 90), ("+", 60), ("*", 140), ("#", 1300), ("*", 200)]
idle = [(carved(EYES, MOUTH_GRIN, glow=c), ms) for c, ms in flicker]
look_l, look_r = carved(shift(EYES, -1), MOUTH_GRIN), carved(shift(EYES, 1), MOUTH_GRIN)
idle += [(look_l, 700), (FACE, 300), (look_r, 700), (FACE, 600)]
state(3, "IDLE", idle)

# greeting: the whole pumpkin glows brighter, winks and grins wide
BRIGHT = dim(PUMPKIN, "*")
WINK_EYES = [r if i != 2 else r[:4] + "." + r[5:] for i, r in enumerate(grid("""
.............
.............
.........#...
..###...###..
.............
.............
.............
.............
"""))]
BIG_GRIN = grid("""
.............
.............
.............
.............
..#.......#..
...##.#.##...
....#####....
.............
""")
state(4, "GREETING", [(carved(EYES, MOUTH_GRIN, skin=BRIGHT), 300), (carved(WINK_EYES, BIG_GRIN, skin=BRIGHT), 500),
                      (carved(EYES, BIG_GRIN, skin=BRIGHT), 250), (carved(WINK_EYES, BIG_GRIN, skin=BRIGHT), 350),
                      (overlay(carved(EYES, skin=BRIGHT), MOUTH_SHAPES[3]), 300),
                      (carved(WINK_EYES, BIG_GRIN, skin=BRIGHT), 400)])


def listen(k):
    """Sound reaching the pumpkin: its sides light up, then two dots travel inwards to the middle."""
    rows = [list(r) for r in carved(EYES)]
    if k == 0:
        for y, x in ((3, 0), (4, 0), (5, 0), (3, 12), (4, 12), (5, 12)):
            rows[y][x] = "#"
    for j, lvl in ((k, "#"), (k - 1, "+")):
        if 0 <= j <= 3:
            rows[5][2 + j] = rows[5][10 - j] = lvl
    return ["".join(r) for r in rows]


state(5, "LISTENING", [(listen(k), 180 if k else 220) for k in range(5)])

# thinking: dots ripple where the mouth would be and the stem's curl wiggles
CURL_L = ["......*" + "." * 6] + PUMPKIN[1:]
CURL_L[0] = ".....:*......"
DOTS = ["#++", "+#+", "++#", "+++"]
state(6, "THINKING", [(overlay(carved(EYES, skin=PUMPKIN if i % 2 == 0 else CURL_L), grid(f"""
.............
.............
.............
.............
.............
...{d[0]}..{d[1]}..{d[2]}...
.............
.............
""")), 220) for i, d in enumerate(DOTS)])

state(7, "SPEAKING", [(MOUTHS[1], 120), (MOUTHS[3], 140), (MOUTHS[2], 110), (MOUTHS[4], 160), (MOUTHS[2], 120),
                      (MOUTHS[1], 180)])

E_X = """
.............
.####...#.#..
.#.......#...
.###....#.#..
.#...........
.####........
.............
.............
"""
state(8, "ERROR", [(E_X, 400), (dim(grid(E_X), "+"), 300)], message="E%d ...", cycles=2)

THERMO = ["""
......#......
.....#.#.....
.....#.#.....
.....#.#.....
.....#.#.....
....#...#....
....#...#....
.....###.....
""", """
......#......
.....#.#.....
.....#.#.....
.....#.#.....
.....#.#.....
....#*#*#....
....#***#....
.....###.....
""", """
......#......
.....#.#.....
.....#*#.....
.....#*#.....
.....#*#.....
....#*#*#....
....#***#....
.....###.....
""", """
......#......
.....###.....
.....###.....
.....###.....
.....###.....
....#####....
....#####....
.....###.....
"""]
state(9, "HOT", [(t, ms) for t, ms in zip(THERMO, (300, 300, 300, 600))], message="TOO HOT - COOLING DOWN", cycles=1)

# sleep: dimmer pumpkin, closed eyes, small "z"s rising outside the top-right of the outline
SLEEPY = dim(PUMPKIN, ":")
SLEEP_FACE = carved(grid("""
.............
.............
.............
..###...###..
.............
....+++++....
.............
.............
"""), glow="*", skin=SLEEPY)
SLEEP_FACE = [r.replace("*", "+") if i == 5 else r for i, r in enumerate(SLEEP_FACE)]
ZZZ = [(2, 12, ":"), (1, 12, "+"), (0, 11, "#")]


def with_z(y, x, c):
    rows = [list(r) for r in SLEEP_FACE]
    rows[y][x] = c
    return ["".join(r) for r in rows]


state(10, "SLEEP", [(with_z(*z), 900) for z in ZZZ] + [(SLEEP_FACE, 1500)])

H_Q = """
.............
.#.#....###..
.#.#...#...#.
.###......#..
.#.#.....#...
.#.#.........
.........#...
.............
"""
state(11, "HOST_STALE", [(H_Q, 500), (dim(grid(H_Q), ":"), 500)], message="HOST FROZEN", cycles=2)

# seeking: the eyes sweep left and right and the side being looked at glows brighter
def seek(d):
    skin = [list(r) for r in PUMPKIN]
    if d:
        for y in range(1, ROWS):
            for x in (range(0, 6) if d < 0 else range(7, COLS)):
                if skin[y][x] == "+":
                    skin[y][x] = "*"
    return carved(shift(EYES, d), MOUTH_GRIN, skin=["".join(r) for r in skin])


SCAN = [(seek(d), ms) for d, ms in ((-1, 450), (0, 200), (1, 450), (0, 200))]
state(12, "SEEKING", SCAN)


def dancing(dx, up, note_x):
    """She bops side to side and up and down, grinning, with a note in the air on the free side."""
    rows = shift(carved(EYES, BIG_GRIN, skin=BRIGHT), dx)
    if up:
        rows = rows[1:] + ["." * COLS]
    rows = [list(r) for r in rows]
    for y, x in ((0, note_x), (1, note_x), (2, note_x), (2, note_x - 1 if note_x else 1)):
        rows[y][x] = "#"
    return ["".join(r) for r in rows]


def looking(dx, blink=False):
    """One big eye, looking around while she works out what she sees."""
    rows = [list(r) for r in grid("""
    ....#####....
    ..##.....##..
    .#.........#.
    #...........#
    #...........#
    .#.........#.
    ..##.....##..
    ....#####....
    """)]
    if blink:
        return ["." * COLS] * 3 + ["#" * COLS] + ["." * COLS] * 4
    for y in (2, 3, 4, 5):
        for x in (5, 6, 7):
            rows[y][x + dx] = "#"
    return ["".join(r) for r in rows]


state(14, "LOOKING", [(looking(-2), 450), (looking(0), 250), (looking(2), 450), (looking(0), 250), (looking(0, True), 120)])
state(13, "DANCING", [(dancing(-1, True, 12), 230), (dancing(0, False, 12), 170), (dancing(1, True, 0), 230),
                      (dancing(0, False, 0), 170)])

# error codes: E<code> + text, scrolled by the sketch (ASCII only, the 5x7 font has no accents)
ERRORS = {
    0: "UNKNOWN - SEE LOGS",
    1: "MODEL SERVER DOWN",
    2: "CONVERSATION BACKEND DOWN",
    3: "CONVERSATION APP DOWN",
    4: "MIC SILENT - UNPLUG ROBOT USB 10 S",
    5: "CAMERA MISSING",
    6: "MOTOR ERROR",
    7: "DISK FULL",
    8: "SPEAKER MISSING",
    9: "ROBOT DAEMON DOWN",
}

SCROLL_MS = 70  # per column


def frame_bytes(rows):
    assert len(rows) == ROWS, rows
    out = []
    for r in rows:
        assert len(r) == COLS, r
        out += [LEVEL[c] for c in r]
    return out


def c_str(s):
    assert s.isascii(), s
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def header():
    n = max(STATES) + 1
    assert sorted(STATES) == list(range(n))
    frames, first, count, ms = [], [], [], []
    for i in range(n):
        first.append(len(frames))
        count.append(len(ANIMS[i]))
        for rows, d in ANIMS[i]:
            frames.append((STATES[i], rows))
            ms.append(d)
    lines = ["// Generated by characters/<name>/glyphs.py; do not edit.", "#pragma once", "#include <stdint.h>", ""]
    lines += [f"#define ST_{STATES[i]} {i}" for i in range(n)]
    lines += [f"#define N_STATES {n}", f"#define N_FRAMES {len(frames)}", f"#define N_MOUTHS {len(MOUTHS) - 1}",
              f"#define N_ERRORS {len(ERRORS)}", f"#define SCROLL_MS {SCROLL_MS}", "",
              "const uint16_t ANIM_FIRST[N_STATES] = {" + ", ".join(map(str, first)) + "};",
              "const uint8_t ANIM_COUNT[N_STATES] = {" + ", ".join(map(str, count)) + "};",
              "const uint16_t FRAME_MS[N_FRAMES] = {" + ", ".join(map(str, ms)) + "};",
              "const uint8_t MSG_CYCLES[N_STATES] = {"
              + ", ".join(str(MESSAGES[i][1]) if i in MESSAGES else "0" for i in range(n)) + "};",
              "const char *const STATE_MSG[N_STATES] = {"
              + ", ".join(c_str(MESSAGES[i][0]) if i in MESSAGES and i != 8 else "nullptr" for i in range(n)) + "};",
              "const char *const ERROR_MSG[N_ERRORS] = {" + ", ".join(c_str(ERRORS[k]) for k in range(len(ERRORS))) + "};",
              "", "const uint8_t FRAMES[N_FRAMES][104] = {"]
    lines += ["  {" + ",".join(map(str, frame_bytes(rows))) + "}, // " + name for name, rows in frames]
    lines += ["};", "", "const uint8_t MOUTH_FRAMES[N_MOUTHS][104] = {"]
    lines += ["  {" + ",".join(map(str, frame_bytes(m))) + "}," for m in MOUTHS[1:]]
    lines += ["};", ""]
    return "\n".join(lines)


def export():
    return {"rows": ROWS, "cols": COLS, "levels": LEVEL, "scroll_ms": SCROLL_MS,
            "states": [{"num": i, "name": STATES[i], "frames": [{"rows": r, "ms": d} for r, d in ANIMS[i]],
                        "message": MESSAGES.get(i, (None, 0))[0], "cycles": MESSAGES.get(i, (None, 0))[1]}
                       for i in sorted(STATES)],
            "mouths": MOUTHS[1:], "errors": ERRORS}


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--json":
        print(json.dumps(export()))
    else:
        out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "arduino-app/reachy-led/sketch/glyphs.h")
        out.write_text(header())
        print(f"wrote {out} ({len(STATES)} states, {sum(len(a) for a in ANIMS.values())} frames)")
