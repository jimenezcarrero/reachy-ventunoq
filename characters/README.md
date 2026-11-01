# Characters

A character is one folder. The engine (hearing, speaking, moving, dancing, LED, recovery) stays the same, and `CHARACTER=<folder>` tells it who to be.

```
characters/pumpkin/
├── profile.md          who she is: persona, rules, examples, greeting
├── proactive.json      what she says unprompted: nudges, riddles, arrivals, look prompts
├── stage.json          stagecraft: which sound goes with which moment, limits, a song she starts by name
├── move_sounds.json    moves paired with sounds; beat maps and steps of each dance
├── songs.json          the song plan read by tools/dance_cut.py
├── glyphs.py           her LED faces, 8x13, up to 8 brightness levels
├── sounds/             short clips by moment, sounds.json with origin and licence
└── tools/              the move tool the persona may use
```

## Making a Christmas tree

1. **Copy.** `cp -r characters/pumpkin characters/tree`, and rename `tools/pumpkin_move.py` if you like, updating `default_tools` in `profile.md`.
2. **Write the persona** in `profile.md`. Keep rules 3 to 5 (lost children, no personal data, nothing unfit for a child) whoever she becomes. The engine relies on two fixed lines: «¡A bailar!» ("Let's dance!") for a dance and the line in `look_line` for a look.
3. **Rewrite `proactive.json`**: arrivals, nudges, riddles, attention lines. Lines starting with `say:` are spoken word for word, with no model, which is the safe choice for any language the model handles poorly.
4. **Draw the faces** in `glyphs.py`. The state numbers are the contract with the engine and the sketch: keep the numbers and names, change the frames. Then flash:
   ```bash
   python3 characters/tree/glyphs.py
   cp -r arduino-app/reachy-led ~/ArduinoApps/ && arduino-app-cli app restart ~/ArduinoApps/reachy-led
   ```
   One LED sketch holds one character's faces, so changing character means flashing again.
5. **Swap the sounds.** 24 kHz mono WAVs named `<moment>_<n>.wav`, listed in `stage.json`. `tools/sfx_prepare.py` cuts and levels them.
6. **Choose the songs.** Decode each piece to `<piece>.wav` (24 kHz mono) in a folder with a `sources.json` naming title, url, license, artist and sha256 for each piece, list them in `songs.json`, and run:
   ```bash
   .venv/bin/python tools/dance_cut.py FOLDER          # a table of limits and beat fit, nothing written
   .venv/bin/python tools/dance_cut.py FOLDER --write  # cuts the clips, writes beats and steps
   ```
   `named_song` in `stage.json` is optional: a pattern for how Whisper writes the song's name, and the item it starts.
7. **Check the costume.** The limits in `tools/dance.py` and `stage.json` come from the pumpkin shell. A tree with a star on top needs its own: start small, and do not reuse these numbers.
8. **Switch.** `CHARACTER=tree install/setup.sh` writes the service for her and fetches `sounds.json`'s songs.

## What still lives in the engine

Some things are not per character yet: the three languages and their voices (`PIPER_VOICES` in `backend/tts_shim.py`), the patterns for "what do you see" and "dance", and the safety filter `UNSAFE`. A different voice per character means editing the shim. Only the pumpkin has lived a real Halloween, so expect a second character to find what we missed.
