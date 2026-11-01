<p align="center">
  <a href="docs/video/calabacita-show.mp4"><img src="docs/img/show-teaser.gif" width="320" alt="Calabacita, a Reachy Mini in a pumpkin skin with bat-wing antennas, dancing on a desk beside the Arduino VENTUNO Q board that runs her"></a>
  <br><sub><a href="docs/video/calabacita-show.mp4">▶ Watch her show, with sound</a></sub>
</p>

<h1 align="center">reachy-ventunoq</h1>

<p align="center"><b>Give a Reachy Mini a character and put its whole mind on one Arduino VENTUNO Q.<br>No cloud, no laptop, nothing leaves the board.</b></p>

<p align="center"><a href="#meet-calabacita">Meet her</a> · <a href="#how-a-sentence-travels-through-a-pumpkin">How it works</a> · <a href="#things-that-went-bump-in-the-night">The bugs</a> · <a href="#build-your-own">Build yours</a> · <a href="characters/README.md">Add a character</a></p>

---

Calabacita is a robot pumpkin who stands at your door, notices you, cackles, and strikes up a conversation. She hears, sees, thinks, speaks and dances on the beat, and all of it runs on one Arduino board.

I built her for Halloween 2026 with an AI coding agent (Claude Code), and on the night she performed. Getting there meant fixing a microphone that heard nothing, a voice too slow to finish a sentence, motors she mistook for visitors, and a first model that was fast but not clever enough for a real conversation. My own benchmark of local LLMs, [local-agent-arena](https://github.com/jimenezcarrero/local-agent-arena), pointed me to a better one.

## Meet Calabacita

**Calabacita** ("little pumpkin") is a [Reachy Mini Lite](https://huggingface.co/docs/reachy_mini/) wearing my remix of [Pollen Robotics' printed pumpkin skin](https://github.com/pollen-robotics/reachy-mini-skins/tree/main/pumpkin), with a more realistic texture and improved wings and mask. She's theatrical, a bit of a troublemaker, and she laughs *«¡muajajá!»* ("mwahaha!"). Plug her in and she starts by herself.

| You | She |
|---|---|
| Walk up | Turns towards you, cackles, and greets you |
| Stand there saying nothing | Keeps going: carries on the chat, tries a riddle, or calls out the colour of your jersey |
| Leave her alone | Looks around for someone and calls out to anyone passing |
| Say *«Cuéntame un cuento»* ("Tell me a story") | Tells a new short story, full of creaks and clumsy monsters |
| Interrupt her | Stops and listens |
| Say *«¡Baila!»* ("Dance!") | Dances on the beat to one of ten pieces of classical music |
| Say *«Baila Lacrimosa»* ("Dance the Lacrimosa") | Plays the Lacrimosa from Mozart's Requiem and sways with the choir, growing as the music grows |
| Ask *«¿Qué ves?»* ("What do you see?") | Says *«¡A ver qué veo!»* ("Let's see what I can see!"), takes one frame, and tells you what she sees |
| Say you're an adult and want real fear | Gives you two or three truly unsettling sentences. As soon as a child speaks, she goes back to being sweet |

She speaks Spanish and Catalan, follows you from one to the other, and switches to English if you ask. In Spanish she says *«la noche de muertos»* ("the night of the dead"), because her voice mangled "Halloween" so badly that I retired the word.

### Her face

There's no screen. The board's 8×13 LED matrix is her whole interface, and you can read it from across the room. These are the real frames at their real speed, from [`glyphs.py`](characters/pumpkin/glyphs.py).

<p align="center"><img src="docs/img/led-tour.gif" width="364" alt="The LED matrix of the board playing a pumpkin's faces: booting, greeting, listening, thinking, speaking, dancing, looking and sleeping"></p>

<table>
<tr>
<td align="center"><img src="docs/img/led-boot.gif" width="170" alt=""><br><b>Boot</b></td>
<td align="center"><img src="docs/img/led-loading.gif" width="170" alt=""><br><b>Loading models</b></td>
<td align="center"><img src="docs/img/led-idle.gif" width="170" alt=""><br><b>Waiting</b></td>
<td align="center"><img src="docs/img/led-seeking.gif" width="170" alt=""><br><b>Looking for someone</b></td>
</tr>
<tr>
<td align="center"><img src="docs/img/led-greeting.gif" width="170" alt=""><br><b>Greeting</b></td>
<td align="center"><img src="docs/img/led-listening.gif" width="170" alt=""><br><b>Listening</b></td>
<td align="center"><img src="docs/img/led-thinking.gif" width="170" alt=""><br><b>Thinking</b></td>
<td align="center"><img src="docs/img/led-speaking.gif" width="170" alt=""><br><b>Speaking</b></td>
</tr>
<tr>
<td align="center"><img src="docs/img/led-dancing.gif" width="170" alt=""><br><b>Dancing</b></td>
<td align="center"><img src="docs/img/led-looking.gif" width="170" alt=""><br><b>«¿Qué ves?»</b><br>("What do you see?")</td>
<td align="center"><img src="docs/img/led-sleep.gif" width="170" alt=""><br><b>Asleep</b></td>
<td align="center"><img src="docs/img/led-wait_robot.gif" width="170" alt=""><br><b>Connect the robot</b></td>
</tr>
</table>

## How a sentence travels through a pumpkin

<p align="center"><img src="docs/img/pipeline.png" width="860" alt="Diagram: the Reachy Mini's camera, microphones, speaker and motors connect by USB to the VENTUNO Q. On Linux, presence.py and live_talk.py talk to speech-to-speech, tts_shim.py and Gemma 4 on the NPU; on the microcontroller, the LED sketch receives a heartbeat."></p>

Say *«¿Eres de verdad?»* ("Are you real?") at the door:

1. **Her microphones** pick you up, and the chip on the robot's audio board removes her own voice. [`live_talk.py`](tools/live_talk.py), the stage manager, keeps the mic closed while she talks or moves, and opens it the moment you interrupt.
2. **[speech-to-speech](https://github.com/huggingface/speech-to-speech)** (Hugging Face's pipeline, unmodified) notices you've stopped and sends your audio on.
3. **[`tts_shim.py`](backend/tts_shim.py)** asks Whisper which language that was, in about half a second. In the background, Whisper also catches whether you asked her to look, dance or sing.
4. **Gemma 4 E4B**, on the NPU, *hears your audio directly*, with no transcript in between, and writes a reply sentence by sentence at 10.5 tokens per second.
5. **Each sentence** passes a safety filter, then [Piper](https://github.com/OHF-Voice/piper1-gpl) speaks it at 4 to 10 times real time.
6. **She talks**, and every reply comes with a small silent emotion from Pollen's library, scaled to half size to stay inside the shell.

From the end of your question to her first sound takes **about 4.4 seconds** with real visitors. She fills the pause by nodding, with her thinking face on.

The camera runs a person detector at 2 frames per second, so she knows someone is there, how many people, and where. She never knows *who*. And [`supervisor.sh`](backend/supervisor.sh) treats every part as replaceable: a stalled model, an unplugged robot or a reboot each has a route back to talking, with exactly one greeting at the end.

Pollen's official [conversation app](https://github.com/pollen-robotics/reachy_mini_conversation_app) is still in here: the persona, tools and greeting come from its own functions, unmodified. Only its audio path had to go, because the daemon's media server needs a GStreamer plugin compiled from source, and that takes several GB this board didn't have. `live_talk.py` does that job instead.

### How she dances

Ask her to dance and she picks a piece at random, playing all ten before any comes back:

Grieg's *In the Hall of the Mountain King*, Saint-Saëns's *Danse macabre*, Bach's *Toccata in D minor*, Mussorgsky's *Night on Bald Mountain*, Berlioz's *Witches' Sabbath*, Liszt's *Mephisto Waltz*, De Falla's *Ritual Fire Dance*, Chopin's *Funeral March*, Holst's *Mars*, and Mozart's *Lacrimosa*.

The Lacrimosa is my favourite, so it's the one you can ask for by name.

Most robot dances play on a timer, so they drift off the music. Hers are tied to the *beat number*. [`beat_map.py`](tools/beat_map.py) (numpy only, offline) finds each song's beats with [Ellis's method](https://www.ee.columbia.edu/~dpwe/pubs/Ellis07-beattrack.pdf), which can follow a conductor who slows down, and Pollen's dance steps are shifted so their turning points land on them. At show time, [`dance.py`](tools/dance.py) turns the music's clock into a beat and the beat into a pose, 50 times a second, leading by the 180 ms her head takes to respond and the 189 ms the speaker takes to start. Both were measured.

It works best with a clear pulse: by calculation, 83 % of her head turns in the Toccata land within 80 ms of a beat, against 19 % by chance. The *Ritual Fire Dance* recording is too fast to nod to, so that one stays at chance level. The Lacrimosa needed its own treatment. The tracker first locked onto the quick strings, so it now searches for the slow pulse of the score, about 32 beats per minute, and her steps grow as the choir grows.

## Things that went bump in the night

The measurements behind each of these are in the [lab notebook](docs/lab-notebook/README.md), the working record of the build.

**The perfect silence.** First contact with the microphone returned exact digital zeros, −180 dBFS, a silence no real room produces. The audio chip's DSP had stalled. Power-cycling the robot didn't help, because the audio board runs on USB power. Only unplugging the USB brought it back.

**A perfect conversation, in silence.** The first conversation with a person worked perfectly, according to every log. Speech detected, replies generated, and nothing from the speaker: `pw-cat` 1.0.5 has no `--raw` option, and the player quit at once with its error hidden. Lesson: a helper process that can fail silently will.

**The voice that couldn't keep up.** She interrupted herself on 14 replies out of 14, hearing her own voice and taking it for a visitor. Fixing that exposed something worse: she managed three or four words and stopped. Her first voice, a neural model, ran at 0.8× real time, so a story took longer to generate than to tell, the gaps in the audio reopened the mic, and she cut herself off again. Piper runs 4 to 10× real time on the same cores and ended the problem.

**A greeting for everyone.** Every visitor got the same line, 13 times out of 13: *«¡Buenas noches! ¿Quieres hablar contigo?»* ("Good evening! Do you want to talk to you?"). The model file defaulted to greedy sampling. Turning sampling on brought the opposite trouble: after 25 turns she repeated one reply fifteen times in a row. The first cure stopped the loop and her sense with it, mangling *disfraz* ("costume") into *disfracita*, *disfracida*, *disfracisa*. The final setting applies the anti-repetition penalty only to the last 400 tokens.

**Fast isn't the same as clever.** Her first model, LFM3, was quick: 26.8 tokens/s on the NPU. In real conversation it looped and talked nonsense, and no sampling setting was going to fix that. My benchmark, [local-agent-arena](https://github.com/jimenezcarrero/local-agent-arena), pointed the way: its notes rated Gemma 4 E4B for quality and showed how to run a model that size across two NPU sessions on this very board. Gemma runs at 10.5 tokens/s, less than half the speed, and it was worth it.

**Catalan doesn't exist, says the model.** LFM3 heard the Catalan *«Hola! Com et dius?»* ("Hi! What's your name?") as the nonsense *"Olha, coma Deus"*. Gemma understood it but wrote it down in Spanish, and when asked which language it was hearing, it said Spanish every time. So Whisper got a small job, naming the language. On synthetic voices it scored 27 of 27 once Catalan was allowed to win from only 8 % probability.

**Her motors have a voice.** In an empty, dark room she kept perking up: 13 false visitors, all of them right after she moved. Servo whine at −18 dBFS reads as speech to a voice detector, at up to 98 % confidence. Now the mic closes during a move, and speech over a move has to last a full second to count.

**The sleep button that did nothing.** Reachy's power button cuts the motors and the head drops, so I wanted a physical button on the board to put her to sleep first. The device tree said the side button was GPIO 69. Pressing it did nothing. The user manual said GPIO 79. Pressing that did nothing either, until `/proc/interrupts` showed six presses had arrived: `gpiomon` was buffering its output in a pipe, which meant the GPIO 69 test had proved nothing. One `stdbuf -oL` later, she had a sleep button.

**La cremosa.** My last request on Halloween was that saying *«baila Lacrimosa»* ("dance the Lacrimosa") should start it. Whisper, which knows no Mozart, wrote "la cremosa" ("the creamy one") and the meaningless "la quimosa". The pattern now accepts the whole creamy family, everyday words like "la crema" ("the cream") don't trigger it, and it worked by real voice that night.

## The night itself

[The video](docs/video/calabacita-show.mp4) was filmed that night on my phone, in one take. It's cut down between songs, but the picture and sound are real: eight of her ten pieces through her own speaker, with the board that runs her sitting beside her.

Watch the last 25 seconds, which have no cuts. Nobody asks her for anything. Her camera has noticed me filming, so she waits for the music to end, laughs to fill the time while Gemma generates a line on the NPU, and Piper speaks it: *«¡Qué valiente eres! He estado esperando a alguien como tú toda la noche.»* ("How brave you are! I've been waiting for someone like you all night.") Her only prompt was a one-sentence stage direction.

Her log for the end of the night: 9 sessions, 21 visitor turns, 59 spoken replies, 235 moves (3 skipped) and 5 dances, the Lacrimosa three of them. Nothing stalled and nothing crashed. Then the sleep button, and goodnight.

## Build your own

**You need**

- A Reachy Mini Lite with its power supply, on the VENTUNO Q's USB
- An Arduino VENTUNO Q, with its 16 GB of RAM and the NPU
- About 10 GB free on disk, and internet during installation only
- Optional but recommended: Pollen's [pumpkin skin](https://github.com/pollen-robotics/reachy-mini-skins/tree/main/pumpkin), printed in PLA. Calabacita wears my remix of it. Keep the camera, mics and speaker clear

**Install**

```bash
git clone https://github.com/jimenezcarrero/reachy-ventunoq
cd reachy-ventunoq

sudo install/system.sh     # packages, the robot's udev rule, groups, start without login
# log out and back in, so the groups apply

install/setup.sh           # Python environments, 5.7 GB of models, voices, songs: allow about an hour
```

Models, voices and packages are pinned by revision and sha256, and `setup.sh` can be run again after a failure. The last steps change what the board runs, so they're yours to take. `app start` stops any other Arduino App:

```bash
cp -r arduino-app/reachy-led ~/ArduinoApps/
arduino-app-cli app start ~/ArduinoApps/reachy-led                # flash the faces
arduino-app-cli properties set default ~/ArduinoApps/reachy-led   # keep them at boot
systemctl --user enable --now reachy-character                    # she starts, now and at every boot
```

The matrix shows the loading animation, then asks for the robot if it isn't connected. When she's ready, stand in front of her. I built her on one board, so a freshly flashed one may need a small fix: pull requests are very welcome.

**Living with her**

| To | Do |
|---|---|
| Put her to sleep or wake her | Tap the board's lateral button, press Pause on a USB keyboard, or `backend/sleep.sh sleep` / `wake` |
| Turn the robot off | **Sleep first.** Reachy's power button cuts the motors at once, and the head falls |
| Shut the board down | Hold the board's vertical button |
| Play all the songs | `touch run/show` |
| Play one | `echo dance:H10 > run/show` |
| Stop her for manual work | `systemctl --user stop reachy-character` |
| See what she's doing | `tail -f logs/service/supervisor.log logs/service/live.jsonl` |
| Test with nobody around | With her running, `.venv/bin/python tools/fake_visitor.py render` once, then `touch run/mute run/fake`: from the next session a scripted visitor talks to her with the speaker off |

**If something's wrong**

| You see | It means |
|---|---|
| `R?` and `CONNECT REACHY` scrolling | No robot on USB, or its power is off |
| `HOST FROZEN` scrolling | Linux has stopped, and the microcontroller noticed its heartbeat was gone. Hold the board's vertical button to restart. If it comes back, make sure `RuntimeWatchdogSec` is off: [my board's freezes](docs/lab-notebook/m10-freeze.md) stopped when I removed it |
| She apologises and offers a riddle | Gemma stalled on the NPU, about once in 156 requests in my tests, cause unknown. She covers with riddles while only Gemma restarts. There's nothing to do |
| `E` and a number | She says what failed. Most errors recover by themselves, so give her a minute |
| Silent microphone after replugging | The known 2.1.2 firmware bug: unplug the robot's USB for 10 s, or flash [2.1.4](docs/lab-notebook/m5-firmware-steps.md) |
| Very quiet speaker | The volume resets after any USB event; she restores it each session. `.venv/bin/python tools/audio_recover.py check` reports it |
| She keeps answering the chatter of a group | Her weakest case. She ends a turn after 10 s of talk, a judgement call in `tools/live_talk.py` you may want to tune |

## More characters

The pumpkin is only the first character: a Christmas tree and an Easter bunny are the next ideas. Each lives in its own folder under [`characters/`](characters/README.md) with a persona, lines, faces, sounds and songs, and the engine stays the same. The [guide](characters/README.md) lists what still lives in the engine.

```
characters/    who she is: persona, lines, faces, sounds, songs
tools/         the stage: conversation, vision, dance, tests
backend/       model stack, voice, supervisor
arduino-app/   the LED sketch for the board's microcontroller
install/       everything pinned: packages, models, service
docs/          images, the video and the lab notebook
```

## Privacy, and being kind to children

Her visitors are strangers, and many are children, so these were rules from the first day:

- **Nothing is stored.** No audio, no images, no transcripts. Frames live in one buffer until the next frame. Logs hold times and counts. Even the colour she calls out stays out of the log.
- **Nobody is recognised.** The camera counts people and finds where they stand. There is no face recognition anywhere in this project.
- **Conversations are forgotten** when the visitor leaves.
- **Nothing leaves the board.** No telemetry, no remote tools, no long-term memory.

Language models improvise, so she has guard rails. Her persona rules out topics no robot should raise with a child and forbids asking for names, ages or addresses, and a filter just before the speaker refuses any sentence on its blocklist, whatever the model produced.

No filter is perfect, though, and she can't verify an age: a child who says "I'm an adult" gets the scary mode, without gore, until someone asks her to stop.

If you put her in front of the public, tell people there's a camera and microphone, and stay nearby.

## Credits

Standing on the work of [Pollen Robotics](https://www.pollen-robotics.com/) (Reachy Mini, its SDK, its moves, and the pumpkin skin hers is remixed from), [Hugging Face](https://github.com/huggingface/speech-to-speech), the [llama.cpp](https://github.com/ggml-org/llama.cpp) team, Google DeepMind (Gemma), [Piper](https://github.com/OHF-Voice/piper1-gpl), OpenAI (Whisper), NanoDet, Silero, Arduino, the CC0 sound makers of OpenGameArt, and the musicians and archivists behind Wikimedia Commons. Full list and licences in [THIRD_PARTY.md](THIRD_PARTY.md).

The code here is [Apache-2.0](LICENSE). Happy *noche de muertos* (night of the dead). 🎃
