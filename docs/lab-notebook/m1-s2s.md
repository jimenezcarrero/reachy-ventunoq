# M1: speech-to-speech backend environment (2026-10-29, calculated + local checks, no robot)

Upstream: huggingface/speech-to-speech bf39b6c3 (2026-10-26), unmodified, linked via
.venv-s2s/.../pumpkin-upstream-s2s.pth (no build). Separate venv: `.venv-s2s` (python 3.12.3).

## Why this subset
Our pipeline = realtime server + Silero VAD + `openai` STT (llama-server /v1/audio/transcriptions) + chat
completions LLM (NPU llama-server) + `openai` TTS (/v1/audio/speech -> our shim -> llama-server /tts).
torch is imported by the pipeline core (s2s_pipeline.py), VAD (vad_handler/vad_iterator) and
transformers.HfArgumentParser, so it cannot be skipped. lingua is optional upstream but gives per-reply language
detection that the openai TTS handler forwards as `language` (language=auto + detect_llm_output_language): that is
our es/en/ca voice routing. Excluded: nano-parakeet, faster-qwen3-tts, librosa, sounddevice, soundfile.

## Pins
deps/s2s/requirements.in (intent) -> pip 24 --dry-run --report (only-binary, CPU torch index) -> closure.jsonl /
requirements.lock (66 wheels, sha256) + requirements-extra.lock (torchaudio 2.11.0+cpu: Silero hubconf lists it in
`dependencies`, which torch.hub checks). Wheels in wheelhouse/s2s (421 MB), all sha256-verified; `pip check` clean.
Key versions: torch 2.11.0+cpu, transformers 5.21.1, lingua 2.2.0, openai 2.28.0 (upstream pin), nltk 3.10.3.

## Disk (df -h ~)
3.5 GB before -> 3.1 GB (pip resolver cached full torch/lingua wheels, 444 MB) -> 2.7 GB with wheelhouse ->
3.1 GB after removing only this session's 424 pip-cache files (59 older ones kept) -> 1.6 GB after the venv
(1.6 GB installed: torch 616 MB, lingua 292 MB, transformers 119 MB, scipy 149 MB) -> 1.7 GB after removing
torch/test (C++ unit-test binaries) and torch/include (headers); see deps/s2s/SLIMMING.txt.
My install estimate was 1.1 GB: wrong by 0.5 GB (torch and lingua unpack ~4x / ~1.7x).
Floor 1.5 GB: margin ~0.2 GB. Owner option: `sudo apt-get clean` (~0.5 GB of apt cache from the 2026-10-28 install).

## Offline assets fetched and pinned
- Silero for torch.hub: ~/.cache/torch/hub/snakers4_silero-vad_master from snakers4/silero-vad 7e30209a (same rev as
  the app's ONNX), zip sha256 51f478441ea24da0901b009a2cfc81f85124d30e4b4d2d9e1b6d6dd0d91ed7b9; kept hubconf.py,
  LICENSE, src/silero_vad (13 files, 11 MB); silero_vad.jit sha256
  e1122837f4154c511485fe0b9c64455f7b929c96fbb8d79fbdb336383ebd3720. `torch.hub.load(...:master)` -> "Using cache".
- NLTK punkt_tab + averaged_perceptron_tagger_eng in ~/nltk_data (22 MB) via nltk.download (its index checksums).
  NLTK warned that ~/nltk_data's ancestor is group-writable: re-check that loading works at serve time.
- The app's Silero ONNX: ~/.cache/huggingface/assets/reachy_mini_conversation_app/silero-vad/7e30209a... (1.29 MB).

## Privacy checks (source read)
- pipeline/transcript_logging.py: transcripts are logged as `chars=N` unless --log_transcripts (keep off).
- The rich terminal conversation display still prints content to stdout: under systemd that goes to journald ->
  must be disabled (or stdout discarded) in the service. TODO when writing the unit.

## Checks run
`speech-to-speech --help` rc 0 (HF_HUB_OFFLINE=1). torch op OK. Silero via torch.hub from cache: p(silence)=0.0017.
