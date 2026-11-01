# M2: LED animations v2 (2026-10-29, flashed; owner visual check OK)

Owner (2026-10-29): board may sit visible next to the pumpkin -> good animations per state; errors as scrolling text
"E1: Model server down ..."; look for existing Arduino libraries/animations (R4 / UNO Q matrices are similar).

## Libraries found (on the board)
- Arduino_LED_Matrix (zephyr core 1.0.0): same API as UNO R4 (draw grayscale, loadFrame/loadSequence/next,
  playVideo). With ArduinoGraphics included it subclasses ArduinoGraphics: beginText/print/endText(SCROLL_LEFT)
  (blocking while scrolling) and endTextAnimation() to pre-render scrolling text into frames.
- ArduinoGraphics 1.1.4 (MPL-2.0) is in the CLI cache and used by official examples (declared in sketch.yaml).
  We use only its Font_5x7 table and our own non-blocking scroller (a blocking endText would stall Bridge calls).
- Example frame sets in /var/lib/arduino-app-cli/examples (weather, keyword-spotting heart, mascot game, air
  quality). VENTUNO voice-assistant examples are Python-only (no matrix animations).
- UNO R4 gallery (ArduinoCore-renesas 424e86ef, MIT): 26 animations + 14 icons, 12x8 bit-packed; decoded by
  led/r4_gallery.py (copy in led/third_party). Mostly generic tech art; offered as alternatives in the preview
  (hourglass, infinity loader, audio waveform, heartbeat line, load clock).

## Design (led/glyphs.py = single source)
13 states (numbers unchanged; new 12 SEEKING), 90 frames with per-frame durations, 4 mouth shapes, 10 error
texts. Messages: WAIT_ROBOT "CONNECT REACHY: USB + POWER", HOT "TOO HOT - COOLING DOWN", HOST_STALE
"HOST FROZEN", ERROR "E<n> <text>" (E4 = "MIC SILENT - UNPLUG ROBOT USB 10 S"). Scroll 70 ms/column.
SPEAKING arg 1..4 = mouth level from the host (planned: voice loudness at 10 Hz), else the built-in loop.

## Checks
- `arduino-cli compile --fqbn arduino:zephyr:ventunoq --profile default`: OK, 122868 B flash (11%), 39872 B RAM (15%).
  Warning "ArduinoGraphics claims samd, renesas_uno" (same library as the official examples use on this board).
- Not yet flashed: needs `arduino-app-cli app restart arduino-app/reachy-led` (owner OK), then
  `python3 led/led_demo.py` while someone watches the matrix (hardware-tested only after that).

## Boot animation v2 (owner: "the boot animation is the weaker")
Candle replaced: the pumpkin outline (dim, with stem) is traced clockwise from the stem with a bright head, the
carved eyes then mouth fade in, a full flash, candle flicker on the face, fade out, blank; ~4.9 s per loop, 35 frames.
Distinct from IDLE (outline + small face vs. full-matrix face). Recompiled: 123180 B flash (11%), 39872 B RAM.

## Faces inside the pumpkin (owner: "the pumpkin is a great idea, try it in other face animations if it fits")
IDLE, GREETING, LISTENING, THINKING, SPEAKING (+ the 4 lip-sync mouths), SLEEP, SEEKING now draw their face inside
the dim pumpkin outline ('+' skin, carving glows): greeting brightens the skin, listening lights the sides and
moves dots inwards, thinking wiggles the stem curl, sleep dims the skin with z's outside top-right, seeking
glows the watched side (eyes sweep +-1 only: +-2 hits the outline). Mouths use rows 4-6 only (level 4 = open
mouth with a dim inside). Not changed: LOADING, WAIT_ROBOT, ERROR, HOT, HOST_STALE (not faces).
Risk: smaller face may read worse from a distance; the old full-size faces are kept in
led/preview/full_face_v2.json and shown side by side in the preview. 90 frames, 122868 B flash (11%), compiled only.

## Flash and demo (2026-10-29T16:03:13+01:00)
Owner approved; `arduino-app-cli app restart arduino-app/reachy-led`: OK (sketch updated, container started).
`led/led_demo.py` ran all 12 states + stop (demo_2026-10-29.log), no router/Bridge errors on the host side.
Visual result (hardware-tested, owner's eyes, 2026-10-29): "they looks good" -- all states, scrolling texts,
faces inside the pumpkin outline and HOST_STALE accepted as they are. Not yet checked from visitor distance.
