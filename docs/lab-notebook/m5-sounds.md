# M5: move sounds, robot chirps vs Halloween (2026-10-29; files only, not yet played on the robot)

Owner: "option 2 normal and compare with Halloween sounds (use the best you can find with no licence problem)".
Option 2 = a sound with the greeting, scare (boo), goodbye and attention-seeking moves, only while Reachy is not
talking and nobody is speaking to it (no masking of the voice, no extra load on the echo canceller).

- Robot set: the emotion library's own sidecar sounds (Apache-2.0, already cached offline).
- Halloween set: 6 OpenGameArt CC0 items (licence read on each page), downloaded to the scratchpad, decoded with
  GStreamer (no ffmpeg on the board), transcribed with the Omni ASR to check for words (candidate_asr.txt; ASR on
  non-speech is only a rough check), 12 clips picked, cut and level-matched: assets/sounds, sounds.json.
Open: owner's pick per moment; playback path on the robot (app/daemon media, AEC reference) and level relative to
the voice, checked by ear in the robot session; remove unpicked clips.
Model servers were started only for the transcription and stopped afterwards.

## Pairing (owner OK 2026-10-29)
Robot = a Pollen emotion with its own chirp (recorded together). Halloween = a matching motion played silently +
the CC0 sound, started together. Table: move_sounds.json (read by the page now and by the relay later); all
motions exist offline except `peek` (slow head rise and look out, for the creaky door), still to build. The page
shows the motion under each sound (version 2).
