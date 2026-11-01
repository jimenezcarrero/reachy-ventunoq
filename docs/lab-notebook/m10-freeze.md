# M10 Gemma freeze, caught on 2026-10-31 at 00:27

Freezes so far: 2026-10-30 20:13 and 21:00 with the robot talking, and 00:27 with no robot, no service and no audio.

## What happened at 00:27 (hardware-tested)
Sequential text requests straight to Gemma on :8096, one at a time (`quality.py`, the scripted sequence kept in
proactive_seq.json + tools/freeze_hunt.py). Request 17 of the session: `launch_slot_` logged, then nothing. Gemma's uptime
was 88 min. About 78 requests had worked since its start. /health stayed ok, /slots answered at once with is_processing true and
a stale n_decoded, 0 % CPU. Cancelling the client's request did not free the slot.

threads_1.txt, taken while frozen: 4 threads in fastrpc_wait_for_completion, 2 in poll, 18 in futex, 1 in accept. The
process is not spinning: it waits on the NPU and no answer comes. A user stack needs root (ptrace_scope 1): not taken.

So the robot, the camera, the audio path, speech-to-speech and the shim are ruled out as necessary. The cause is inside
Gemma on the NPU (llama-server b11941 with two HTP sessions); the root cause is still unknown.

## Is it deterministic? (hardware-tested)
freeze_trials.sh: the same sequence on a fresh stack. Trial 1: 200 requests, no freeze, past the point of the first freeze
(hunt.jsonl). Stopped there: not a fixed request. No new graph reallocation in the 12 requests before the freeze; the frozen request's own
one cannot be seen, so that does not clear it. Rate so far: 1 freeze in about 280 direct requests.

## Recovery, simulated (SIGSTOP on Gemma just before a visitor's turn, muted, through the service)
| run | noticed after | Gemma back after | total |
|---|---|---|---|
| timer on response.created (dropped) | 135 s | 20.7 s | 156 s |
| slot watch | 14 s | 19.0 s | 33 s |
Before tonight: about 4 minutes. Gemma's load is short because its file stays in the page cache. SIGSTOP is not the real
freeze: there /slots answers, here it does not, and both count as frozen. The real one has not been seen by this code.

## What changed for the visitor
Freeze handling no longer waits for a cure (tools/live_talk.py stall(), stack_ctl.sh restart-gemma):
- Gemma's /slots is polled every 2 s: a request with no new token for 12 s is a freeze (was: 30 s without audio, then a
  25 s probe). Watching the slot matters: speech-to-speech sends response.created only with the first audio, so a timer on
  it never started and the first simulation took 135 s to notice;
- only Gemma restarts, killed at once; her voice (shim) and the session (speech-to-speech) stay up;
- meanwhile she apologises and performs: riddles she solves herself, moves and sounds, with the mic closed;
- the conversation goes on afterwards. If the restart fails, supervisor.sh restarts the whole stack as before.

## Real freeze with the new code, 03:18 (hardware-tested, muted, simulated visitor)
Unprovoked, during a reply, after some tokens. Noticed at 03:18:21 (`answers: true`: the real kind), Gemma back 03:18:40.
Found by it: she then stayed mute. speech-to-speech's retry created a response during the stall, `active` stayed true. In the
SIGSTOP run a visitor's barge-in had hidden it.

## Is it time? No
Freezes: 2 min after a start (21:00), 81 and 88 min. No freeze: 91 min (33 requests), 42 min (45), 12 min (201). Neither uptime
nor request count fits, so no planned restarts. About 1 freeze per 150-200 requests, on 530 since 22:59.

## A/B of NPU settings, 03:59-06:52 (hardware-tested, service asleep, no audio, scripted text straight to Gemma)
backend/freeze_ab.sh, tools/freeze_hunt.py: 200 shuffled requests per block, rotating, restart on every freeze. Per request in
ab_<variant>.jsonl, per block in ab.jsonl, the server log of each freeze in frozen_<variant>.HHMMSS.tail.
| variant | requests | freezes | requests per freeze | median request |
|---|---|---|---|---|
| base | 1000 | 7 | 143 | 3.13 s |
| GGML_HEXAGON_OPQUEUE=1 | 1000 | 4 | 250 | 3.18 s |
| GGML_HEXAGON_POWER_MODE=sustained_high_performance | 800 | 7 | 114 | 3.19 s |
Decision: nothing changes. 7 against 4 is within chance, the last rotation was cut at 06:45 (sustained has one block less), and
no variant cures it. All together: 18 freezes in 2800 requests, 1 per 156.

- Restart worked 18 of 18 times with kill -9, each time on the first try.
- Request numbers since the last start at each freeze: 3 21 23 24 29 38 42 54 61 64 65 107 116 128 134 165 177 188. Three came
  within 3 minutes twice (04:25-04:28, 05:19-05:24). More early ones than a flat rate would give, but blocks end at 200 and that
  favours small numbers, so it is a hint only. A restart does not protect her from the next freeze.
- Any kind of request: 15 different ones of 24 in the sequence, short visitor lines and long stage directions.
- The log always stops at launch_slot_, but that is the last line it writes during a request, so it does not say where in the
  request the NPU stopped answering. The freeze at 03:18 came after some tokens.
- GGML_HEXAGON_OPPOLL was not tried: it is only a poll timeout.

## Board freezes on 2026-10-31, afternoon (hardware-tested, from the journal)

Four full-host hangs today, all the same way: no SSH, the LED on the Host signal, the owner has to hold the board button.

| Boot | Last normal journal line | `watchdog0: pretimeout event` | What was running |
|---|---|---|---|
| 1d58ef | 07:02 | (watchdog not on yet) | fake visitor, Gemma restarted about 2.5 min before |
| de85e0 | 12:05:27 | 12:05:50 | live session + direct phrase test against Gemma |
| 4c02cd | 13:35:01 | 13:35:40 | ASLEEP since 13:29, Gemma idle; downloads + full-piece numpy beat scan |
| 1dc265 | 17:30:11 | 17:34:15 | ASLEEP since 17:24, Gemma idle; downloads + full-piece numpy beat scan |

- The last two came within about two minutes of starting the full beat scan. At one freeze per 2.5 hours that is about 1% by chance each, so it is very likely a trigger, or part of one, though nothing shows how. The scan is not repeated: tools/dance_cut.py reads only seconds of audio.
- It is not the conversation and not Gemma traffic: both of the last two came with nobody in session.
- Not RAM: 5.5 GB available at 13:30 (sar), and the 17:34 scan was rewritten to use small blocks.
- At 59 s into a freeze the kernel and journald are still alive: they logged and stored the pretimeout line. The full bite at 60 s never brought the board back. So the owner's step is `pretimeout_panic` as governor with kernel.panic=-1 (the kernel reboots at the bark), and hung_task_timeout_secs=20 so a hang leaves stacks in the journal first.
- Scratchpad in /tmp is lost at each reboot: the owner lost nothing, but work in progress must go in the repo tree.
- Mistake of mine: after the 17:34 freeze she booted into tools/live_talk.py half-edited (dances without a beat map), crashed in Mover(), and the process stayed alive, so the supervisor waited for ever. Fixed the code and killed that PID; the hang of a crashed live_talk is still open.

## Correction, 2026-10-31 17:58 (hardware-tested facts, the cause still unproven)

Two more freezes: 17:45:25 (asleep, downloads, no beat scan) and 17:53:51 (AWAKE, in a conversation, throttled download and decode). So the beat scan is not the trigger, and neither is sleep: 27 sleeps, 410 min, a longest of 175 min, none froze before 13:29.

- The system was alive up to the watchdog event: mephisto.wav has mtime 17:53:51, the second of the event, and that mtime reached the disk. PID 1 had missed its pets for 59 s while other programs ran. The log's blank bytes are unwritten tails, not a stop time.
- Watchdog enabled 09:24 (file mtime). Before: 2 freezes (10-30 20:39, 10-31 07:02). After: 5 (12:05, 13:35, 17:34, 17:45, 17:53), and none rebooted the board by itself. Time from boot to freeze in the last three: 13, 10 and about 8 min.
- Four of those five (all but 12:05) had my downloads running. 12:05 had a direct Gemma test. No freeze has yet happened with none of my jobs running since the watchdog went on.
- Not a clue: the msm_vidc line beside the pretimeout line is the journal holding the last kernel line until the next one (its kernel time is 126-433 s earlier). The led.err times are the next boot's stale clock.
- nowayout=0: the watchdog can be turned off without a reset.

Next: remove the watchdog, run with none of my jobs, count freezes. The pretimeout_panic commands are withdrawn until then: they would turn each stall into a reboot.

Stale pid files after a hard reset left s2s down with sessions failing every 20 s (17:47): fixed by clearing them on a new boot id in supervisor.sh.
