# M7 sleep switch: stop Reachy without dropping the head, 2026-10-30

Why: owner, after testing the sleep switch: Reachy's power button works but the head falls; unplugging the USB is better
because it reconnects without dropping. The button cuts the motors at once, so nothing can react: the head must go
down before the power goes.

## Hardware-tested (owner, robot in hand; logs/service logs)

| owner action | time | result |
|---|---|---|
| power button off, then on | 19:04:46 | robot_lost, silent; session back 19:05:28, first audio 19:05:30 (44 s); head fell |
| USB out, then in | 19:06:45 | state error, robot_lost; plugged in 19:06:57, audio recovered by board reboot, first audio 19:07:23 (38 s); head did not fall |

## Hardware-tested (terminal, backend/sleep.sh, robot plugged in; head not watched)

| step | result |
|---|---|
| sleep 19:15:37 | sleep_requested in 1 s, session closed in 2 s, asleep 8.2 s after the command |
| daemon log | "Putting Reachy Mini to sleep...", "Daemon stopped successfully" (reset_to_sleep ends limp at the sleep pose) |
| while asleep | gemma, shim, s2s up; daemon down; flag present |
| wake 19:15:53 | daemon ready, audio check healthy, first audio 15.4 s after the command; daemon running, motors enabled |

Not checked: the head's real position (daemon log only), a sleep during a reply or a move (mover.close may take up to a
few seconds more), the Pause key, the board's button, the power button after a sleep.

## Keys

Owner test 19:20-19:28 (before this change): neither board button paused her. No key event reached the listener on
pmic_pwrkey or pmic_resin, though the listener was on both; holding the shutdown button shut the board down (boot
19:21:12, back up on her own: stack up 19:23:21). So the shutdown button does not reach Linux as a key press here, and
HandlePowerKey=ignore (owner set it 19:19) is not needed.

The lateral button next to the Grove port: the device tree has gpio-keys/sleep-button, "Sleep Button", KEY_SLEEP,
GPIO 69 of pinctrl@f100000 (gpiochip2), active high, pull-down, wakeup-source. gpio_keys is loaded but the device is
not bound (waiting_for_supplier 1): its pinctrl state sits under thermal-zones. Line 69 is free, not in a reserved
range, reads 0 with pull-down. That the lateral button is this line comes from the node's name only; not pressed yet.

tools/sleep_button.py toggles run/sleep on line 69 (gpiomon, rising edge, pull-down; group gpiod, no sudo) and Pause on
a USB keyboard (group input). The pmic keys were removed so the shutdown button can never toggle sleep. Earlier finding:
systemd-inhibit --what=handle-power-key is refused for this user ("Access denied"). The board documentation pages
gave no button details (docs.arduino.cc: the hardware page lists none, the user manual page came back empty).

Correction, 19:50: the owner pressed the lateral button with line 69 monitored: no event, so it is not that line. The
VENTUNO Q user manual (manualslib copy) puts the user button on the MPU, GPIO_79. Line 79 of pinctrl@f100000: unused,
input, reads 1 idle with the pull left as it is, so active low. The listener now uses line 79, falling edge, pull as-is.
The datasheet download timed out and the manual gives no polarity: active low is read from the idle level.

Correction, 20:56: line 79 is the button (hardware-tested). /proc/interrupts showed 6 falling edges on "msmgpio 79
gpiomon" after the owner's presses, with nothing in the log: gpiomon block-buffers stdout on a pipe. SIGTERM to gpiomon
flushed them and the listener logged the press and she went to sleep. Fix: stdbuf -oL. (The earlier line 69 test had
the same bug, so "no event on line 69" was never measured; line 79 being right makes that moot.)

## "Keeps listening after I stop speaking": Gemma freezes (2026-10-30 21:10-21:30)

Owner after waking her with the button. Not the mic and not the wake.
- hardware-tested: mic at 21:09 -47 dBFS median, Silero frames over 0.5: 1 %, while the server had reported
  visitor_speaking for 50 s. PP_AGCGAIN moved 64 -> 41 -> 9, AEC converged. speech-to-speech only reports the end of
  speech when a reply starts (m6-models.md), so "listening" for 118 s was a reply that never came.
- Every request from task 83 on got no token and was cancelled at 20 s. /slots processing, /health ok.
- Sessions: 19:53 froze at 20:13:42 (a nudge; 45 min session, 22 errors) with no wake involved; 21:00:08 froze on the
  greeting. Wakes at 19:16 and 21:20 were fine. Twice in about 7 h of service, both on text-only requests.
- CAUSE UNKNOWN. Not reproduced, on the running stack with her asleep: identical request x3, short and with the real
  persona (full cache match, n_past set back); greeting -> nudge -> greeting x3 streaming (6 requests); the exact real
  sequence through the pipeline (wake, greeting, nudge, sleep, wake: same n_past 1854). So the cache match seen before
  the 21:00 freeze is not the cause on its own. Line 79 button presses during the 20:42 session (6 edges) did no harm.
  Old gemma.log files are overwritten at start, so 20:13 has no server log.

Safety net (simulated with SIGSTOP on Gemma, 21:23:50): live_talk, after a "timed out" server error, asks Gemma for one
token (25 s limit); no answer -> model_frozen, exit 4; pumpkin_run restarts the stack and greets.
| step | time after the freeze |
|---|---|
| first timeout error (speech-to-speech retries 3 x 20 s here; the real 21:00 freeze gave one at 25 s) | 66 s |
| model_frozen | 95 s |
| stack back up (122 s, 30 s of it stopping a SIGSTOPped server) | 216 s |
| greeting finished | 238 s |
A real freeze is not a SIGSTOP: that restart stopped frozen Gemma by SIGTERM, 79 s for the whole service restart.
speech-to-speech's English failure line is now spoken in her language by the shim (checked through the shim: lang=es,
52 chars), so a freeze no longer flips her to English. stack_ctl stop: Gemma first (it holds the shim's requests),
SIGKILL fallback with a wait for the NPU teardown (checked on a stopped dummy process, not on Gemma again).
Worth checking after the night: the first freeze of a new gemma.log, and whether detection can be shorter than 95 s.

## Reboot test (2026-10-30 15:45, hardware-tested, robot plugged in)

Board up 15:40:30, service 15:40:28 (the clock settles after boot), stack up 15:42:43, greeting 15:43:10: 2 min 40 s after boot. LED App as default, 0 errors in the first 2 min of the session. Not tested: boot without the robot, network off, in-costume run.
