# M11 Several people talking at the door, 2026-10-31

## What the owner's test showed (hardware-tested, real voice, speaker on, 11:08-11:14)
Each new sound cancelled the reply being prepared and the audio piled up: one turn grew from 1.1 s to 38 s, another 25 s, and the answer
then took 7-8 s from the end of the voice. During the 38 s turn the slot stayed at 0 tokens over different cancelled tasks, so the
freeze watch killed a healthy Gemma at 11:11:49 (my bug: it did not look at the task id). Also 06:59:48 in the simulated run, likely.

## Changes in tools/live_talk.py
- LISTEN_MAX_S 10: the turn ends, the mic is closed until the reply starts (15 s at most), and that reply cannot be interrupted.
  10 is a judgement, to tune by ear.
- BARGE_GROUP_MS 2500 with several people in view (700 alone).
- The freeze watch counts a new task as progress.
- talk_emotion_every 3 to 1 (stage.json); success2, helpful1, oops1, oops2, surprised2 added: at scale 0.5 inside the head limits by
  calculation, antennas 0.46 at most. Not measured on the robot, noise not measured.

## Simulated, muted (fake_visitor + run/fake_babble 0.3: four talkers made from her TTS, no real room)
| | before, 06:58-07:01 + 08:23-08:30 | after, 11:17-11:25 |
|---|---|---|
| minutes | about 11 | 7 |
| replies started / finished | 5 / 7 | 12 / 12 |
| interruptions | 13 | 2 |
| Gemma restarts | 3 | 0 |
| longest listening | 110 s | 10 s |
Reply 4.6-7.4 s after the end of the listening. Not tested: a real group, a real child's long sentence, the board freeze.
