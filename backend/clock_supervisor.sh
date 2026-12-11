#!/bin/bash
# The supervisor of a character without conversation ("engine": "clock" in its stage.json: the Christmas tree), started
# by backend/supervisor.sh under the same user unit. No model stack: just the robot and tools/carol_clock.py.
#
#   1. robot: waits for its motor bus on USB with LED WAIT_ROBOT, starts the daemon (ERROR 2 and a retry if it fails) and
#      waits for its state "running" (the power button off leaves USB there but the motors silent: WAIT_ROBOT again)
#   2. the clock: tools/carol_clock.py. Exit 3 (robot off or unplugged): back to 1. Exit 0 with run/sleep: nap.
#   Sleep (run/sleep: backend/sleep.sh, the board's lateral button or Pause): the clock rests her and lets go, the
#      daemon stops where she is (daemon_ctl.sh stop-awake: never the SDK's sleep pose, whose antennas would hit the
#      stars), LED SLEEP; flag gone: back to 1.
#   Stop (SIGTERM): the clock rests her, then the daemon stops the same way, LED SLEEP.
# By PID files only (run/). Logs: metadata only, logs/service/.
set -u
P=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
LOGS=$P/logs/service
export CHARACTER=${CHARACTER:-christmas}
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
mkdir -p "$LOGS" "$P/run"
LED_PID=""
CLOCK_PID=""
BUTTON_PID=""
SLEEP_FLAG=$P/run/sleep

log() { echo "$(date -Is) $*" | tee -a "$LOGS/supervisor.log"; }

led() {  # state [arg]: our own LED helper, only while the clock (which has its own) is not running
    if [ -z "$LED_PID" ] || ! kill -0 "$LED_PID" 2>/dev/null; then
        exec {LED_FD}> >(exec /usr/bin/python3 "$P/led/led_client.py" --stdin --period 1.0 2>>"$LOGS/led.err")
        LED_PID=$!
    fi
    echo "$*" >&"$LED_FD"
}

led_off() {
    [ -n "$LED_PID" ] || return 0
    exec {LED_FD}>&-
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

robot_answers() {
    local s
    for _ in $(seq 20); do
        s=$(daemon_state)
        [ "$s" = running ] && return 0
        [ "$s" = error ] && return 1
        sleep 1
    done
    return 1
}

daemon_down() { "$P/backend/daemon_ctl.sh" stop-awake >>"$LOGS/supervisor.log" 2>&1; }

stop_all() {
    log "stopping"
    [ -n "$BUTTON_PID" ] && kill "$BUTTON_PID" 2>/dev/null
    if [ -n "$CLOCK_PID" ] && kill -0 "$CLOCK_PID" 2>/dev/null; then
        kill "$CLOCK_PID"  # it rests her first
        for _ in $(seq 50); do kill -0 "$CLOCK_PID" 2>/dev/null || break; sleep 0.2; done
    fi
    daemon_down
    led SLEEP
    sleep 1
    led_off
    exit 0
}
trap stop_all TERM INT

log "start ($CHARACTER, clock engine)"
if [ "$(cat "$P/run/boot_id" 2>/dev/null)" != "$(cat /proc/sys/kernel/random/boot_id)" ]; then
    (cd "$P/run" && rm -f daemon.pid carol_clock.pid)  # PIDs repeat across boots: none of these is ours now
    cat /proc/sys/kernel/random/boot_id > "$P/run/boot_id"
fi
rm -f "$SLEEP_FLAG"
/usr/bin/python3 "$P/tools/sleep_button.py" "$SLEEP_FLAG" >>"$LOGS/supervisor.log" 2>&1 &
BUTTON_PID=$!
echo "$BUTTON_PID" > "$P/run/sleep_button.pid"
led LOADING
"$P/.venv/bin/python" "$P/tools/get_carols.py" >>"$LOGS/supervisor.log" 2>&1 || log "carol pack check failed (offline?): playing what is on disk"

while true; do
    if [ -f "$SLEEP_FLAG" ]; then
        log "asleep"
        led SLEEP
        while [ -f "$SLEEP_FLAG" ]; do sleep 1 & wait $!; done
        log "waking up"
        led LOADING
    fi
    if ! robot_present; then
        log "waiting for the robot"
        daemon_down
        led WAIT_ROBOT
        until robot_present; do sleep 2 & wait $!; done
        log "robot plugged in"
        led LOADING
        sleep 5 & wait $!
    fi
    if ! "$P/backend/daemon_ctl.sh" start >>"$LOGS/supervisor.log" 2>&1; then
        log "daemon start failed; retry in 20 s"
        led ERROR 2
        sleep 20 & wait $!
        continue
    fi
    if ! robot_answers; then
        log "robot not answering (power button off or unplugged)"
        daemon_down
        led WAIT_ROBOT
        sleep 5 & wait $!
        continue
    fi
    led_off
    t0=$(date +%s)
    "$P/.venv/bin/python" "$P/tools/carol_clock.py" >>"$LOGS/clock.jsonl" 2>>"$LOGS/clock.err" &
    CLOCK_PID=$!
    echo "$CLOCK_PID" > "$P/run/carol_clock.pid"
    wait "$CLOCK_PID"
    code=$?
    CLOCK_PID=""
    log "clock ended (exit $code after $(( $(date +%s) - t0 )) s)"
    if [ -f "$SLEEP_FLAG" ] || [ "$code" -eq 3 ]; then
        daemon_down
        continue
    fi
    if [ "$code" -ne 0 ] || [ $(( $(date +%s) - t0 )) -lt 60 ]; then
        led ERROR 0
        sleep 20 & wait $!  # no tight restart loop
    fi
done
