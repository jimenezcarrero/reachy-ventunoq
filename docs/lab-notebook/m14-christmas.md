# M14 Christmas tree: carols on the hour, 2026-12-11

The owner's brief: Reachy wears Pollen's [Christmas tree skin](https://github.com/pollen-robotics/reachy-mini-skins/tree/main/Christmas_Tree_Skin), has no persona, and plays a carol every hour from 8:00 to 22:00, like a clock, then sleeps until morning. She sings on request too, looks at whoever comes into the main room, and the LED matrix shows the minutes to the next carol and the days to Christmas or Reyes. The skin is being printed: nothing here has moved the robot yet.

## Why not the Christmas Carols Space

[andito/christmas_carols](https://huggingface.co/spaces/andito/christmas_carols) needs SDK 1.15 or later (this board: 1.12.0, which the whole engine is pinned to), and plays its music through the daemon's `play_sound` and media server. Here, 1.12 has no such endpoint, and the media server fails without the GStreamer webrtc plugin (m5-robot). Its dance pack, [andito/reachy-mini-christmas-dances](https://huggingface.co/datasets/andito/reachy-mini-christmas-dances), is the SDK's recorded-move format and plays fine through our own audio path. It declares no licence, so `tools/get_carols.py` fetches it at install, pinned to revision `8e17ab4` with every file's sha256 in `characters/christmas/carols.json`, and it is never committed.

## The skin and the moves (calculated)

The pack's dances, measured from its frames: head yaw up to ±52°, pitch −16 to +25° (each carol opens dozing, head down 25°), roll ±19°, body ±58° (Joy to the World turns −130°), antennas ±115°. The skin has a three-tier skirt with its top tier under the chin, and two half-stars on the antennas that meet over the head. Pollen's instructions say to limit the antenna motors; the SDK config here has no antenna limit.

`tools/carol_moves.py` fits each dance to `stage.json` limits axis by axis, with the head taken relative to the body (the skirt turns with her): one factor per axis and dance, then a clip. The euler code matches scipy to 0.0003°, and an unfitted dance reproduces the pack's frames to 1e-5. With the starting limits (not measured: yaw ±20°, pitch −8 to +6°, roll ±6°, body ±30°, antennas ±0.3 rad), the head's yaw relative to the body keeps 61–91 % of its size: most of the turning in these dances is the body's. Pitch keeps 24–43 %, antennas 15 %.

## Two SDK behaviours that matter for the stars (read in the 1.12 source, checked in the logs)

- The SDK's sleep pose puts the antennas at ±3.05 rad (±175°). A daemon stop goes there by default, even from limp motors (`reset_to_sleep` re-enables position control first). `backend/daemon_ctl.sh stop-awake` stops it with `goto_sleep=false`; the tree's supervisor only stops it that way, and the tree rests at its own `stage.json` rest pose.
- The daemon can also send the robot to sleep when an app's slot frees ("idle reset"). On this board it never did: the pumpkin's daemon log has 66 "Putting Reachy Mini to sleep" lines, exactly its 66 stops, over 163 session ends, and no idle reset. Recheck after any SDK upgrade.

## The clock (simulated)

`tools/carol_clock.py --sim` runs a day in about 10 s: no robot, sound or LED, every commanded pose checked against the limits. Christmas Eve from 7:50, with scripted events:

| event | result |
|---|---|
| hours 8 to 22 | a carol at each, rung with 8, 9, 10, 12, 1, 2 … 10 strokes; gain 0.45 at 8 and 22, 0.6 at 21 |
| «canta» at 9:30, again at 9:35 | the first plays, the second is refused (10 min gap): a note on the matrix |
| «canta» at 10:52 | plays, and stands in for the 11:00 carol |
| «basta» during the 12:00 carol | cut |
| someone enters an empty room at 14:40, leaves, is back 5 min later | the first time a look and a carol; the second, nothing |
| network clock lost 16:00–17:30 | no 17:00 carol; «canta» at 17:10 still plays |
| «canta» at 23:00 | ignored: asleep, the mic is off |

46,988 commanded poses, none outside the limits, never the same carol twice in a row. The calendar gives the countdown to Christmas from 1 December, the greeting on 25 December, 1 January and 6 January, and the countdown to Reyes in between, checked on 12 dates. The board's RTC is not kept (it read 1970 on 2026-12-11), so after a power cut the time is wrong until NTP answers: hence no hourly carols until `timedatectl` says synchronised.

## The ears (simulated, synthetic voices)

`tools/carol_ears.py`: robot mic, Silero VAD, Whisper base (language token, then the first words until a match), only `{"word": "sing"|"stop"}` out. 16 phrases in Piper's Spanish, Catalan and English voices: 15 as expected. All 8 near misses stayed silent («vamos a cantar luego», «esto es para ti», «Bon Nadal a tothom», "she is a great singer"…). «para» alone is not a stop word: it also means "for". Found and fixed: Whisper heard a tightly cut "Stop!" as "Stub" (now 0.5 s of silence each side), and a short Catalan «Prou!» as "Pro" (now accepted alone). Still missed: the synthetic «¡Canta un villancico!», written "canto ambienzico". To test with real voices on the robot, with the music playing.

## The matrix (compiled, and checked on the host)

`characters/christmas/glyphs.py`: the tree, countdown panels, bell, note, greeting, night outline; previews from the same frames. The sketch gained, behind what each character's `glyphs.h` defines: texts picked by arg (carol titles, greetings), the NEXT and DAYS panels drawn from arg, and beats sent by the host that restart the bulbs' flash. Both characters compile for `arduino:zephyr:ventunoq` with no warnings; the pumpkin's build grows 240 bytes and keeps its behaviour. The sketch's `draw_panel`, compiled on the host with the generated header, matches the Python previews pixel for pixel in 7 of 7 cases. Not flashed yet.

## Still to do, on the robot (owner present)

1. With the skin on, small moves to measure the limits, the rest pose where the stars meet, and whether the head can rest limp there overnight.
2. The pack's `beat_check` for `sync.lead_s`; then one carol watched; then the clock.
3. The ears with real voices, the TV on, and over the music.
4. Flash `christmas-led` and make it the default App (owner's step), then enable the service.
