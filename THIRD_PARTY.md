# Third-party notices

The code in this repository is under the [Apache License 2.0](LICENSE). Everything below belongs to its authors and keeps its own licence. Only the sound effects are stored here; `install/setup.sh` fetches the rest from the original sources, pinned by revision and hash (`install/assets.json`, `install/*.lock`).

## Stored in this repository

The 12 clips in `characters/pumpkin/sounds/halloween/` (greeting, goodbye, scare, attention) were cut and levelled from [OpenGameArt](https://opengameart.org) packs, each marked CC0-1.0 on its page when checked on 2026-10-29. Attribution is not required, and they deserve it anyway:

| Pack | Author |
|---|---|
| [Witch cackle](https://opengameart.org/content/witch-cackle) | AntumDeluge |
| [Evil laughs pack](https://opengameart.org/content/evil-laughs-pack) | Eldritch Grim |
| [Ghost/monster voice](https://opengameart.org/content/ghost-monster-voice-moaning-growling) | qubodup |
| [Ghost voice pack](https://opengameart.org/content/ghost-voice-pack) | Sorth |
| [Scary high pitched ghost](https://opengameart.org/content/scary-high-pitched-ghost) | Fupi |
| [Creaky door hinge](https://opengameart.org/content/creaky-door-hinge-spooky) | w.forster |

Per-file origin and hashes are in `characters/pumpkin/sounds/sounds.json`.

## Downloaded at install time

| What | Used for | Licence |
|---|---|---|
| [reachy_mini](https://github.com/pollen-robotics/reachy_mini) SDK 1.12.0 | robot daemon and motion | Apache-2.0 |
| [reachy_mini_conversation_app](https://github.com/pollen-robotics/reachy_mini_conversation_app) @b731ea1 | session, persona and tool functions, Silero wrapper, unmodified | Apache-2.0 |
| [reachy-mini-emotions-library](https://huggingface.co/datasets/pollen-robotics/reachy-mini-emotions-library) and [dances library](https://huggingface.co/datasets/pollen-robotics/reachy-mini-dances-library) | recorded and procedural moves | Apache-2.0 |
| [speech-to-speech](https://github.com/huggingface/speech-to-speech) @bf39b6c | realtime voice pipeline, unmodified | Apache-2.0 |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) release b11941, linux-arm64-snapdragon | Gemma on the NPU | MIT |
| [Gemma 4 E4B GGUF](https://huggingface.co/ggml-org/gemma-4-E4B-it-GGUF) @a69f018 | her mind, ears and eyes | Apache-2.0 |
| [openai/whisper-base](https://huggingface.co/openai/whisper-base) @e37978b | which language, which request | Apache-2.0 |
| [NanoDet-Plus](https://huggingface.co/opencv/object_detection_nanodet) @5bfd470 | anonymous person detector | Apache-2.0 |
| [Smart Turn v3](https://huggingface.co/pipecat-ai/smart-turn-v3) @f766f81 | kept for speech-to-speech, switched off | BSD-2-Clause |
| [Silero VAD](https://github.com/snakers4/silero-vad) @7e30209 | voice detection | MIT |
| [Piper](https://github.com/OHF-Voice/piper1-gpl) (`piper-tts` 1.8.0) | her voice engine | **GPL-3.0-or-later** |
| [Piper voices](https://huggingface.co/rhasspy/piper-voices) @5041a7a: `es_ES-sharvard-medium` | Spanish | CC BY 3.0 |
| `ca_ES-upc_ona-medium` | Catalan | CC BY-SA 3.0 ES |
| `en_US-ljspeech-medium` | English | public domain (LJ Speech) |
| [ArduinoGraphics](https://github.com/arduino-libraries/ArduinoGraphics) 1.1.4 | the 5x7 font on the matrix, built with the sketch | MPL-2.0 |
| [Reachy Mini Christmas dances](https://huggingface.co/datasets/andito/reachy-mini-christmas-dances) @8e17ab4 | the Christmas tree's ten carols and their dances (`tools/get_carols.py`, `characters/christmas/carols.json`) | none declared: fetched for your own use, never stored here |

`piper-tts` is GPL and `tts_shim.py` imports it. This repository does not ship it, but if you distribute a ready-made image or bundle with Piper inside, the GPL applies to that bundle.

## The music

No song file is stored here. `tools/get_songs.py` downloads each one from Wikimedia Commons and cuts the excerpt on your board. Commons lists these files as public domain or CC0. The status of a recording can differ from country to country, and it is separate from the composition, so check yours if you plan a public performance.

| # | Piece | Performers named on Commons | Commons licence |
|---|---|---|---|
| 1 | Grieg, In the Hall of the Mountain King | Musopen Symphony Orchestra | public domain |
| 2 | Saint-Saëns, Danse macabre | Fourestier, 1953 | public domain |
| 3 | Bach (attr.), Toccata in D minor | | public domain |
| 4 | Mussorgsky, Night on Bald Mountain | | public domain |
| 5 | Berlioz, Symphonie fantastique, Witches' Sabbath | Markevitch, Orchestre Lamoureux, 1962 | public domain |
| 6 | Liszt, Mephisto Waltz | Jorge Bolet | public domain |
| 7 | De Falla, Ritual Fire Dance | Illinois Brass Band | CC0 |
| 8 | Chopin, Funeral March | | CC0 |
| 9 | Holst, Mars | United States Air Force Band | public domain |
| 10 | Mozart, Lacrimosa | Krips | public domain |

Exact files, URLs and hashes are in `characters/pumpkin/sounds/sounds.json`.

The video in `docs/video/` was filmed in a room while she played them, so it contains short excerpts of songs 3 to 10, as heard through her speaker and a phone, and two of the CC0 laughs.

## The costume

Calabacita wears my remix of [Pollen Robotics' Halloween skin](https://github.com/pollen-robotics/reachy-mini-skins/tree/main/pumpkin), with a more realistic texture and improved wings and mask. This repository holds no costume files and only links to the original. Print it from their repository and check its terms there. The Christmas tree character is made for Pollen's [Christmas tree skin](https://github.com/pollen-robotics/reachy-mini-skins/tree/main/Christmas_Tree_Skin), CC BY-NC 4.0, also only linked.

## Names

Arduino, VENTUNO, Reachy, Pollen Robotics, Hugging Face and Gemma are names of their respective owners. This is an independent project, not endorsed by any of them.
