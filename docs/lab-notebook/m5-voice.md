# M5 reply voice: Omni CPU TTS vs Piper vs Omni on the GPU, 2026-10-29 night — measured, robot off

Why: Omni's TTS is slower than real time on this board, so long replies stopped mid-word with the talking face
(m5-live.md live_11/12, owner: "really annoying"). Nothing was played: speed measured, WAVs written for listening
(not kept).

## A. Piper (piper-tts 1.8.0 in .venv-s2s, installed by the owner; voices in assets/voices, see assets/SOURCES.md)

tools/voice_bench.py, pinned to the A78C cores (taskset -c 0-3). x_realtime = seconds of speech per second of work.

| sentence | Piper | Omni CPU TTS (current) |
|---|---|---|
| es greeting, 66 chars | 7.7x (first audio 0.16 s) | 0.8x (1.20 s) |
| es story, 137 chars | 9.6x (0.79 s) | 0.8x (1.43 s) |
| es riddle, 99 chars | 6.4x (0.41 s) | 0.7x (1.31 s) |
| ca greeting, 70 chars | 7.5x (0.09 s) | 0.7x (1.13 s) |
| en greeting, 72 chars | 8.6x (0.14 s) | 0.7x (1.18 s) |

While the NPU chat server generates (bench_concurrent.jsonl): Piper 4.4-5.4x; Omni ~0.6x (m5-live.md).
Through backend/tts_shim.py --engine piper (port 8094 test): es 3.32 s of audio in 0.57 s, ca 3.77 s in 0.53 s.

## B. Omni TTS on the GPU (llama.cpp 1b4554e, GGML_OPENCL, Adreno 623, 7642 MiB) — failed

Built llama-server with OpenCL (headers present; -DOpenCL_LIBRARY=/usr/lib/aarch64-linux-gnu/libOpenCL.so.1).
Both with the Adreno kernels (default) and without (-DGGML_OPENCL_USE_ADRENO_KERNELS=OFF) the server loads, then the
first /tts aborts: clEnqueueNDRangeKernel error -54 (CL_INVALID_WORK_GROUP_SIZE), ggml-opencl.cpp:1231 GGML_ASSERT.
llama.cpp's OpenCL backend targets Adreno 7xx/8xx; this is a 6xx. Logs: opencl_*.log, gpu_server*.log. The
157 MB build directory was deleted afterwards (disk floor).
