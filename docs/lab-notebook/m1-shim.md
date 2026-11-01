# M1: local realtime backend end to end (2026-10-29 10:35-10:55; simulated input, no robot)

Stack (all on the board, network not used; HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1):
- NPU llama-server b11941 :8090 (chat + /v1/audio/transcriptions), CPU llama-server 1b4554e :8091 (/tts),
  measured flags. Logs: npu-server.log, cpu-server.log.
- backend/tts_shim.py :8092 (/v1/audio/speech -> /tts; es/en/en-gb/ca->Catalan; female; loudness; PCM16 24 kHz).
- speech-to-speech bf39b6c3 `serve -f backend/s2s.yaml` on ws://127.0.0.1:8765/v1/realtime, cores 4-7
  (backend/s2s_ctl.sh). Pool size 1.
Inputs: synthetic questions from m1-lang.md (model TTS -> 16 kHz), streamed at real-time pace with the app's
own client library (openai realtime SDK in .venv) and session shape: tools/e2e_realtime.py.

## Shim checks (shim_check.jsonl, calculated from chunk arrival)
- es/en/ca/default: HTTP 200, first audio 0.92-1.06 s, RMS -12.8..-14.8 dBFS, peak -1.0 (= owner-approved level).
- Cancel after 0.5 s of audio: llama-server logs "stop: cancel task"; the next request's first audio 0.93 s.
- Shim log: lang, voice, chars, timings only.

## ASR (asr_check.jsonl): /v1/audio/transcriptions on the NPU uses Omni's language-free ASR preset.
es and en exact (0.80 / 0.87 s); ca wrong ("Come Deus, e que faz aqui?", 0.71 s), as in m1-lang.md.

## Startup problems fixed
1. hf_hub_download of pipecat-ai/smart-turn-v3 refused offline -> pinned file in assets/ (see assets/SOURCES.md).
2. `requests` imported by LLM/utils.py but not declared upstream -> pinned (deps/s2s/requirements-extra.lock).
The CLI hides startup exceptions ("Configured startup failed"); call config.load_config/resolve_config +
configured_runtime.run_configured_command to see them.

## End to end (server "latency:" lines; client times from the end of the question audio)
| run | Smart Turn | es e2e | en e2e | ca e2e | notes |
|---|---|---|---|---|---|
| e2e_1/2 | on, live transcription on/off | 5.67-5.75 s | 4.09 s | 4.13 s | ST "incomplete" p=0.04-0.07 on 3/6 clear questions -> +2 s grace, +0.6 s hold |
| e2e_3 | off | 4.44 s | 3.45 s | 2.98 s | |
Per stage (stable): STT 0.9-1.0 s, LLM to first sentence 1.7-1.9 s, TTS first audio 1.3-1.4 s.
Live transcription made 2 extra progressive ASR calls per turn on the single NPU slot -> off.
Language: es reply in Spanish, en reply in English (enable_lang_prompt + reply language detection to TTS),
ca transcribed wrong -> Spanish reply (acceptable fallback).
Replies parrot the persona ("juguetona y un poco espeluznante, pero amable con los niños") and run 5.6-10.4 s of
audio: persona work (short first sentence, no self-description) is for the profile milestone.
Session slot: freed ~55 ms after the client disconnects ("Pipeline 0 released"); a reconnect within that window is
rejected with 1008 and succeeds on retry 0.25 s later.

## Resources during the runs
Max thermal zone 40.0 C (open air). RAM used 6.3 GB / avail 9.0 GB. RSS: CPU llama-server 2.8 GB, NPU llama-server
0.4 GB, s2s 0.64 GB, shim 66 MB.

Verdict (simulated): the upstream app's local backend protocol is served by unmodified speech-to-speech with our
local model servers; first audio ~3-4.4 s after a question without Smart Turn. Not yet tested: the real app, real
microphone/speaker, tool calls, camera, interruption through the protocol.
