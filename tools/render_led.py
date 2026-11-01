"""Draw a character's LED states as animated GIFs for the docs, from the same frames and timings the sketch plays.

Needs Pillow, which the speech environment has: .venv-s2s/bin/python tools/render_led.py [OUT_DIR]
Writes led-<state>.gif for each state and led-tour.gif, one larger pass through a visit.
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import character  # noqa: E402

sys.path.insert(0, str(character.DIR))
import glyphs  # noqa: E402

BOARD, OFF, LED = (18, 26, 48), (36, 48, 79), (64, 156, 255)  # the real matrix is blue
TOUR = [("BOOT", 1), ("IDLE", 1), ("GREETING", 1), ("LISTENING", 1), ("THINKING", 1), ("SPEAKING", 2), ("DANCING", 5), ("LOOKING", 1), ("SLEEP", 1)]


def draw(rows, cell):
    """One frame: a dim dot for each LED, lit ones brighter with the 8 levels of the matrix and a soft glow."""
    w, h = glyphs.COLS * cell, glyphs.ROWS * cell
    pad = cell // 2
    size = (w + 2 * pad, h + 2 * pad)
    glow, dots = Image.new("RGB", size, BOARD), Image.new("RGB", size, BOARD)
    g, d = ImageDraw.Draw(glow), ImageDraw.Draw(dots)
    r = cell * 0.34
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            v = glyphs.LEVEL.get(c, 0) / 7
            cx, cy = pad + (x + 0.5) * cell, pad + (y + 0.5) * cell
            box = (cx - r, cy - r, cx + r, cy + r)
            if v:
                tone = tuple(int(b + (l - b) * (0.25 + 0.75 * v)) for b, l in zip(BOARD, LED))
                g.ellipse(box, fill=tuple(int(b + (l - b) * v) for b, l in zip(BOARD, LED)))
                d.ellipse(box, fill=tone)
            else:
                d.ellipse(box, fill=OFF)
    glow = glow.filter(ImageFilter.GaussianBlur(cell * 0.33))
    return Image.blend(dots, Image.composite(glow, dots, Image.eval(glow.convert("L"), lambda p: min(255, p * 3))), 0.45)


def save(frames, path):
    images = [draw(rows, cell) for rows, cell, _ in frames]
    palette = images[len(images) // 2].quantize(colors=48, method=Image.Quantize.MEDIANCUT)
    images = [i.quantize(palette=palette, dither=Image.Dither.NONE) for i in images]
    images[0].save(path, save_all=True, append_images=images[1:], duration=[max(30, m) for _, _, m in frames], loop=0, optimize=True, disposal=1)


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else character.ROOT / "docs/img")
    out.mkdir(parents=True, exist_ok=True)
    by_name = {name: num for num, name in glyphs.STATES.items()}
    for num, name in glyphs.STATES.items():
        save([(rows, 14, ms) for rows, ms in glyphs.ANIMS[num]], out / f"led-{name.lower()}.gif")
    tour = []
    for name, times in TOUR:
        for _ in range(times):
            tour += [(rows, 26, ms) for rows, ms in glyphs.ANIMS[by_name[name]]]
    save(tour, out / "led-tour.gif")
    print(sorted(p.name for p in out.glob("led-*.gif")), round(sum(p.stat().st_size for p in out.glob("led-*.gif")) / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
