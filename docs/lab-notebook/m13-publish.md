# Getting ready to share: the clean tree on the robot (2026-11-01)

The repository was rebuilt as `reachy-ventunoq`, with the character in `characters/pumpkin/`, and tested before anything was published. The installer and tests ran on the build board, in a separate folder, with the robot in normal use before and after.

## Installer, from zero, in a fresh folder (hardware-tested, this board)

`install/setup.sh` ended with exit 0 and built both Python environments, the upstream clones, the small caches and the service unit. Songs, Silero, NLTK and the recorded moves really came from the network. Python wheels (`WHEELHOUSE`) and big models (`ASSET_CACHE`) came from local copies, with sha256 checked for the models.

- Locks: 158 of 158 hashes match a real wheel, but pip's `--require-hashes` path itself did not run.
- `install/system.sh` did not run: it needs root, and this board already has what it installs.
- Not run: a factory-fresh board.

Found by this run, all fixed:
- Commons answered 429 with `Retry-After: 600`. The fetcher capped its wait at 120 s, kept hitting the limit and would have given up. It now honours the header.
- A re-run downloaded every song again, because clips rarely match their recorded hash (the record rounds start and gain). It now checks the clip's length.
- `live_talk.py` could reach the Hugging Face Hub from a networked board. The supervisor now sets offline mode.

Clips cut on the board against the originals: all 10 within one sample at 24 kHz, 0-0.6 % RMS difference when aligned.

## Same behaviour as the live robot (calculated)

The session (instructions, tools, greeting) is identical to the live one, and `glyphs.h` is byte-identical apart from its first comment. `move_sounds.json` is unchanged. A second character folder is picked up by the session, the shim and the LED tool, with no song by name; no other character has been built.

## End to end (hardware-tested, NPU, robot off)

Stack from the fresh tree, up in 84 s. Three synthetic questions (es, es, ca), each after a greeting: first audio 5.0, 5.5 and 2.9 s after the question, the Catalan one answered in Catalan.

## On the robot (hardware-tested, no costume, nobody watching)

Round 1, muted, simulated visitor, 13:32-13:37: 6 replies, 12 moves, a look from a real camera frame described in 4.7 s, song 3, and the Lacrimosa to the end, with real head roll -9.3..8.8, pitch -4.7..3.3, yaw -9.9..3.2. Sleep through `backend/sleep.sh`: asleep at 13:37:42, awake at 13:37:44.

Round 2, normal, real mic, camera and speaker, sound on, 13:37-13:40: session open, audio check healthy, 2 replies to the empty room, song 1 played to the end, roll -10.1..10.0, pitch -4.7..6.1, yaw -2.8..5.4.

Across both rounds: 0 server errors, 0 failed moves, 0 tracebacks, all head peaks inside the approved range.

Not tested from this tree: a real visitor's voice, flashing the LED sketch (the sketch on the board is the same but for one comment, and the LED client ran against it), the lateral button, a reboot into the new unit, and any robot run in the costume.

## Latency, corrected

On the 21 real visitor turns of 2026-10-31 from 21:35: 4.4 s median to first audio, 9 in 10 under 5.9 s. The 2.55 s of m6-models is clean synthetic speech, before language id.
