# M9 stagecraft: look, gestures and sound moments, night of 2026-10-30

Owner: "maybe follow people or focus in them when they speak? What about the sound and the movement that we prepare?
where they fit?" Sound stays off overnight. Settings in stage.json, read at each session. Fallback: git tag
pre-night-2026-10-30. Everything below is muted: the voice, the clips and their level have NOT been heard.

## Limits (calculated from the moves the owner approved in the costume, at scale 0.5, through Scaled)
yaw -13.3..9.7, pitch -11.7..11.2, roll -13.3..13.5, body yaw -20..9 degrees. Costume clearance itself was never
measured; this is only "no further than what already ran". First run at 12/8: real head 15.3 yaw and 11.1 pitch for two
samples (look at its limit plus servo overshoot; no move reaches that), so look is capped at 10/6.
The 23 degrees of pitch in pose_1 is the sleep pose before she rises (z -43 mm).

Prepared moves checked against the limits (move_sounds.json, Halloween set): left out scare:H1 (pitch 11.7),
goodbye:H1 (antennas 79), attention:H2 (yaw 22.6, body 30, 11.8 s).

## Camera calibration (hardware-tested, frames in memory, image shift by correlation)
head yaw +8/-8/+16/-16: image 18/-8/55/-41 px right, about 3 px per degree, so positive yaw (her left) moves the scene
right: a person on the image's left needs positive yaw. Pitch +8/-8: 32/25 px up, about 4 px per degree. The 416 px view is
about 140 degrees wide, so at 10 degrees she turns towards people but centres only those nearly in front of her.
presence.py's docstring-level "x" is image left to right; the correction it prints is degrees for the head.

## Behaviour
- look (10 Hz, in the Mover thread, so it can never fight a move): camera, else voice direction from the mic array if
  >= 15 degrees to one side (sign from the SDK's docstring, NOT checked with a voice), else slow scan with nobody there.
- gestures from the local VAD: head tilt and antennas while a voice is heard, nod when it stops after >= 0.8 s.
- moments, through her voice's Player (echo canceller, mic gating, barge-in): arrival (GREETING face, sound, then her
  voice), goodbye (camera gone + 10 s without a voice), attention (every second time, once the phrases are used up),
  scare (the shim saw "muaj" in the TTS text; at most once a minute).

## Checks
| check | label | result |
|---|---|---|
| muted run through live_talk, 2 min (22:54) | hardware-tested | arrival with sound moment then voice, 0 errors, camera released |
| found by it | | visitor_gone ended a session 1 s after a voice: a voice now counts as someone there |
| scare moment, marker sent to the shim by hand, 23:00 | hardware-tested, muted | fired after the next reply, scare:H2 |
| look scan through the service | hardware-tested | yaw -8.3..8.2 |
Not exercised: goodbye, attention sound, nod and lean with a real visitor, voice direction, GREETING and SEEKING faces
(next session), the level of the clips against the voice.

Night watch: backend/night_watch.sh, soak.jsonl one line a minute. At 07:00 she sleeps and run/mute is removed.

## Second half of the night (00:20 on): what the first soak hid
Motors: 13 `visitor_speaking` in 80 min in the empty dark room, all within a few seconds of an emotion move; the earlier "no
regression" was wrong, the 20 s mic probe had only the slow look. motor_noise_1.jsonl: emotions at -18 to -33 dBFS against
-40 still, Silero p up to 0.98; only amazed1 reached the barge-in run (820 ms, > 700), and it is gone. The mic is now gated
during a move like during her voice, and speech over it comes in by barge-in.
stage_noise_1.jsonl, the new motion, longest run of speech-like frames: sway 60 ms, nod 0, tilt 60, think 260 then 40.
Head limits (limits_2.txt): the real head goes past its command, +10 yaw lands at 12.2, +6 pitch at 11.3 (gravity).
Commands now -10..7.5 yaw, -8..5.5 pitch for look + nod + sway together.
Clips (calculated, not heard): voice -12.8 dBFS above 300 Hz; clips were -15.6 to -25.2, greeting:H3 -34.5. Levelled to
-14.5..-16.4, soft limit, low-pass before resampling; greeting:H3 dropped.
Language safety: arrival prompts in Catalan produced lines unfit for children, and the prompt itself asked for a name
against persona rule 4. Scripted Catalan lines (spoken with no model: Gemma copied 2 of 11 exactly),
a persona rule, and UNSAFE in the shim, the last check before the speaker. 25 awkward questions: nothing unfit, none needed it.

Real mic and camera in the empty dark room, muted (false `visitor_speaking` = she answers noise):
| run | moves | false voices | note |
|---|---|---|---|
| before the gate, 80 min | 163 | 13 | about 5 per 30 min, all near moves |
| gate, 01:17, 30 min | 58 | 2 | both barge-ins on enthusiastic2, now dropped; barge-in over a move now needs 1 s |
| 1.1 s pre-roll, 01:58, 32 min | 55 | 8 | my regression: held audio was flushed as a burst when the gate opened (segment 1 s, 100 ms of wall clock) |
| held audio dropped after moves, 02:32, 31 min | 60 | 1 | 14 s from any move, in real time: room noise, not motors |
Dark gain (x4 at light 19) on in the last two runs: 0 false people in 63 min. Not tested on a person in the dark.
