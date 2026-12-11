"""LED matrix states, animations and messages of the Christmas tree, for the reachy-led Arduino App.

Same format as characters/pumpkin/glyphs.py (levels '#'=7, '*'=5, '+'=3, ':'=1, '.'=0). The engine-wide states
(WAIT_ROBOT, ERROR, HOT, HOST_STALE) keep the pumpkin's pictures and numbers. New here: a clock face for the
minutes to the next carol (NEXT), a countdown to Christmas or Reyes (DAYS), and the bell that rings the hour.
NEXT and DAYS draw their number from the state's arg with the 3x5 DIGITS below; their frames here use an example
number, for the previews.
"""

import importlib.util
import json
import sys
from pathlib import Path

ROWS, COLS = 8, 13
LEVEL = {"#": 7, "*": 5, "+": 3, ":": 1, ".": 0}
STATES, ANIMS, MESSAGES = {}, {}, {}

_spec = importlib.util.spec_from_file_location("pumpkin_glyphs", Path(__file__).resolve().parents[1] / "pumpkin/glyphs.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)
grid, dim, shift, overlay = P.grid, P.dim, P.shift, P.overlay
BLANK = ["." * COLS] * ROWS


def state(num, name, frames, message=None, cycles=1):
    STATES[num] = name
    ANIMS[num] = [(grid(f) if isinstance(f, str) else f, ms) for f, ms in frames]
    if message:
        MESSAGES[num] = (message, cycles)


def put(rows, y, x, ch):
    r = list(rows[y])
    r[x] = ch
    rows = list(rows)
    rows[y] = "".join(r)
    return rows


def paste(rows, pic, y0, x0, ch=None):
    """Draw pic (list of strings, '.' transparent) at (y0, x0); ch replaces every lit level."""
    for dy, line in enumerate(pic):
        for dx, c in enumerate(line):
            if c != "." and 0 <= y0 + dy < ROWS and 0 <= x0 + dx < COLS:
                rows = put(rows, y0 + dy, x0 + dx, ch or c)
    return rows


# ---- the tree -------------------------------------------------------------------------------------------
# The tree at level 3; bulbs twinkle between bright (#, *) and unlit (:, darker than the tree).
TREE = grid("""
......#......
.....+++.....
....+++++....
...+++++++...
..+++++++++..
.+++++++++++.
+++++++++++++
.....:::.....
""")
LIGHTS = [(2, 5), (2, 7), (3, 4), (3, 8), (4, 6), (4, 3), (4, 9), (5, 2), (5, 5), (5, 8), (5, 10), (6, 1),
          (6, 4), (6, 7), (6, 11)]
GROUP_A = LIGHTS[0::2]
GROUP_B = LIGHTS[1::2]


def tree(levels, star="#", sparkle=False):
    """The tree with each light at levels[i] ('.' = off) and the star."""
    rows = list(TREE)
    for (y, x), c in zip(LIGHTS, levels):
        if c != ".":
            rows = put(rows, y, x, c)
    rows = put(rows, 0, 6, star)
    if sparkle:
        rows = put(put(rows, 0, 5, "+"), 0, 7, "+")
    return rows


# irregular twinkle: each bulb has its own rhythm, so no two frames look alike
TWINKLE = ["#*:*#:*#*:#*:#*", "*#*:*#:*#*:#*:#", ":*#*:*#:#*#:*#*", "*:*#*:#*:#*#:*#",
           "#*:#:*#*:*#*#:*", "*#:*#*:#*:*#*#:"]
TWINKLE_MS = [420, 380, 460, 400, 440, 390]

# ---- digits and icons for the countdowns ------------------------------------------------------------------
DIGITS = [d.split() for d in (
    "### #.# #.# #.# ###", ".#. ##. .#. .#. ###", "### ..# ### #.. ###", "### ..# ### ..# ###",
    "#.# #.# ### ..# ..#", "### #.. ### ..# ###", "### #.. ### #.# ###", "### ..# ..# .#. .#.",
    "### #.# ### #.# ###", "### #.# ### ..# ###")]
BELL = ["..#..", ".***.", ".***.", ".***.", "*****", "..#.."]
GIFT = [".#.#.", "..#..", "**#**", "*.#.*", "*.#.*", "**#**"]
CROWN = ["#.#.#", "#.#.#", "#####", "*.*.*", "#####", "....."]


def number_panel(icon, n, bar=None):
    """Icon on the left, n (0..99) in 3x5 digits on the right; bar = share of the hour gone, on the bottom row."""
    rows = paste(BLANK, icon, 0, 0)
    s = str(max(0, min(99, n)))
    xs = [8] if len(s) == 1 else [6, 10]
    for d, x0 in zip(s, xs):
        rows = paste(rows, DIGITS[int(d)], 1, x0, "#")
    if bar is not None:
        lit = round(bar * COLS)
        rows[7] = ":" * lit + "." * (COLS - lit)
    return rows


# ---- states (numbers are the protocol: the engine-wide ones match the pumpkin) ----------------------------
# 0 boot: the trunk, then the tree grows row by row from the bottom, the bulbs come on one by one, the star flashes
boot = [(["." * COLS] * 7 + [TREE[7]], 250)]
for top in range(6, 0, -1):
    boot.append((["." * COLS] * top + TREE[top:7] + [TREE[7]], 110))
order = sorted(range(len(LIGHTS)), key=lambda i: (-LIGHTS[i][0], LIGHTS[i][1]))
lit = ["."] * len(LIGHTS)
for i in order:
    lit[i] = "#"
    boot.append((put(tree(lit), 0, 6, "."), 70))
boot += [(tree(["*"] * len(LIGHTS), star=c), 120) for c in ":+*"]
boot += [(tree(["#"] * len(LIGHTS), sparkle=True), 300), (tree(["*"] * len(LIGHTS)), 200)]
boot += [(tree(l), ms) for l, ms in zip(TWINKLE, TWINKLE_MS)]
state(0, "BOOT", boot)

state(1, "WAIT_ROBOT", P.ANIMS[1], message=P.MESSAGES[1][0], cycles=P.MESSAGES[1][1])

# 2 loading: snow falls and settles on the ground
FLAKES = [(0, 2), (2, 9), (1, 5), (3, 12), (0, 7), (2, 0), (1, 10), (3, 4)]
loading = []
for t in range(12):
    rows = list(BLANK)
    for y0, x in FLAKES:
        y = (y0 + t) % 7
        rows = put(rows, y, x, "*" if y % 2 else "+")
    ground = min(COLS, t + 1)
    rows[7] = "+" * ground + "." * (COLS - ground)
    loading.append((rows, 180))
state(2, "LOADING", loading)

# 3 idle: the tree twinkles; the host alternates it with NEXT and DAYS
state(3, "IDLE", [(tree(l), ms) for l, ms in zip(TWINKLE, TWINKLE_MS)])

# 4 chime: the bell swings and rings before each carol (the host repeats it once per stroke of the hour)
BIG_BELL = ["...#...", "..###..", ".#####.", ".#####.", ".#####.", "#######"]


def bell(dx, ring):
    rows = paste(BLANK, BIG_BELL, 0, 3 + dx)
    rows = put(rows, 7, 6 + dx, "#")  # clapper
    if ring:
        for y in (1, 3, 5):
            rows = put(put(rows, y, 0, "+"), y, 12, "+")
        rows = put(put(rows, 2, 1, ":"), 2, 11, ":")
    return rows


state(4, "CHIME", [(bell(-1, False), 160), (bell(0, True), 140), (bell(1, False), 160), (bell(0, True), 140)])

# 5 heard: a note bounces when she catches «canta» or «para»
NOTE = ["....##", "....#.#", "....#..#", "....#", ".####", "#####", ".###"]
state(5, "HEARD", [(paste(BLANK, NOTE, 1, 3), 150), (paste(BLANK, NOTE, 0, 3), 150),
                   (paste(BLANK, NOTE, 1, 3), 150), (paste(paste(BLANK, NOTE, 1, 3), ["*"], 0, 1), 250)])

# 6 next: minutes to the next carol, with a bar that fills as the hour goes by (example: 42 min, so 18 gone)
state(6, "NEXT", [(number_panel(BELL, 42, 18 / 60), 1000)])

# 7 carol: the bulbs flash on the beat, two groups taking turns, after the title scrolls once
BEAT_HOLD_MS = 3000
BEAT_B_FIRST = 3


def beat(group, lvl):
    levels = []
    for i, p in enumerate(LIGHTS):
        levels.append(lvl if p in group else ":")
    return tree(levels, star="#", sparkle=lvl == "#")


# The host sends each beat (arg = title + 1000 * (1 or 2), alternating): the sketch restarts group A or B at the beat, so
# the flashes follow the music's own clock; the last frame of each group holds until the next beat.
carol = []
for g in (GROUP_A, GROUP_B):
    carol += [(beat(g, "#"), 120), (beat(g, "*"), 130), (beat(g, ":"), BEAT_HOLD_MS)]
state(7, "CAROL", carol, message="(title)", cycles=0)  # cycles 0: the title scrolls once, at the start

state(8, "ERROR", P.ANIMS[8], message=P.MESSAGES[8][0], cycles=P.MESSAGES[8][1])
state(9, "HOT", P.ANIMS[9], message=P.MESSAGES[9][0], cycles=P.MESSAGES[9][1])

# 10 sleep (22:00 to 8:00, or the button): only the outline, very dim, so it doesn't light the room; a z drifts up
OUTLINE = grid("""
.....:.......
....:.:......
...:...:.....
..:.....:....
.:.......:...
:::::::::::..
....:::......
.............
""")
# a small z rises from the tip of the tree and fades
sleep = [(paste(OUTLINE, ["+"], y, x), 650) for y, x in ((4, 11), (3, 11), (2, 12), (1, 12), (0, 12))]
sleep.append((OUTLINE, 2400))
state(10, "SLEEP", sleep)

state(11, "HOST_STALE", P.ANIMS[11], message=P.MESSAGES[11][0], cycles=P.MESSAGES[11][1])

# 12 days: days to Christmas (a present) or to Reyes (a crown); on the day itself the host scrolls a greeting
state(12, "DAYS", [(number_panel(GIFT, 14), 1000)])

# 13 hello: someone has come in; every bulb flares and the star throws rays
RAYS = ["#.#.#", ".###.", "#####", ".###.", "#.#.#"]
hello = [(tree(["#"] * len(LIGHTS), sparkle=True), 150), (paste(tree(["*"] * len(LIGHTS)), ["+.+", ".#.", "+.+"], 0, 5), 150),
         (tree(["#"] * len(LIGHTS), sparkle=True), 150), (tree([":"] * len(LIGHTS)), 120)] * 2
state(13, "HELLO", hello)

# 14 greeting: on the day itself the tree twinkles and the greeting scrolls (arg: index in GREETINGS)
GREETINGS = {"christmas": "FELIZ NAVIDAD - BON NADAL", "reyes": "FELICES REYES", "new_year": "FELIZ 2027 - BON ANY"}
state(14, "GREETING", [(tree(l), ms) for l, ms in zip(TWINKLE, TWINKLE_MS)], message="(greeting)", cycles=1)
ICONS = {"bell": BELL, "gift": GIFT, "crown": CROWN}  # DAYS arg = icon index * 100 + days


def ascii_upper(text):
    """The 5x7 font has no accents: Noël -> NOEL."""
    import unicodedata
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().upper()


def carol_titles():
    """Carol titles in the order of their CAROL arg: sorted ids of characters/christmas/carols.json."""
    pin = json.loads((Path(__file__).resolve().parent / "carols.json").read_text())
    return [ascii_upper(pin["carols"][i]) for i in sorted(pin["carols"])]
ERRORS = P.ERRORS
SCROLL_MS = P.SCROLL_MS


def export():
    return {"rows": ROWS, "cols": COLS, "levels": LEVEL, "scroll_ms": SCROLL_MS,
            "states": [{"num": i, "name": STATES[i], "frames": [{"rows": r, "ms": d} for r, d in ANIMS[i]],
                        "message": MESSAGES.get(i, (None, 0))[0], "cycles": MESSAGES.get(i, (None, 0))[1]}
                       for i in sorted(STATES)],
            "digits": DIGITS, "icons": {"bell": BELL, "gift": GIFT, "crown": CROWN}, "greetings": GREETINGS,
            "errors": ERRORS}


assert sorted(STATES) == list(range(len(STATES)))


def header():
    """glyphs.h for arduino-app/reachy-led/sketch: the pumpkin's tables, plus the panels, the texts picked by arg and the
    beat-locked carol (HAS_PANELS, HAS_ARG_MSG, BEAT_STATE)."""
    n = len(STATES)
    frames, first, count, ms = [], [], [], []
    for i in range(n):
        first.append(len(frames))
        count.append(len(ANIMS[i]))
        for rows, d in ANIMS[i]:
            frames.append((STATES[i], rows))
            ms.append(d)
    c_str = P.c_str
    arg_msgs = {by_name["CAROL"]: ("TITLE_MSG", carol_titles()), by_name["GREETING"]: ("GREET_MSG", list(GREETINGS.values()))}
    L = ["// Generated by characters/christmas/glyphs.py; do not edit.", "#pragma once", "#include <stdint.h>", ""]
    L += [f"#define ST_{STATES[i]} {i}" for i in range(n)]
    L += [f"#define N_STATES {n}", f"#define N_FRAMES {len(frames)}", f"#define N_ERRORS {len(ERRORS)}",
          f"#define SCROLL_MS {SCROLL_MS}", "#define HAS_PANELS 1", "#define HAS_ARG_MSG 1",
          f"#define BEAT_STATE ST_CAROL", f"#define BEAT_B_FIRST {BEAT_B_FIRST}", "",
          "const uint16_t ANIM_FIRST[N_STATES] = {" + ", ".join(map(str, first)) + "};",
          "const uint8_t ANIM_COUNT[N_STATES] = {" + ", ".join(map(str, count)) + "};",
          "const uint16_t FRAME_MS[N_FRAMES] = {" + ", ".join(map(str, ms)) + "};",
          "const uint8_t MSG_CYCLES[N_STATES] = {" + ", ".join(str(MESSAGES[i][1]) if i in MESSAGES else "0" for i in range(n)) + "};",
          "const char *const STATE_MSG[N_STATES] = {" + ", ".join(
              c_str(MESSAGES[i][0]) if i in MESSAGES and STATES[i] != "ERROR" and i not in arg_msgs else "nullptr" for i in range(n)) + "};",
          "const char *const ERROR_MSG[N_ERRORS] = {" + ", ".join(c_str(ERRORS[k]) for k in range(len(ERRORS))) + "};", ""]
    for name, texts in arg_msgs.values():
        L.append(f"const char *const {name}[{len(texts)}] = {{" + ", ".join(c_str(t) for t in texts) + "};")
    L.append("const char *const *const ARG_MSG[N_STATES] = {" + ", ".join(arg_msgs[i][0] if i in arg_msgs else "nullptr" for i in range(n)) + "};")
    L.append("const uint8_t ARG_MSG_N[N_STATES] = {" + ", ".join(str(len(arg_msgs[i][1])) if i in arg_msgs else "0" for i in range(n)) + "};")
    L += ["", "// 3x5 digits and 5x6 icons for NEXT and DAYS, row-major, 1 = lit (icons: level 0..7)",
          "const uint8_t DIGITS[10][15] = {" + ", ".join("{" + ",".join("1" if c == "#" else "0" for c in "".join(d)) + "}" for d in DIGITS) + "};",
          "const uint8_t ICONS[3][30] = {" + ", ".join("{" + ",".join(str(LEVEL[c]) for c in "".join(ic)) + "}" for ic in ICONS.values()) + "};",
          "#define ICON_BELL 0", "", "const uint8_t FRAMES[N_FRAMES][104] = {"]
    L += ["  {" + ",".join(map(str, P.frame_bytes(rows))) + "}, // " + name for name, rows in frames]
    L += ["};", ""]
    return "\n".join(L)


by_name = {name: num for num, name in STATES.items()}

if __name__ == "__main__":
    if sys.argv[1:] == ["--json"]:
        print(json.dumps(export()))
    elif sys.argv[1:]:
        Path(sys.argv[1]).write_text(header())
        print(f"wrote {sys.argv[1]} ({len(STATES)} states, {sum(len(a) for a in ANIMS.values())} frames)")
    else:
        print(f"{len(STATES)} states, {sum(len(a) for a in ANIMS.values())} frames")
