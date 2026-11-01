# M1 language check (2026-10-28 evening)

Labels: TTS timings **hardware-tested on the servers** (timed from received chunks, not heard); language behaviour
**simulated** (questions are the model's own TTS, linearly resampled to 16 kHz). No robot, no visitor data.
Servers: CPU TTS (build-cpu, 8091) and NPU chat (b11941, 8090) with the measured flags plus --no-slots, started
and stopped by PID (pumpkin/run/lang-*.pid). No campaign process on the NPU before or after (0 llama/genie).

Model card (LiquidAI/LFM3-Omni-2B): Spanish supported for text and speech; Catalan in neither list.
GGUF tts template: `/tts` field `lang` -> "Perform TTS in <name> using a <voice> voice."; unknown codes pass through
verbatim ("Catalan" was used). All earlier measurements used the default (American English).

## TTS (tts.jsonl)
gen/audio 1.27-1.41 for es/en/ca sentences (1.5-1.6 on <2 s questions), first audio 0.76-1.16 s. Spanish = English speed.
Samples (synthetic) in the agent scratchpad for the owner to judge: es female/male, es scary, en, ca, Catalan text read by the es voice.

## Language following (chat.jsonl, prompts.jsonl, route.jsonl)
- ASR with language named: es exact, en exact, ca "Comedius, i què fas aquí?" (0.75-0.78 s).
- ASR with no language ("Perform ASR."): es exact, en exact (no translation), ca -> Portuguese-like garble. 0.66-0.81 s.
- One prompt with "answer in the visitor's language" + [es]/[en]/[ca] tag, 4 variants x 3 questions: only Spanish ever
  chosen (tag ok 3/12); persona text and question echoed in several replies. Not usable.
- Language-ID question ("Which language...?"): "English" for all three. Not usable.
- System prompt written in the target language: es and en answers good and on-language (audio input 1.34 s, ASR text
  input 0.98-1.24 s); ca broken ("Sono Ets, la carbassa...").
=> Route by language-free ASR + local text language detection, then a per-language prompt. Catalan not viable with Omni.
