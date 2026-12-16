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

## The star (hardware-tested, 2026-12-14, skin on, owner watching)

With the motors off (daemon started without its wake-up, stopped with `stop-awake`, no "Putting Reachy Mini to sleep" in its log), the antennas rest where the magnets leave them, which varied by 1.5° between two settlings, and so did the limp head: 19.6° then 28.8° down. `tools/star_contact.py` measured the contact instead: all motors enabled together (the daemon pins every target first, so nothing jumps), the head and body held and guarded, the antennas opened 8° and closed at 1°/s until each stopped while its target went on. The halves touch at right +20.18°, left −23.91°, spread 0.08° and 0.00° over 3 cycles; none hit the 2° inward cap. That is the tree's rest angle.

`--separate` pulled the halves apart only, 3 cycles. The magnets hold them together until the target is 4.5° (right) and 3.0° (left) open; with the target 8° open the antennas reach 1.7° and 1.2° and stay there; a 5° pop in 0.15 s reaches 0.6° and 0.5°. The antenna motors are soft by design (P 200, the head's 300), so opening the star means a motor straining against the magnets for a degree or two. The star therefore stays closed through every carol, held at contact with no strain; the dances keep their head and body.

## Opening the star after all (hardware-tested, 2026-12-14, owner watching)

The slow pulls above never opened it, and neither did aiming the antennas upright, nor steps of 20 to 35° past upright held 2 s each: the antennas turned 9-10° from the star and stopped there, from about 65 % to about 98 % of the antenna motors' effort (calculated from the lag at their P 200: their current cannot be read here). The owner's hand opens it with each antenna turned 48-56° from the star. Then a single quick pull, the targets 35° past upright within 0.5 s, opened it: 3 of 3 times, letting go in 0.46-0.55 s, 12-18° from the star, peak effort about 80 %, the brake (target put back 2° past the antenna once it is 12° out) holding the overshoot to about 2°. The slow close (5°/s to 30° from the star, then 1°/s with up to 6° of lag through the friction at 9-12°, at most 2° past) seated it 4 of 4 times within 0.44°, in 16.5-22 s, at no more than 10 % effort; the magnets grab with about 2° to go. Earlier, a close from wide open had stopped at 8.5° because a 0.8° "touching" rule took friction for contact.

Owner: the star opens for each carol and closes after the bow. `tools/star.py` holds those tested settings (`stage.json` "star"); while dancing each antenna stays between 15° off the star and 30° past upright, and all ten dances fit (calculated). A simulated day opened and closed it at all 16 carols, the one cut by «basta» included, with every pose inside the limits. Then, at the owner's suggestion, the close at the SDK sleep move's pace (its antennas sweep 175° in 2 s): one smooth move to 2° past the star in 2 s, held 1 s. After `star.open_star` opened it 3 of 3 times, that seated it 3 of 3 within 0.35°, in 3.2 s, the halves meeting at 14-53°/s, no harder than the slow close's 22-64°/s: the motors' softness cushions it. It is the default now, with the slow close as the fallback. Not yet tested: a carol with the robot.

## The head in the skin (hardware-tested, 2026-12-14, owner watching, nothing touched)

`tools/skin_limits.py lift`: from where the head rests limp (pitch 27.7° down, x −22 mm, z −44 mm, relative to the body) to upright along a minimum-jerk path, held 4 s, lowered the same way, motors off. Over 3 s it rose 11 mm but did not tip back, and the guard stopped it at 12° of pitch lag. Over 6 s it rose first, lagged up to 10.3°, then tipped back and held upright within 2.4° and 3.2 mm, a little up and low: the skin's weight. Lowered, it ended 0.1 mm from where it started. The clock now lifts the head over 6 s when she wakes (it was 1.2 s) and lowers it over 6 s to that resting pose before the motors go off: before, she would have gone limp upright and the head would have dropped 44 mm. At the owner's request, faster with the guard at 20°: lifts in 4 s and 3 s peaked at 10.7° and 12.4° of pitch lag, were upright by the end of the move without overshoot, and held the same offset; lowering in 4 s and 3 s erred at most 3.8°. Then 2 s: peak lag 14.7°, upright by the end of the move without overshoot, lowering within 4.1°. The clock lifts and lowers in 2 s now.

## The body in the skin (hardware-tested, 2026-12-14, owner watching)

`tools/skin_limits.py turn`: the head lifted, upright on the body, and the body turned in steps, back to straight between them. ±10° and ±20° in 2 s moves and ±30° in 4 s moves each reached within 0.6° and held, the head within 2.5° of upright on the body throughout. The body lags with speed, up to 4° at about 19°/s; a 30° move in 2 s (about 28°/s) passed 5° of lag and the guard stopped it, though nothing was in the way. The ±30° body limit set before the skin arrived is now tested.

## The head on the body (hardware-tested, 2026-12-14, owner watching)

`tools/skin_limits.py head`: the body straight, the head upright, then each direction in growing steps (a move at about 12°/s, held 0.8 s, back upright), each step first checked against the SDK's kinematics. How far the head sat off its target, beyond its usual offset, was recorded at each step. A first pass that stopped at 3° of extra shortfall stopped nearly every direction at its first step: the skin's weight pulls differently in each pose. Without the early stop, every direction ran to its largest step, the shortfall level or growing smoothly to 4-7°, which looked like sag and not contact. A roll to the right first hard-stopped because the head was still swinging from the previous direction; with a 1 s settle before each direction it ran clean.

The owner, watching, saw what the numbers did not: the head touched the skin at the last two pitch-up steps (21° and 24° up) and at the last roll step to one side (21°). A light touch is pushed through without a clear sign in the readings, so the eyes decide. Clean: pitch down to 24°, pitch up to 18°, roll to 18°, yaw to 40° each way. Repeated with the owner naming each touch: looking up, 15° clean and 18° touched (the guard also stopped that move, 10.8° behind); the side tilts clean to 18° both ways, twice. The dance limits sit 3° inside the last clean step: pitch −12° (up) to +21° (down), roll ±15°, yaw ±35° (5° inside 40°).

## Carols on the robot (hardware-tested, 2026-12-14/15, owner watching)

The first full carol (Jingle Bells) ran start to finish: bell, star opened, 69.5 s of dance, star closed, head lowered, motors off. The owner saw the cheeks touch the front of the body. Held-pose tests then showed a sideways tilt with a turn the same way swings the lowered cheek forward: at a 15° tilt the left cheek was clear to a 15° turn (close at 20°), the right to 15° (touched at 20°). A recording of the commanded and real head, 10 times a second, showed why held poses were not enough: on quick moves the head swings past its command, up to 18-19° sideways when 12-15° was asked. Limits now: roll ±12°, and a cheek cap on the turn falling from 35° to 12° (left) / 9° (right) at 15° of tilt; the overshoot still takes the real head past them in places.

The owner's feedback reshaped the antennas three times. The pack's own antenna track is 85-100 % slow sweeps (at most 2 % on the beat): in our ±30° it became a drift ("not rhythmic"). A flick on every beat was rhythmic but late, its lowest point 120 ms after the beat (the soft motors follow about 0.14 s late). Strokes on every attack in the audio bottomed out on time but doubled the tune with the accompaniment. Now one stroke per melody note, left and right in turn (owner: «TAN tan tan» is left, right, left), bottoming out 0.14 s early: the written melody where there is one (`melodies.json`: Jingle Bells, transcribed for this repository and matching the recording's top voice 82 % of the time; the pack's `scores.py` for four carols, 86-94 %), else the notes heard in the top voice (`tools/carol_melody.py`; on Jingle Bells it finds 75 % of the written notes). The star now closes with the head centred and upright, then the head goes down (owner). Volume: full in the day, the owner found it right.

All ten carols in a row at full volume (recorded): each ran to the end; the star opened in 9 of 10 (in The Midnight Bell the quick pull gave up after 3 s, as designed, and she danced with it closed); the antennas' lowest points landed within about 20 ms of the melody notes (median, recording every 110 ms), swinging 104-135 % of their command; the real head reached 13-19° sideways against 12° asked, and in Good King Wenceslas the left cheek's real pose (16.5° tilt, 21.8° turn) went past the confirmed clear pose.

## The owner's notes on the ten carols, and what changed (2026-12-16)

A second run of all ten (all to the end; the star held once more, now in O Come, All Ye Faithful). The owner, by number: 1 not quite vertical before resting; 2, 4, 9 more moves than the tune; 3 and 7 the best sync but a bit late; 5 no antennas; 6 bad sync; 8 can be polished; 10 not strong enough, and the back of the head hit the costume.

- Extra moves (2, 4, 9) and bad sync (6) were the carols whose strokes came from notes heard in the audio. Deck the Halls, Joy to the World, We Wish You a Merry Christmas and Silent Night are now written out in `melodies.json`, each fitted to its arrangement bar by bar (the arrangements differ in places: Deck the Halls' last fa-la-la, a rest instead of the second "and heaven and" in Joy to the World); against the recordings' top voice they match 71, 67, 60 and 79 % (the pack's exact scores score 86-94 %, so the rest is mostly the pitch tracker on quick notes). Cleaning the heard notes instead did not help: on Jingle Bells it found 67 % of the written notes. The Midnight Bell (8) follows its own source's verse and bridge, its bells and answers included: 98 notes.
- Late (3, 7): head and body follow 0.21 s behind their command (cross-correlation in nine carols), and the pack builds in only 0.09 s: the head now leads by 0.12 s. The carols' player reaches the speaker 0.15-0.27 s after it starts (median 0.24 on the monitor, `tools/sound_delay.py`; 0.19 had been measured for the pumpkin's player), so each carol now takes its music clock from the speaker monitor: tested on three carols, it found the music 0.20-0.23 s after start. The antennas lead by 0.12 s.
- No antennas (5): a second, harder pull (40° past upright in 0.4 s) when the star holds.
- Not vertical (1): the head held upright sags 2.2° to her right, 1° sideways, 1° up and 3 mm; centring now aims the other way by that much.
- Strength (10): What Child Is This? strikes at full depth. The hit on the back of the head came at 27-28 s, the head turned 34° while looking up 14-16° when 8° up was asked: the overshoot again, and a turn with a look up, never measured. A light zero-phase smoothing of the head path (0.04 s) is in; its effect on the overshoot is not measured yet.

A third run with these changes was stopped during Good King Wenceslas (the music disturbed someone studying). Its first two carols: the speaker clock found the music 0.11 and 0.19 s after start (it would have been assumed 0.24), and the real head now trails the pack's frames by 60-90 ms, close to the 0.09 s the pack builds in: on the beat. But the antennas struck 100-120 ms before the notes: the head's 0.12 s lead is applied to the whole frame, antennas included, on top of their own 0.12 s. They trail their command by 105-110 ms, so they now get only that minus the frame's lead (`star.antenna_lag_s`). The fixed centring trim helped the turn but worsened the tilt (roll +2.6-2.7° after the dance against +0.7-1.3° held still): friction leaves the head differently after each dance, so centring now measures and nudges by the difference. And the stop itself was abrupt: the test mode had no handler for the stop signal, so the program died with the motors holding her mid-dance; a stop now cuts the music, closes the star and lowers the head first (tested in simulation).

## The head's overshoot, modelled (calculated, 2026-12-16)

With the robot asked to stay still and silent, the recordings of the full run of ten carols were used to fit a second-order model of each head axis (commanded to real, plus a delay), on five carols and checked on four others. The side tilt rings at 1.43 Hz with damping 0.35, a pendulum under the skin's weight; turn (2.39 Hz) and nod (1.91 Hz) are well damped (0.70). The model fits within 2-3° rms and gets turn and nod peaks about right, but it underestimates side-tilt peaks (12.6-14.0° predicted where 13.2-16.7° were recorded), so its answers are a guide. Asked to compare fixes for the side tilt, it predicts the 0.04 s smoothing barely helps (mean peak 13.4° against 13.5° with nothing) and a zero-vibration input shaper (each move split in two, half a damped swing apart, its mean delay taken out ahead) keeps every carol at or under the commanded 12° (mean 11.6°) and the real path closer to the intended one. The shaper replaces the smoothing (`limits.shape_roll`).

The back of the head met the costume when the head turned 34° while looking up 14-16° (What Child Is This?); that combination was never measured. Until it is, a cautious cap (`limits.nape`, marked not measured): past a 15° turn the look-up allowed falls from 12° to 5° at 35°. It changes 0.9 s of What Child Is This? and nothing in the other nine.

## Still to do, on the robot (owner present)

1. A recorded run of all ten when the music disturbs nobody: antenna timing (single lead now), measured centring, the star's retry, the side-tilt shaper against the overshoot, and the turn with a look up measured with the owner watching; written melodies for the five carols that still use heard notes; a second try when the star does not open. Head translations (x, y, z) are still the small values set before the skin arrived.
2. The pack's `beat_check` for `sync.lead_s`; then one carol watched; then the clock.
3. The ears with real voices, the TV on, and over the music.
4. Enable the service (`christmas-led` was flashed and made the default App by the owner on 2026-12-12).
