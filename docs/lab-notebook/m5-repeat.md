# M5 reply repetition and nonsense, 2026-10-30 — simulated (text-only, synthetic visitor turns) + hardware-tested runs

Trigger: live_13 (persona v8, temp 0.4, top-k 20, no repetition control): after ~25 turns the same two-sentence reply
15 times in a row (shim TTS sentence lengths 21+44 chars repeating). Owner: "start repeating the same answer every time".

tools/repeat_check.py: 37 short kid-like turns ("sí", "jaja", "otra", silence prompts), same system prompt and history
window as speech-to-speech (chat_size 6 user turns), 2 sessions per setting = 72 replies. Synthetic replies in
replies.jsonl. "asked again" = a reply repeats a question (¿...?) already asked in that session.

| persona | setting | near-copies (>=0.8) | exact | asked again | reading the replies |
|---|---|---|---|---|---|
| v8 | live: temp 0.4 | 30 | 6 | 32 | loops ("¿qué monstruo se esconde en la casa...?" 7x) |
| v8 | temp 0.7 | 25 | 12 | 44 | no better |
| v8 | DRY 0.8/len 3 over the whole context, temp 0.7 | 3 | 0 | 4 | mangles words it wants to repeat ("disfracita", "disfracida", "disfracisa") |
| v8 | same + presence 0.4 | 0 | 0 | 0 | varied, some invented words |
| v9 (+ no-repeat rule) | temp 0.4, chat 4 | 23 | 8 | 30 | the rule alone does not help |
| v9 | DRY whole + presence 0.4 (went live as live_14) | 0 | 0 | 0 | owner on the robot: "says things without sense" |
| v9 | DRY 0.4/len 5, chat 4 | 4 | 0 | 8 | |
| v10 | DRY 0.8/len 3 over the last 400 tokens (recent turns, not the persona), temp 0.6, presence 0 | 1 | 0 | 8 | mostly coherent; invented riddles often nonsense; recites persona examples |
| v10 | DRY 0.5/len 4 last 400, temp 0.6 | 6 | 0 | 16 | collapses into "—¡Jaja! ¿Qué harías con un vampiro?" |

Chosen (backend/stack_ctl.sh NPU_REPEAT): temp 0.6, DRY 0.8 / base 1.75 / allowed length 3 / last 400 tokens.
llama-server b11941 rejects dry_penalty_last_n = -1 in requests (must be >= 0).

Riddles: given a riddle in a stage direction, the model answered it as if the visitor had asked (9/9, three
wordings). Now live_talk.py says a riddle from proactive.json itself (shim TTS, <1 s for ~6 s of audio) and adds
it to the conversation as Reachy's words with the solution in brackets: right guess -> "¡Exacto!" 2/2, "dímelo" ->
the answer 2/2, wrong guess -> "no" then drifts 2/2.

Persona v10 (m5-persona.md): name Calabacita; Spanish says "la noche de muertos", never
"Halloween" (the Spanish Piper voice mispronounces it; the shim also respells it "jálouin" for Spanish); the recited
teeth-riddle example replaced. Spanish voice 15% slower (length_scale 1.15; samples in m5-voice.md).
