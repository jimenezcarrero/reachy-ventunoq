# Lab notebook

The raw record of the build, written as it happened, with the wrong turns left in. The main [README](../../README.md) is the story; this is the evidence.

Reading guide:

- **Labels.** Each result says how it was obtained: *hardware-tested* (on the robot or the board), *simulated* (synthetic speech or a fake visitor), or *calculated*.
- **Voices.** "The owner" is the human who built the robot. "I" and "my bug" are Claude Code, the AI agent that wrote most of the code and these notes.
- **What is missing on purpose.** Raw logs, audio, images and transcripts are not here: nothing a visitor said or did was ever stored. Files such as `live_7.jsonl` are mentioned but not included. So are one-off measurement scripts (`tools/voice_bench.py`, `tools/repeat_check.py` and others).
- **Paths.** Some older pages describe setups that were later replaced, such as the LFM3-Omni model and its servers.

| Page | What happened |
|---|---|
| [m1-audio](m1-audio.md) | First sound. A microphone of perfect digital zeros, a volume 20 dB too low |
| [m1-lang](m1-lang.md), [m1-deps](m1-deps.md), [m1-s2s](m1-s2s.md), [m1-shim](m1-shim.md) | Language tests, pinned dependencies, the offline backend end to end |
| [m2-led-spike](m2-led-spike.md), [m2-led-anim](m2-led-anim.md) | Host to MCU LED path, then the pumpkin faces |
| [m5-persona](m5-persona.md), [m5-live](m5-live.md), [m5-robot](m5-robot.md) | Her character, the first live talks, the first session on the robot |
| [m5-repeat](m5-repeat.md), [m5-voice](m5-voice.md), [m5-sounds](m5-sounds.md), [m5-firmware-steps](m5-firmware-steps.md) | The 15x loop, the search for a voice, sound effects, the audio firmware |
| [m6-models](m6-models.md), [m6-lang](m6-lang.md), [m6-tone](m6-tone.md) | Moving to Gemma 4, controlling the language, how scary is scary |
| [m7-sleep](m7-sleep.md) | The hunt for the sleep button, first Gemma freezes |
| [m8-vision](m8-vision.md), [m9-stage](m9-stage.md) | Anonymous presence, stagecraft, motors that sound like visitors |
| [m10-freeze](m10-freeze.md) | Gemma stalls (18 in 2800 requests) and the board freezes |
| [m11-chatter](m11-chatter.md) | Several people talking at once |
| [m12-look](m12-look.md) | «¿Qué ves?», beat-matched dances, the Lacrimosa |
| [m13-publish](m13-publish.md) | Rebuilding it as this repository, tested on the robot before publishing |
| [m14-christmas](m14-christmas.md) | The Christmas tree: carols on the hour, the dance pack fitted to the skin, ears for «canta» |
