# M5 robot session 1 (2026-10-29 19:10-19:30, owner present; hardware-tested where stated)

## Daemon (SDK 1.12.0, backend/daemon_ctl.sh)
- Offline flags: --headless --no-wake-up-on-start --dataset-update-interval 0 --no-preload-datasets; env
  REACHY_MINI_TELEMETRY=0 DO_NOT_TRACK=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_OFFLINE=1;
  ~/.config/reachy_mini/daemon_config.json {telemetry_enabled: false, turn_enabled: false}. 1.12.0 has no
  telemetry module; TURN (credential refresh over the internet) is on by default in its media server.
- Motors: 9 found, voltage ~5 V stable, start with torque off.
- **Media server fails**: "Failed to create webrtcsink element. Is the GStreamer webrtc rust plugin installed?"
  -> no LOCAL/WebRTC media for SDK clients -> the official app cannot get mic/speaker through the daemon. Owner
  install needed (GStreamer rust webrtc plugin); to be researched and written up.
- The launcher spawns the real daemon as a child: killing the launcher PID left the daemon running (motors on).
  daemon_ctl.sh now records the :8000 listener PID.

## Audio
- First trial: speaker output went to "No such device or address" (set_hw_params ENXIO) ~12 s after the first move
  with a GStreamer pulsesink player; recovered by USB unplug/replug (owner). Not reproduced afterwards: speaker
  checks passed after daemon start, motor enable, goto, and 12 move+sound items (speaker_checks.jsonl, trial.jsonl).
- After the replug the board master PCM,1 was back at 67% (-20 dB) -> "the sound turned low" (owner); set to 100%.
  Hot-plug handling must re-apply it (the daemon would, but its media server does not start).

## Moves (hardware-tested, owner watching): greeting R1-R3, H1-H3 at scale 0.5, all completed, no fault.
Owner: identify items on the LED matrix during trials (to do). No pick yet; other moments not tried.

## Live conversation (tools/live_talk.py, no app, robot still)
- Backend loop worked : speech detected, transcribed, replies generated,
  e2e 3.1 s (stt 0.67 / llm 1.45 / tts 1.04 s), 6 turns; 2 replies cancelled by new speech.
- **Owner heard nothing** (not even the greeting, to confirm). PipeWire logged no errors. Suspect: the pw-cat raw
  playback path (pw-play of WAV files worked). To check offline by recording the sink monitor.
- LED states unavailable in the client (ModuleNotFoundError in .venv for led_client's dependency).
Everything stopped at 19:30 (client, daemon -> sleep pose, model servers).

## Fixes after the session (2026-10-29 19:30-19:45, owner away)
- **Silent conversation = my bug**: pw-cat 1.0.5 has no --raw; the player exited at once and its error was hidden.
  live_talk.Player now uses GStreamer (fdsrc ! rawaudioparse ! pulsesink) and logs player exits.
  tools/playback_selftest.py (records the speaker sink monitor): phrase reached the speaker, -17.9 dBFS max,
  11 x 100 ms frames above -40 dBFS (hardware-tested, no listener).
- LED states: led_client.py --stdin under /usr/bin/python3 (has msgpack); live_talk drives it; router calls OK.
- **USB/audio stall**: kernel at 19:14:13 "uac_clock_source_is_valid(): cannot get clock validity ... cannot get
  freq (v2/v3): err -71" on the first speaker open since the morning; hub 1-2 is a single-TT USB 2.0 hub shared
  with the camera (autosuspending) and the motor controller; "clear tt 1 ... error -71" at the replug. Audio board
  power control is "on" (no autosuspend). Root trigger not reproduced.
  tools/audio_recover.py check|recover: DSP read, speaker open probe (hang = fail), master volume; recovery =
  XMOS REBOOT command (tested: 5.4 s, re-enumerated, healthy) then USB port reset fallback (tested: 5.1 s,
  healthy; volume resets to 67 % after any re-enumeration and is restored). live_talk runs recover before a session.
  Prevention: firmware 2.1.4 (OWNER_STEPS.md; binary is in the installed SDK, only dfu-util is missing).
- **Daemon media server**: needs the GStreamer rust webrtc plugin, which Pollen's Linux guide builds from source
  (rustup + cargo-c + gst-plugins-rs 0.14.5): several GB, not possible on this disk (2.2 GB free, floor 1.5 GB).
  Without it the official app has no mic/speaker via the daemon. Options for the owner (see reply).
