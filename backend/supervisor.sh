#!/bin/bash
# The supervisor: everything the character needs, started at boot by the user unit reachy-character.service
# (systemd --user, with lingering, so it runs without a login). By PID files only (run/).
#
#   1. model stack: backend/stack_ctl.sh start (Gemma on the NPU, shim with Piper + language id, s2s);
#      LED LOADING meanwhile, ERROR 1 and a retry if it fails
#   2. robot: waits for its motor bus on USB (1a86:55d3, read from sysfs: no serials) with LED WAIT_ROBOT, then
#      backend/daemon_ctl.sh start (ERROR 2 and a retry if it fails) and waits for the daemon's state "running":
#      with the power button off the USB bus is there but the motors do not answer (state "error"), so this keeps
#      retrying with WAIT_ROBOT. The power button is Reachy's sleep switch.
#   3. conversation: tools/live_talk.py --moves in SESSION_MIN-minute sessions (history dropped between them; the
#      greeting only on the first one and after the robot comes back, no greeting burst after a restart). Exit 3
#      from live_talk (robot off or unplugged): straight back to step 2. Exit 4 (Gemma stopped answering): the model
#      stack restarts (LED LOADING, about 1.5 min), then step 2 with a greeting.
#   Sleep: run/sleep (backend/sleep.sh, or the board's lateral button or Pause: tools/sleep_button.py). live_talk stops, the daemon
#      stop lowers the head and leaves it limp, LED SLEEP, models stay loaded; flag gone: back to step 2, one greeting.
#      Reachy's power button drops the head (owner 2026-10-30): sleep first, then the button is safe.
# Stop (systemctl --user stop reachy-character, or SIGTERM): live_talk, daemon and stack are stopped in that order.
# The LED App (user:reachy-led) is the board's default Arduino App and starts on its own; until it is up the LED
# helper just retries. Logs: metadata only, logs/service/.
#
# usage: supervisor.sh            (foreground, as the service runs it)
# CHARACTER (default pumpkin) picks the folder of characters/ she plays.
set -u
P=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
LOGS=$P/logs/service
SESSION_MIN=${SESSION_MIN:-60}
export CHARACTER=${CHARACTER:-pumpkin}
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1  # models and moves from disk only, once installed
# a character without conversation (the Christmas tree: "engine": "clock" in its stage.json) has its own, simpler supervisor
python3 -c "import json,sys; sys.exit(json.load(open(sys.argv[1])).get('engine') != 'clock')" "$P/characters/$CHARACTER/stage.json" 2>/dev/null &&
    exec "$P/backend/clock_supervisor.sh"
mkdir -p "$LOGS" "$P/run"
LED_PID=""
TALK_PID=""
BUTTON_PID=""
SLEEP_FLAG=$P/run/sleep
MUTE_FLAG=$P/run/mute  # night tests: everything but the sound. Ignored once 9 h old, so she cannot stay silent by mistake
MUTE_MAX_S=32400

log() { echo "$(date -Is) $*" | tee -a "$LOGS/supervisor.log"; }

led() {  # state [arg]: our own LED helper, only while live_talk (which has its own) is not running
    if [ -z "$LED_PID" ] || ! kill -0 "$LED_PID" 2>/dev/null; then
        exec {LED_FD}> >(exec /usr/bin/python3 "$P/led/led_client.py" --stdin --period 1.0 2>>"$LOGS/led.err")
        LED_PID=$!
    fi
    echo "$*" >&"$LED_FD"
}

led_off() {
    [ -n "$LED_PID" ] || return 0
    exec {LED_FD}>&-
    # not EOF alone: the stack and daemon started meanwhile inherit this pipe, so the helper would never see it close
    # and would keep sending its state against live_talk's helper (cauldron between the faces, 2026-10-30)
    kill "$LED_PID" 2>/dev/null
    for _ in $(seq 20); do kill -0 "$LED_PID" 2>/dev/null || break; sleep 0.1; done
    LED_PID=""
}

robot_present() {
    local d
    for d in /sys/bus/usb/devices/*; do
        [ -f "$d/idVendor" ] && [ "$(cat "$d/idVendor"):$(cat "$d/idProduct")" = "1a86:55d3" ] && return 0
    done
    return 1
}

daemon_state() {  # the state only: the daemon's full status holds the robot's hardware id
    curl -s --max-time 2 127.0.0.1:8000/api/daemon/status |
        python3 -c "import json,sys; print(json.load(sys.stdin).get('state'))" 2>/dev/null
}

robot_answers() {  # the daemon is up: are the motors answering?
    local s
    for _ in $(seq 20); do
        s=$(daemon_state)
        [ "$s" = running ] && return 0
        [ "$s" = error ] && return 1
        sleep 1
    done
    return 1
}

robot_asleep() {  # robot off or unplugged: no conversation, WAIT_ROBOT, greet once when it is back
    log "robot not answering (power button off or unplugged)"
    "$P/backend/daemon_ctl.sh" stop >>"$LOGS/supervisor.log" 2>&1
    led WAIT_ROBOT
    greeting=()
    sleep 5 & wait $!
}

restart_models() {
    log "model not answering: restarting the stack"
    led LOADING
    "$P/backend/stack_ctl.sh" stop >>"$LOGS/supervisor.log" 2>&1
    until "$P/backend/stack_ctl.sh" start >>"$LOGS/supervisor.log" 2>&1; do
        log "stack start failed; retry in 30 s"
        led ERROR 1
        sleep 30 & wait $!
        led LOADING
    done
    log "stack up"
    greeting=()
}

nap() {
    log "going to sleep"
    led SLEEP
    "$P/backend/daemon_ctl.sh" stop >>"$LOGS/supervisor.log" 2>&1
    log "asleep"
    while [ -f "$SLEEP_FLAG" ]; do sleep 1 & wait $!; done
    log "waking up"
    led LOADING
    greeting=()
}

stop_all() {
    log "stopping"
    [ -n "$BUTTON_PID" ] && kill "$BUTTON_PID" 2>/dev/null
    if [ -n "$TALK_PID" ] && kill -0 "$TALK_PID" 2>/dev/null; then
        kill "$TALK_PID"
        for _ in $(seq 50); do kill -0 "$TALK_PID" 2>/dev/null || break; sleep 0.2; done
    fi
    "$P/backend/daemon_ctl.sh" stop >>"$LOGS/supervisor.log" 2>&1
    "$P/backend/stack_ctl.sh" stop >>"$LOGS/supervisor.log" 2>&1
    led SLEEP
    sleep 1
    led_off
    exit 0
}
trap stop_all TERM INT

log "start ($CHARACTER, sessions of $SESSION_MIN min)"
# after a hard reset the pid files survive, and boot PIDs repeat: a file naming someone else's process meant "s2s already
# running" while nothing listened (2026-10-31 17:47). A new boot id means none of them is ours.
if [ "$(cat "$P/run/boot_id" 2>/dev/null)" != "$(cat /proc/sys/kernel/random/boot_id)" ]; then
    (cd "$P/run" && rm -f gemma.pid shim.pid s2s.pid daemon.pid npu.pid cpu.pid live_talk.pid)
    (cd "$P/run" && rm -f mute fake fake_look fake_babble)  # a test must never leave her silent after a reset
    cat /proc/sys/kernel/random/boot_id > "$P/run/boot_id"
fi
rm -f "$SLEEP_FLAG"
/usr/bin/python3 "$P/tools/sleep_button.py" "$SLEEP_FLAG" >>"$LOGS/supervisor.log" 2>&1 &
BUTTON_PID=$!
echo "$BUTTON_PID" > "$P/run/sleep_button.pid"
led LOADING
until "$P/backend/stack_ctl.sh" start >>"$LOGS/supervisor.log" 2>&1; do
    log "stack start failed; retry in 30 s"
    led ERROR 1
    sleep 30 & wait $!
    led LOADING
done
log "stack up"
"$P/.venv/bin/python" "$P/tools/app_session.py" > "$P/run/session.json" 2>>"$LOGS/supervisor.log" || {
    log "app_session failed"; led ERROR 3; sleep 60; exit 1; }

greeting=()
while true; do
    [ -f "$SLEEP_FLAG" ] && nap
    if ! robot_present; then
        log "waiting for the robot"
        "$P/backend/daemon_ctl.sh" stop >>"$LOGS/supervisor.log" 2>&1
        led WAIT_ROBOT
        until robot_present; do sleep 2 & wait $!; done
        log "robot plugged in"
        greeting=()
        led LOADING
        sleep 5 & wait $!  # let USB audio and the motor bus settle
    fi
    if ! "$P/backend/daemon_ctl.sh" start >>"$LOGS/supervisor.log" 2>&1; then
        log "daemon start failed; retry in 20 s"
        led ERROR 2
        sleep 20 & wait $!
        continue
    fi
    robot_answers || { robot_asleep; continue; }
    led_off
    t0=$(date +%s)
    mute=()
    [ -f "$MUTE_FLAG" ] && [ $(( t0 - $(stat -c %Y "$MUTE_FLAG") )) -lt "$MUTE_MAX_S" ] && mute=(--mute)
    # the simulated visitor needs the mute: it can never leave her deaf to real people with the sound on
    [ -n "${mute[*]:-}" ] && [ -f "$P/run/fake" ] && mute+=(--fake-visitor)
    "$P/.venv/bin/python" "$P/tools/live_talk.py" "$P/run/session.json" --minutes "$SESSION_MIN" --moves --scale 0.5 \
        "${greeting[@]}" "${mute[@]}" >>"$LOGS/live.jsonl" 2>>"$LOGS/live.err" &
    TALK_PID=$!
    echo "$TALK_PID" > "$P/run/live_talk.pid"
    wait "$TALK_PID"
    code=$?
    TALK_PID=""
    greeting=(--no-greeting)
    log "conversation ended (exit $code after $(( $(date +%s) - t0 )) s)"
    [ -f "$SLEEP_FLAG" ] && continue
    [ "$code" -eq 3 ] && { robot_asleep; continue; }
    [ "$code" -eq 4 ] && { restart_models; continue; }
    if [ "$code" -ne 0 ] || [ $(( $(date +%s) - t0 )) -lt 60 ]; then
        led LOADING
        sleep 10 & wait $!  # no tight restart loop
    fi
done
