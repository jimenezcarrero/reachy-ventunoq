# «¿Qué ves?», beat-matched dances and the board without a watchdog (2026-10-31 evening)

All turns below are **simulated**: tools/fake_visitor.py with her own TTS voice as the visitor, her speaker muted, on the
real robot, with the real camera and the real NPU. The motion figures are **hardware-tested** (no costume, nobody watching).
No frame or description is stored, so what she said about the room was not judged.

## Asked and answered

| Round | Chatter | Spanish look | Catalan look | Spanish dance | Catalan dance | Whisper heard |
|---|---|---|---|---|---|---|
| 18:40-18:54, before the Catalan patterns | none | 4/4 | 2/4 | 2/2 | 0/2 | Spanish 4/4, Catalan 0/4 |
| 18:54-19:08 | gain 0.5 | one look in 8 asks, by Gemma | | 0/4 | | 0 |
| 19:12-19:26, end of long turns checked too | gain 0.2 | one look in 8 asks, by Gemma | | 0/4 | | 0 of 33 checks |
| 19:35-19:43, with the Catalan patterns | none | 2/2 | 1/2 | 1/1 | 0/1 | Spanish 2/2, Catalan 0/2 |

Round 19:27-19:34 is void: the script's wait matched an old "asleep" line, the session never took the flags.

- Quiet room, Spanish: 6 of 6 looks, 3 of 3 dances. Quiet room, Catalan: 3 of 6 looks, all by Gemma's line, 0 of 3 dances.
- With chatter the question is missed: the last 3 s of a long turn are mostly more chatter. A real fix needs a rolling check of the mic.
- 11 of 11 looks in these rounds had a frame and a description: 3.8-7.3 s from start to text (Gemma image request included).
- In the owner's real test (18:29-18:35, a talking room) Whisper heard 3 questions and one was answered: the look waited for the end of the turn, which came with the 10 s cap, past the request's age. 0 attention nudges in that session, 11 listening caps: the "timer" they heard is the cap. Since fixed by looking as soon as the question is heard.

## Dances

Five dances: 1-3 the clips already heard, 4 Night on Bald Mountain, 5 Witches' Sabbath (Commons, public domain; sources in sounds/sounds.json). Four more are planned in tools/dance_cut.py and not downloaded.

Calculated: head turning points within 80 ms of a beat 62, 44, 83, 50, 37 % (chance 23, 18, 19, 24, 30 %).
Measured: dance:H3 and dance:H5 only: head lag 180-240 ms behind command (dance_lead_s 0.24); real peaks roll -9.4..10.4, pitch -5.2..6.6, yaw -7.5..7.9, inside the approved real-head range. Playback start 189 ms (126-227), on the output monitor.
Not done: nobody has heard the sync, H1, H2 and H4 have not run on the new engine, clip gains of H4 and H5 (5.9, 6.0 dB) are calculated, no costume.

## Stability

Watchdog off at about 18:10, on boot 73dfb6 (up since about 17:55). No board freeze in 1 h 48 min, with 11 image requests in these rounds, dances and chatter; the last three boots froze within 8-13 min. One Gemma stall in the first chatter round recovered by itself. No downloads in this time, so this does not separate the watchdog from the downloads.

## Four more songs, one at a time (19:59-20:15)

Mephisto Waltz, Ritual Fire Dance, Chopin's funeral march and Mars, downloaded one by one at about 1 MB/s with a 3 min pause, watchdog off, she awake: no freeze (up 2 h 20 min). So slow, spaced downloads are safe; a fast or overlapping one has not been retried.

Calculated, on the beat within 80 ms: Mephisto 56 % (chance 21), Mars 80 % (36), funeral march 33 % (23), Ritual Fire 33 % (38) at 143 bpm before it went to every second beat. The funeral march tracked at 86 bpm, about twice what it should be, so its beats are probably wrong. Clip gains capped at 6 dB, calculated. None of the four has run on the robot.

Lacrimosa added at 21:00 as song 10 (Krips recording, Commons, public domain): one slow download, no freeze. The tracker found 114 bpm, the quick string figures, so it dances every second beat, about 57 bpm. Ritual Fire after the same halving: 31 % on the beat (chance 19). Two-digit song numbers fixed in live_talk, move_sound_trial and dance_cut. Calculated only: not run on the robot, not heard.

## The whole show on the robot (21:17-21:19, hardware-tested, sound on, no costume)

All ten songs in order with the mic shut (touch run/show): 10 of 10 played to the end, none cut, no move or player failures, about 12 s each. Real head: roll -11.3..10.4, pitch -5.6..6.7, yaw -7.6..5.8, inside the approved real-head range. Head lag 140-260 ms, median 180, so dance_lead_s went from 0.24 to 0.18. The speaker's sound and the feel of the beat were not measured: that is for the owner's ear. Ritual Fire Dance has almost no side-to-side roll (-1.7..1.4), Toccata and Mars little.

## Lacrimosa as a special song (21:27-21:32)

Clip 104 s, 3-107 s of the Krips recording: the opening, the swell to the climax at 57 s and the second section to the drop at 105 s (from the recording's loudness, not by ear). The final Amen is not in it. Slow pulse tracked at 32 bpm (the score's 30 bars in 233 s give 31). 27 steps of 2 beats, each scaled by the music's level, so she grows with the choir. Mic shut for the whole song. «Baila Lacrimosa» goes through Whisper: in her voice it wrote «Baila la cremosa», «La quimosa», «Bale a la cremosa», all matched; «Calabacita, baila Lacrimosa» ran out of tokens at 10, now 12, not retested.

## The name said aloud (2026-10-31 23:34-23:39, hardware-tested, from the log only)

«Baila Lacrimosa» with a real voice and the speaker on: `song_asked` at 23:34:35, played to the end at 23:36:25; again at 23:38:24, stopped by the sleep button at 23:39:45 as designed. One look at 23:36:44, described in 7.5 s. The log holds no words, so what was said and how it sounded are not known here.

The board then ran until it was shut down at 23:40: about 5 h 30 min with the watchdog off and no freeze (boot 73dfb6, up since about 17:55). That is one long clean run after seven freezes, not a proof of the cause.
