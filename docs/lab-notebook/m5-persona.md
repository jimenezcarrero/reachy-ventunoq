# M5: pumpkin personality profile (2026-10-29 16:25-17:40; simulated input, no robot)

Everything here is **simulated**: questions are the model's own TTS (male voice, tools/persona_questions.py,
questions.jsonl), replies are the model's text/audio. No visitor data. Stack: backend/stack_ctl.sh (new; NPU chat
+ ASR :8090, CPU TTS :8091, shim :8092, speech-to-speech :8765), logs npu*.log, cpu.log, shim.log, s2s.log.

## How the profile is used (official app b731ea1, unmodified)
- `REACHY_MINI_EXTERNAL_PROFILES_DIRECTORY=pumpkin/app/profiles`, `REACHY_MINI_CUSTOM_PROFILE=pumpkin`,
  `REACHY_MINI_EXTERNAL_TOOLS_DIRECTORY=pumpkin/app/tools`. profile.md = TOML front matter (default_tools,
  greeting) + instructions. The app sends the greeting prompt once at each session start.
- tools/app_session.py prints the exact session the app would send (its own prompt/tool functions).
- speech-to-speech wraps the instructions in its fixed voice rules (LLM/voice_prompt.py, ~350 tokens).
- The app always adds task_status + task_cancel (SystemTool) to the profile's tools.

## Findings
1. **Greedy decoding**: both llama-servers default to temp 0 / top_k 1 (from the GGUF); speech-to-speech sends no
   sampler settings for text turns -> identical greeting for every visitor ("¡Buenas noches! ¿Quieres hablar
   contigo?" 13/13). Per-request temperature/seed alone changes nothing while top_k = 1.
   Fix: NPU server `--temp 0.4 --top-k 20` (stack_ctl.sh; TTS server unchanged). sampling_check.jsonl: 6/6
   distinct greetings at 0.4/20 and 0.6/40; ASR on the same server then varies in 4/13 questions, only in
   punctuation/case or in already-wrong words ("Truco tratto"/"Trucco tratato"; Catalan). asr_sampling_check.jsonl.
2. **Tool calls**: 0/13 in e2e_v1 and 0/27 with three rule wordings. The model calls pumpkin_move 3/3 with a
   minimal prompt, 0/3 once either the speech-to-speech voice rules or our persona are present (it says "¡Boo!"
   or the move name instead). Decision: moves will be triggered by the planned app<->backend relay from the
   transcript/reply (dance / goodbye / boo) through the app's own tool path; the relay also strips the session
   tools so the model cannot answer with a silent tool call. pumpkin_move (app/tools) stays registered for that.
3. **Prompt cost**: prefill ~1000 tok/s on the NPU (npu.log), so tokens matter less than feared: 1040 prompt
   tokens with tools, ~780 without. Model time per reply 1.0-1.6 s (text loop).
4. **Language**: the ASR server returns only {"text"} (json only), so speech-to-speech's enable_lang_prompt had no
   language to name; after the Spanish greeting English questions got Spanish replies (e2e_v4). Fix: the shim
   relays /v1/audio/transcriptions and adds "language" (lingua, es/en/ca; 3+ words and top confidence >= 0.6;
   Spanish accents/¿¡ -> es), plus the profile rule "answer in the language of the visitor's last message".
   e2e_v5: both English questions answered in English.
5. **Names**: the model repeats a given first name 9/9 with every rule wording (nothing is stored; it is spoken).
   The profile now only forbids asking for personal data.
6. **Example format**: "Visitante:/Reachy:" labels -> the reply once started with "Reachy:" (spoken, e2e_v5);
   «...» → ... arrows -> the name question got the lost-child reply (chat_v6). Dialogue dashes (v7): no prefix,
   lost child 3/3 correct, name 1/3 adds "avisa a un adulto". Examples are sometimes copied verbatim.

## Results (e2e = audio through speech-to-speech, times from the end of the question audio)
| run | profile | greeting first audio | answer first audio | reply audio | notes |
|---|---|---|---|---|---|
| e2e_v1 | v1, tools | 2.28-2.77 s | 3.16-4.94 s | 1.4-13.9 s | identical greetings, lost child "mamá está cerca", 0 tool calls |
| e2e_v4 | v4, no tools | 1.88-2.08 s | 2.88-3.89 s | 1.4-5.8 s | English answered in Spanish |
| e2e_v5 | v5, no tools, ASR language | 1.93-2.56 s | 2.94-3.74 s | 1.4-8.8 s | English OK; one spoken "Reachy:" |
Profile versions: profiles/profile_v1..v7.md (v7 = app/profiles/pumpkin/profile.md, text-checked only, chat_v7).

## Open
- e2e audio run of v7; the relay (moves, LED states, per-visitor sessions, greeting gate) is the next component.
- Emotion moves need pollen-robotics/reachy-mini-emotions-library (Apache-2.0, motion + Opus sound) cached and
  pinned offline: not downloaded yet (size to check against the 1.5 GB floor; disk 2.2 GB free).
- Adult mode is only lightly scarier and can mention death/eating ("un viejo malo ... se come a todos"): owner to
  judge. Kid stories stay mild.
Resources: max thermal zone 33.7 C at the end (open air). Servers stopped afterwards (NPU free).
