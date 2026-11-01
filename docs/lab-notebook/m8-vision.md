# M8 vision: anonymous presence from Reachy's camera, 2026-10-30 night

Owner, 22:00: work on vision so as not to disturb with sound. Decisions in force: a person watching quietly -> keep the
conversation going; nobody around -> catch attention. Privacy: anonymous, nothing stored; frames live in one numpy
buffer until the next one. Nobody looked at any frame: all results below are counts and positions.

Detector: NanoDet-Plus-m 1.5x 416, opencv/object_detection_nanodet @5bfd4707 (Apache-2.0, sha256 in models/nanodet,
3.8 MB). A person detector, because a face detector would miss masks. No new packages: GStreamer for frames (MJPEG
1080p, JPEGs dropped to 2 fps before decoding), onnxruntime already in .venv, numpy for the decoding.
The ONNX outputs are 3 class maps then 3 box maps at strides 8/16/32 (not the zoo demo's alternating order).

## Checks

| check | label | result |
|---|---|---|
| example photos from the model repo, black frame | simulated | 1 person, 8 people (crowd), 0 |
| speed on the A55 cores, 2 threads | hardware-tested | 182-184 ms per frame, steady 2.0 fps |
| walk test (walk_1.jsonl, 5 min, 600 frames, head up) | hardware-tested | below |
| full pipeline muted, 3 min (mute_2.jsonl) | hardware-tested | below |

Walk test: scores 0.7-0.83 for someone moving across the view (x -0.73..0.82); something static in the room at x about
-0.2 flickered at 0.35-0.45, up to 0.61 only in the first 20 s, when someone may have been there. Tracker (score >= 0.5,
2 of 4 frames, gone after 5 s) on the log: present 1-26 s, absent, present 225-296 s; no false visitor in the 200 s
in between. Which of these moments was the owner is inferred from the pattern. NOT separated in the log: distance 3 m,
mask or costume. Very dark rooms not tested.

Muted run 22:19:46-22:22:50: arrival greeting 3 s after session start; someone quiet: continue and riddle prompts; visitor
spoke, normal reply; present false at 22:20:52: attention prompt, no continue; present true: back to continue. 0 server
errors, camera released on exit, 5.4 GB available. An arrival while she is talking is skipped on purpose.
Found by this run: with someone watching she went on 10 s after starting a riddle. RIDDLE_THINK_S (20 s) added after
the run; not re-run.
The LED mixed the sleeping face during the muted runs: the supervisor's own LED helper was still showing SLEEP next to
live_talk's (a test running live_talk by hand during a nap). Normal sessions stop the helper first (led_off).

Not exercised yet: visitor_gone (ends the session 45 s after the last person, dropping the history), a real greeting
heard on the speaker, the camera in the costume at the door. Falls back to silence-only behaviour if the camera stops.
