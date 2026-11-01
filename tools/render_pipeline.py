"""Draw docs/img/pipeline.png, the map of who talks to whom. Needs Pillow: .venv-s2s/bin/python tools/render_pipeline.py"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SCALE = 2
W, H = 1120, 654
BG, CARD, LINE, TEXT, MUTED, BLUE, ORANGE = "#0b1020", "#121a30", "#34426a", "#dfe6f5", "#93a0bd", "#409cff", "#ff8a2a"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf"
img = Image.new("RGB", (W * SCALE, H * SCALE), BG)
d = ImageDraw.Draw(img)


def font(size, bold=False):
    return ImageFont.truetype(FONT.format("-Bold" if bold else ""), size * SCALE)


def box(x, y, w, h, title, lines=(), accent=LINE):
    d.rounded_rectangle([x * SCALE, y * SCALE, (x + w) * SCALE, (y + h) * SCALE], 10 * SCALE, fill=CARD, outline=accent, width=2 * SCALE if accent != LINE else SCALE)
    d.text(((x + 12) * SCALE, (y + 9) * SCALE), title, font=font(14, True), fill=TEXT if accent == LINE else accent)
    for i, line in enumerate(lines):
        d.text(((x + 12) * SCALE, (y + 31 + i * 17) * SCALE), line, font=font(11.5), fill=MUTED)


def arrow(points, label=None, at=None, colour=BLUE, both=False):
    pts = [(x * SCALE, y * SCALE) for x, y in points]
    d.line(pts, fill=colour, width=2 * SCALE, joint="curve")

    def head(a, b):
        (x0, y0), (x1, y1) = a, b
        n = max(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5, 1)
        ux, uy = (x1 - x0) / n, (y1 - y0) / n
        s = 8 * SCALE
        d.polygon([(x1, y1), (x1 - ux * s - uy * s * 0.55, y1 - uy * s + ux * s * 0.55), (x1 - ux * s + uy * s * 0.55, y1 - uy * s - ux * s * 0.55)], fill=colour)
    head(pts[-2], pts[-1])
    if both:
        head(pts[1], pts[0])
    if label:
        d.text((at[0] * SCALE, at[1] * SCALE), label, font=font(11), fill=TEXT)


def group(x, y, w, h, title, colour):
    d.rounded_rectangle([x * SCALE, y * SCALE, (x + w) * SCALE, (y + h) * SCALE], 14 * SCALE, outline=colour, width=SCALE)
    d.text(((x + 14) * SCALE, (y + 8) * SCALE), title, font=font(12, True), fill=colour)


d.text((24 * SCALE, 18 * SCALE), "One board, no cloud: nothing here leaves the VENTUNO Q", font=font(15, True), fill=TEXT)
group(16, 52, 216, 586, "Reachy Mini (USB)", MUTED)
group(248, 52, 856, 462, "VENTUNO Q, Linux side", BLUE)
group(248, 526, 856, 112, "VENTUNO Q, microcontroller side", ORANGE)

box(32, 84, 184, 74, "Camera", ["1080p, 2 frames/s", "frames are never stored"])
box(32, 176, 184, 74, "Microphones", ["4-mic array, echo canceller", "on the audio board"])
box(32, 268, 184, 58, "Speaker", ["her voice and her songs"])
box(32, 344, 184, 74, "Head and antennas", ["9 motors, scale 0.5", "inside the costume"])

box(270, 84, 230, 74, "presence.py", ["NanoDet person detector", "how many, where. Never who"])
box(270, 176, 230, 150, "live_talk.py", ["the stage manager:", "when to listen, when not", "barge-in (Silero VAD)", "moves, gestures, sway", "dances on the music's clock", "riddles, nudges, freeze watch"], BLUE)
box(270, 360, 230, 58, "Reachy SDK daemon", ["poses to motors"])
box(270, 438, 330, 58, "supervisor.sh", ["starts it all, restarts what fell"])

box(556, 84, 210, 74, "flags in run/", ["sleep, show, mute:", "plain files, one per switch"])
box(556, 176, 210, 74, "speech-to-speech", ["Hugging Face, unmodified", "turns, history, realtime API"])
box(556, 278, 210, 126, "tts_shim.py", ["Whisper: which language?", "did they ask me to look,", "to dance, to sing?", "safety filter", "Piper voices"], BLUE)
box(830, 84, 254, 74, "Lateral button", ["GPIO 79: tap to sleep or wake,", "she lowers her head first"])
box(830, 196, 254, 108, "Gemma 4 E4B", ["on the NPU, two HTP sessions", "hears the audio itself", "sees one frame when asked", "10.5 tokens/s"], ORANGE)
box(830, 330, 254, 74, "Piper + Whisper-base", ["on the CPU cores", "es, ca and en voices"])
box(270, 556, 812, 66, "reachy-led sketch", ["15 animated states on the 8x13 matrix; shows HOST FROZEN by itself if the heartbeat stops"], ORANGE)

arrow([(216, 121), (270, 121)])
arrow([(216, 213), (270, 213)], "16 kHz", (222, 196))
arrow([(270, 297), (216, 297)], "sound", (225, 280))
arrow([(270, 389), (216, 389)], "poses", (225, 372))
arrow([(385, 158), (385, 176)])
arrow([(385, 326), (385, 360)])
arrow([(830, 121), (766, 121)], "sleep", (782, 104), colour=ORANGE)
arrow([(556, 121), (528, 121), (528, 195), (500, 195)])
arrow([(500, 228), (556, 228)], both=True)
d.text((505 * SCALE, 233 * SCALE), "realtime", font=font(10), fill=TEXT)
arrow([(661, 250), (661, 278)], both=True)
arrow([(556, 310), (500, 310)], "asked", (510, 293), colour=ORANGE)
arrow([(766, 300), (800, 300), (800, 250), (830, 250)], "chat", (770, 232), both=True)
arrow([(766, 367), (830, 367)], both=True)
arrow([(560, 496), (560, 556)], colour=ORANGE)
d.text((572 * SCALE, 532 * SCALE), "router socket, heartbeat", font=font(11), fill=TEXT)

out = Path(__file__).resolve().parents[1] / "docs/img/pipeline.png"
img.save(out, optimize=True)
print(out.name, out.stat().st_size)
