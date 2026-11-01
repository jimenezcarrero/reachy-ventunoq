# M6 a smarter chat model: Gemma 4 E4B on the NPU, 2026-10-30 — hardware-tested (robot off, synthetic speech)

Why: owner after live_15, "I don't know if there is a smarter model": LFM3-Omni-2B loops and says things without
sense (m5-repeat.md). The official pipeline (speech-to-speech bf39b6c3 README) documents Silero VAD -> Parakeet ->
Qwen3.5-4B -> Qwen3-TTS, and for llama.cpp the local example gemma-4-E4B-it Q4_0. The owner's [local-agent-arena](https://github.com/jimenezcarrero/local-agent-arena)
gives NPU decode on this board: Qwen2.5-1.5B 28.3 tok/s, Qwen3.5-4B 10.5, 9B ~6;
Jetson notes: "gemma-E4B quality gemma", "E2B weak in sessions". Settings taken from it: two NPU sessions for models
over the ~3.5 GB session window, --ctx-checkpoints 0.

Model: ggml-org/gemma-4-E4B-it-GGUF @a69f018d (Apache-2.0): Q4_0 4.59 GB + mmproj Q8_0 0.56 GB (image + audio in),
sha256 verified against the Hub (models/gemma-4-E4B/SHA256SUMS). Runtime: npu-pkg llama-b11941, GGML_HEXAGON_DEVICES=
HTP0:0,HTP0:1, -ngl 999, --swa-full, -c 8192, -t 4 --cpu-mask 0xF0, port 8096 (run/npu_e4b.pid). Command in
server_e4b.log's first lines.

## Speed (llama-bench, bench_e4b_npu.md)

| | Omni 2B (NPU, live) | Gemma 4 E4B (NPU, 2 sessions) |
|---|---|---|
| decode | 26.8 tok/s | 10.5 tok/s |
| prompt | ~950 tok/s | 370 tok/s |

Prompt cache with --swa-full: turn 1 processed 1139 tokens (3.3 s), turn 2 reused 1158 and processed 15 (0.23 s).

## Hearing (probe_e4b.jsonl; yesterday's synthetic sentences, Piper and Omni voices)

Gemma transcription similarity: es 0.94-1.0 (6), en 1.0 (2), ca 0.77-0.80 (2); 3.1-5.5 s each (it writes the
transcript at 10 tok/s). Omni ASR on the CPU server: 2.5-3.8 s (too slow); on the NPU ~0.7-1.7 s.

## End to end (e2e.jsonl; tools/e2e_realtime.py, synthetic visitor questions in questions/, end of question audio ->
first reply audio; 5 questions x 2)

| pipeline | median | min | max |
|---|---|---|---|
| Omni only: s2s.yaml (this morning's live setup), copy on port 8767 | 4.21 s | 3.59 | 5.54 |
| Omni ASR -> Gemma chat: s2s_gemma.yaml (live_16) | 4.05 s | 2.81 | 6.74 |
| Gemma hears directly (stt none, s2s_gemma_audio.yaml, port 8766) | **2.55 s** | 1.92 | 3.43 |

speech-to-speech emits speech_stopped / committed / transcription.completed / response.created together when the
reply starts, so live_talk.py's after_visitor_s (from speech_stopped) leaves out the hearing time: live_16's
0.65-2.03 s is not the latency the visitor feels. Measure from the client's own end of speech instead.

Catalan "Hola! Com et dius?": Omni ASR heard "Olha, coma Deus" / "Hola, como adeus?" (reply off-topic or generic);
Gemma hearing directly answered with its name (in Spanish).

Memory (chain: "Mi monstruo favorito es el hombre lobo" ... 2 turns ... "¿Cuál es mi monstruo favorito?"): both the
text-history pipeline and direct hearing answered "No sé cuál es tu monstruo favorito". With stt none, speech-to-speech
keeps the audio of the last responses_api_audio_history_turns (default 1) visitor turns and replaces older ones with
"[User audio input]" (LLM/chat.py); not the cause here, since the text pipeline failed the same way.

Memory: Omni NPU (ASR) + Gemma + shim + s2s + daemon + LED app left 2.7 GB available; with the idle Omni CPU TTS
server also running it fell to 1.0 GB (below the 1.5 GB floor), so that server is stopped.

Live: live_16 (m5-live.md) Omni ASR -> Gemma, 20 min, 15 visitor turns, 27 replies, 4 riddles, 0 errors.
