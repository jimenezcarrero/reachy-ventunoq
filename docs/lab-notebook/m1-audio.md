# M1 audio first contact (2026-10-29 ~00:17 CET), owner-authorized robot access

Labels: hardware-tested (robot speaker/mic through PipeWire defaults); no motors, no daemon; no audio saved (levels only).
- Playback: es_f_greet.wav (6.4 s, synthetic) on "Reachy Mini Audio Analog Stereo" at sink volume 0.40 and 0.70
  (restored to 0.40). Player ran 6.7 s both times. Owner could not confirm hearing it (3D printer running nearby).
- Capture: default source (same device, 16 kHz S16 stereo native, ALSA 'Headset' capture 100 % on, PipeWire vol 1.00)
  delivered exact digital zeros (-180 dBFS) before, during and after playback, at both volumes (levels.jsonl).
- The board is an XMOS-style array with on-chip AEC (SDK media/audio_control_utils.py). USB control reads fail with
  EACCES: the udev rule from the SDK docs (docs/source/SDK/installation.md) is missing.
- GStreamer webrtcdsp does not exist in this Qualcomm build (gstreamer1.0-plugins-bad 1.24.2-qc2 has no webrtc
  elements); on-chip AEC is the candidate for barge-in.
- Daemon import fails: typelib GstApp/GstPbutils missing (gir1.2-gst-plugins-base-1.0).
- Disk: 3.6 GB free after the owner's apt install (111 packages that day; /var/cache/apt/archives 524 MB).

## Owner steps done (2026-10-29T07:33:24+01:00)
- `gir1.2-gst-plugins-base-1.0` installed: GstApp/GstAudio/GstVideo/GstPbutils typelibs present, `gi` imports GstApp
  in .venv, `reachy-mini-daemon --help` rc 0 (was "Namespace GstApp not available").
- udev rule /etc/udev/rules.d/99-reachy-mini.rules active: motor controller (1a86:55d3) and audio board (38fb:1001)
  nodes are 660 group dialout; user arduino is in dialout. No robot access made in this check (sysfs/stat only).
- Disk: 3.5 GB free on / (floor 1.5 GB).

## Audio board diagnosis (2026-10-29 07:45-07:55, hardware-tested, read-only, no moves)
Tool: tools/xmos_read.py (pinned SDK ReSpeaker.read_values; never writes). Full dump: xmos_params_2026-10-29.json.
- Firmware VERSION 2.1.2 (BLD_MSG ua-io16-lin). USB stream: 16 kHz S16_LE stereo in and out.
- Application servicer (VERSION, BOOT_STATUS, USB_BIT_DEPTH), GPO/LED and DOA_VALUE answer normally.
- **Every DSP servicer read fails** (AEC_*, AUDIO_MGR_*, PP_*): first "Read attempt exceeds 100 times"
  (status 64 = retry forever), then status 68. Same with a capture stream running (card2 Capture: Running).
- Mic over PipeWire during that capture: 137 windows, RMS/peak -180 dBFS (exact zeros).
- Reading: the board's DSP pipeline is stalled (its command servicers only run between audio frames).
  A bad/upside-down mic FPC cable alone would give zeros but should not stall the DSP command servicers.
- Matching known issue: SDK firmware CHANGELOG 2.1.4 "Fixes the microphone not outputting sound after a usb reset"
  (also +6 dB input gain). The repo copy of the .bin at 29616bd is a 131-byte git-LFS pointer; dfu-util not installed.
- Official troubleshooting (docs/source/troubleshooting.md "Microphone not working"): zeros -> check mic FPC cable
  orientation / damage.
Next, in order: (1) audio chip restart (power-cycle, or the board's REBOOT command) and re-test;
(2) if fixed, firmware 2.1.4 to stop it recurring; (3) if not, mic cable check per the troubleshooting guide.

## After USB power-cycle (2026-10-29 08:05-08:35, hardware-tested)
- Barrel-only power-cycle did not reset the audio board: it is USB-powered (no USB re-enumeration seen).
  Unplugging USB too fixed it: all DSP servicers answer (AEC_NUM_MICS 4, MIC_GAIN 90, AGC on, PP_ECHOONOFF 1,
  PP_DTSENSITIVE 1, PP_NLATTENONOFF 1). xmos_pp_after_fix.json. AEC_AECCONVERGED stays 0, AEC_RT60 0.0.
  -> firmware 2.1.4 ("mic silent after usb reset") is still worth flashing (owner step: dfu-util + LFS binary).
- The robot re-enumerated on another USB port, and **PipeWire then chose the camera mic as default source**:
  never rely on the default; tools/audio_levels.py now takes AUDIO_MATCH=Reachy_Mini_Audio (node names hold
  serials: resolved in code, never printed).
- Mic alive: room 8 s median -27 dBFS (printer running).
- **Volume**: card mixer 'PCM',1 (master) was -20 dB; the SDK daemon sets index-1 controls to 100% at start
  (volume_control_linux.py _initialize_device), which is why the official app / cookAIware sound normal. Set
  with `amixer -c Audio sset 'PCM',1 100%` (same as the daemon). PipeWire sink 0.40 (= PCM,0 -23 dB) unchanged.
- Echo with AEC on (median RMS dBFS before / during / after the 6.7 s greeting): -69/-74/-56, -58/-65/-37,
  -31/-58/-34 at the quiet setting; -45/-58/-35 at +20 dB. The board suppresses during far-end playback.
- Barge-in level test (bargein_1, owner counting 1-10 at ~1 m during playback, 1-5 after; quiet setting):
  owner voice after playback -10..-22 dBFS; during playback mostly -50..-60 with bumps to -38, and -20 in a gap
  between sentences. ~30-40 dB near-end suppression during playback: near half-duplex. To redo at normal volume.
- Upstream app already implements local barge-in (audio/local_vad.py: Silero VAD, p>=0.6 -> candidate, playback
  ducked to 0.25; stop decided by server VAD). Silero model now cached via the app's own sha256-checked loader
  (~/.cache/huggingface/assets/reachy_mini_conversation_app/silero-vad/7e30209a..., 1.29 MB).
  audio_levels.py VAD=1 runs that same class (barge-in mode during playback) and reports per-100 ms probability.

## Speaker loudness (2026-10-29 08:37-08:50, hardware-tested by ear: owner listening)
- Same chain as the official app (PCM,1 100%, sink 0.40): owner "still pretty low".
- Sink 1.00 + PCM,1 100% (both PCM controls 0 dB): "better but afraid it won't be enough in a noisy place".
  AEC still holds at full volume (mic median -38 before / -42 during playback).
- Loudness processing (audio/loudness.py: compressor + make-up + soft limiter, streaming-safe), greeting es_f
  (orig peak -5.7, RMS -25.0 dBFS), calculated levels:
  - thr -30 ratio 4 makeup 12: RMS -21.2 (played, too timid)
  - thr -40 ratio 8 makeup 26: RMS -17.0, peak -1.0, 0.1% in limiter -> owner: "the second is louder"
  - thr -42 ratio 12 makeup 31: RMS -14.6, 0.5% in limiter (played A/B against -17)
  - thr -45 ratio 20 makeup 34: RMS -15.1 (limiter-bound; ceiling reached ~-14.6)
- Plan B for a noisy doorway: external powered speaker (loses on-chip AEC reference -> half-duplex).
- Owner: medium and strongest 'very similar' -> default = thr -42 ratio 12 makeup 31 (strongest).

## Barge-in at full volume (bargein_2, 2026-10-29 08:50, hardware-tested)
Sink 1.0, PCM,1 100%, loudness -42/12/31 clip (RMS -14.9), owner at ~1 m; VAD = the app's SileroVAD in barge-in
mode during playback (candidate rule p>=0.6, hold p>=0.45). Clip timeline (s): scary 3.1-12.4, greet_f 12.6-19.0,
greet_m 19.3-25.2, scary 25.5-34.8; playback end 35.4.
- AEC_AECCONVERGED now 1 (was 0 at the quiet volume): the linear AEC converged, so near-end speech is no longer
  crushed. Owner voice during playback reached -4..-7 dBFS with p 0.86-1.00 -> barge_in_candidate at 17.5-18.0,
  21.0, 22.0-25.0 s. Echo-only stretches sit at -42..-44 dBFS with p ~0.01-0.04.
- Candidates in the robot's scary lines: 5.5-6.0 s (-23 dBFS; owner told to be quiet) and 30.0-31.0, 33.5-34.0
  (-5 dBFS): owner speech or echo leaks, to be told apart with an echo-only run (nobody speaking).
- After playback: owner 1-5 at 35-42.5 s, p 0.9-1.0, speaking=True.
- Echo-only runs (echoonly_1..3, nobody speaking, same clip/volume, ~96 s of playback in total): during-playback
  mic median -41..-44 dBFS; barge-in candidates: one event, 0.1-0.9 s after playback start (AEC re-adapting at
  onset); none in runs 2 and 3. So bargein_2's -5 dBFS candidates at 30-34 s were the owner's voice, and its
  5.5 s one fits the onset effect. False-candidate rate: 1 per ~96 s, only at onset. Upstream ducks to 0.25 on a
  candidate and stops only on server VAD, so an onset false candidate costs a brief dip. Option: ignore
  candidates in the first ~1 s of each response.
Verdict (hardware-tested, one room, no costume, printer noise): on-chip AEC + upstream local barge-in is viable;
keep barge-in on. Re-test inside the costume and with doorway noise (M5).

## Notes for the daemon run (source/docs read 2026-10-29)
- The SDK daemon puts a 10-band EQ on the speaker output (media_advanced_controls.md "Speaker equalization"):
  -13 dB at 59 Hz ... +5.8/+4.7/+4.9/+3.4 dB at 947/1889/3770/7523 Hz, to undo the head-shell coloration.
  Today's tests bypassed it (direct PipeWire playback), so speech through the app should sound clearer. Our
  loudness output peaks at -1 dBFS: check for clipping after the +5.8 dB bands once the daemon plays it
  (override via ~/.config/reachy_mini/daemon_config.json speaker_eq_gains, or lower the shim make-up).
- Speaker, camera and the mic array are all in the head; the pumpkin skin's body shell (Pumpkin_front/back) sits
  around the body below the head. Owner (2026-10-29): only the front mask is printed so far.
