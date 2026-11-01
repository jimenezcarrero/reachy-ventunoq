# Owner steps: audio board firmware 2.1.4 (fixes "microphone not outputting sound after a usb reset")

Why: the audio board (fw 2.1.2) stalled twice on 2026-10-29 (silent mic in the morning; speaker refused to open in
the evening, kernel "cannot get freq ... err -71"). Software recovery now exists (tools/audio_recover.py: chip
reboot, then USB port reset; both tested, ~5 s), but 2.1.4 is Pollen's fix for the root cause.
The firmware file ships inside the installed SDK (reachy_mini 1.12.0); only dfu-util is missing.

## 1. Install dfu-util (Ubuntu package 0.11-1, 123 kB)
    sudo apt-get install --no-install-recommends dfu-util
Verify: `dfu-util --version` prints 0.11.   Rollback: `sudo apt-get remove dfu-util`.

## 2. Flash 2.1.4 (robot plugged in; robot daemon and conversation stopped)
    cd .venv/lib/python3.12/site-packages/reachy_mini/assets/firmware
    sha256sum reachymini_ua_io16_lin_v2.1.4.bin
    # must be 803c9174f0ddb8bca9bc7fd5418c2051b720391ea6a0c4f77b36267b368446c7
    sudo dfu-util -R -e -a 1 -D reachymini_ua_io16_lin_v2.1.4.bin
(Pollen's own update.sh in that folder runs the same dfu-util command.) Takes under a minute; the board re-enumerates.
Verify (I can run these): `.venv/bin/python tools/xmos_read.py VERSION`
shows [2, 1, 4]; `tools/audio_recover.py check` reports healthy.
Rollback: the same dfu-util command with reachymini_ua_io16_lin_v2.1.2.bin (also in that folder,
sha256 661429a93b155cdbfed1e6c214820fd42e3372a08c3930f14fcd4e6db5be6796). If a flash fails midway, the XMOS keeps
its factory image and boots it.
After flashing: 2.1.4 adds +6 dB microphone gain, so I re-run the echo/barge-in level checks (m1-audio.md).
