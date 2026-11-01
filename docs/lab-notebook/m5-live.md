# M5 live conversation (tools/live_talk.py), 2026-10-29 — hardware-tested

Robot mic in, robot speaker out, LED states, NPU chat/ASR + CPU TTS via s2s (backend/stack_ctl.sh), two people
talking in Spanish. Logs are metadata only (live_N.jsonl); no audio or transcripts kept.

| run | change | result |
|---|---|---|
| live_1 | pw-cat --raw player | no sound (pw-cat 1.0.5 has no --raw) |
| live_2 | GStreamer player, mic always open | 14/14 replies self-interrupted (server VAD heard Reachy's voice) |
| live_3 | mic gated while playing + local SileroVAD barge-in | barge-in on Reachy's own voice at playback onset (p 0.97) |
| live_4 | onset guard 0.8 s, barge-in after 400 ms | owner: "no more than 3 o 4 words": TTS ~0.8x real time, playback gaps re-opened the mic, server cancelled the reply |
| live_5 | 1 s prebuffer, mic gated for the whole response | 2 replies played out; owner away |
| live_6 | + silent emotions at reply start (--moves, scale 0.5, new bat antennas) | 12/12 replies, 12 moves, reply start median 1.09 s (max 1.58) after the visitor stopped. Bug: after a local barge-in the mic stayed gated until the server's response.done, so the visitor's words were lost (5 barge-ins, 0 transcribed) |
| live_7 | barge-in releases the mic at once; preroll 600 ms; response.done of a dropped response ignored | 15 min, 62 visitor turns all transcribed, 63 replies, 62 moves, 0 move failures, 0 player exits, 0 server errors. 25 barge-ins, all followed by transcribed speech (none from Reachy's voice or motor noise). Reply start median 1.17 s, max 2.34 s |

Moves (live_6/7): one silent Pollen emotion per reply, picked from cheerful1, enthusiastic1, inquiring1, proud1,
yes1, understanding1, amazed1, laughing1 (greeting: welcoming1/2, cheerful1), each <= 5 s, scaled 0.5 around
neutral, skipped (not queued) while a move plays. Costume clearance with the bat antennas: owner to confirm.

## Proactivity and long replies (persona v8), 2026-10-29 22:11-22:31 — hardware-tested

| run | change | result |
|---|---|---|
| live_8 | persona v8 (stories on request, keep the chat alive), silence prompts (proactive.json), barge-in 700 ms | prompts fired on top of local barge-ins (timer not reset): 3x "Cannot create response while another response is in progress" |
| live_9 | barge-in resets the silence timer | no server errors; word-list language guess said en/ca on turns the shim's lingua called es |
| live_10 | distinctive-word scoring | still disagreed with lingua (ca vs es, 52 chars) |
| live_11 | shim GET /v1/last_language (code only), used by the client | owner: "sound stops ... talk logo on the matrix but no word": one 230-token story, 15 sentences, 63 s of speech produced in 87 s; TTS 0.75x real time alone and 0.53x while the NPU server's CPU threads shared the A78C cores; one sentence cut by the TTS (86 chars -> 2.4 s). Audio board healthy |
| live_12 | NPU server threads on the A55 (0xF0: TTS 0.60x during chat, chat 26.8 tok/s unchanged), reply cap 180 tokens (-n), persona "never more than six", player rebuffers 1.5 s / plays at sentence end (0.4 s without audio), LED THINKING while waiting for TTS | running |

Calculated: at 0.6-0.8x real time a 25-30 s story still needs ~8-10 s of pauses in total; they now fall between
sentences instead of inside words, with the THINKING face. Faster TTS is the open item.

## Piper voice and repetition, 2026-10-30 — hardware-tested

| run | change | result |
|---|---|---|
| live_13 | Piper TTS (es sharvard F), persona v8 | no pauses reported; after ~25 turns one reply repeated 15x (m5-repeat.md). Note: the first stop killed only a shell wrapper (wrong PID recorded); live_talk.py ran ~4 min longer |
| live_14 | persona v9, DRY whole context + presence 0.4, temp 0.7 | 10 min, 15 visitor turns, 24 replies; owner (loops not mentioned): "says things without sense", Spanish voice too fast, "Halloween" badly pronounced |
| live_15 | persona v10 (Calabacita, "noche de muertos"), DRY last 400 tokens temp 0.6, riddles said by the client, Spanish 1.15 then (12:24, shim restart mid-run, 0 errors) 1.25 + 0.3 s pause per sentence | 10 min, 17 visitor turns, 25 replies, 3 riddles, 0 server errors; owner asked about a smarter model |
| live_16 | chat on Gemma 4 E4B (NPU, 2 sessions, port 8096, s2s_gemma.yaml), Omni only for ASR, Omni CPU server stopped (memory floor) | 20 min, 15 visitor turns, 27 replies, 4 riddles, 0 errors. after_visitor_s 0.65-2.03 s is measured from speech_stopped, which speech-to-speech sends only when the reply starts: real latency ~4 s (m6-models.md) |
