#!/bin/bash
# Start/stop the Reachy Mini daemon (SDK 1.12.0, .venv) offline, by PID files only.
# The launcher starts the real daemon as a child process: killing the launcher leaves the daemon running (seen
# 2026-10-29, docs/lab-notebook/m5-robot.md). So the PID file holds the process listening on :8000, found after start.
# Offline: no telemetry (env + ~/.config/reachy_mini/daemon_config.json), no TURN, no dataset checks, no wake-up
# move on start. On stop the daemon moves the head to its sleep pose (SDK default).
# usage: daemon_ctl.sh start|stop|status [LOG_DIR]
set -u
P=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
PIDF=$P/run/daemon.pid
LOGS=${2:-$P/logs/daemon}

alive() { [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; }
listener() { ss -ltnpH "sport = :8000" 2>/dev/null | sed -nE 's/.*pid=([0-9]+).*/\1/p' | head -1; }

start() {
    alive && { echo "daemon already running: $(cat "$PIDF")"; return 0; }
    [ -n "$(listener)" ] && { echo "port 8000 is used by pid $(listener), not ours: stop it first" >&2; return 1; }
    mkdir -p "$LOGS"
    cd "$P" || return 1
    REACHY_MINI_TELEMETRY=0 DO_NOT_TRACK=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_OFFLINE=1 \
        nohup "$P/.venv/bin/reachy-mini-daemon" --headless --no-wake-up-on-start --dataset-update-interval 0 \
        --no-preload-datasets --log-file "$LOGS/daemon.log" > "$LOGS/daemon.out" 2>&1 &
    for _ in $(seq 60); do
        pid=$(listener)
        if [ -n "$pid" ] && curl -sf 127.0.0.1:8000/api/daemon/status >/dev/null; then
            echo "$pid" > "$PIDF"
            echo "daemon $pid ready"
            return 0
        fi
        sleep 1
    done
    echo "daemon not ready after 60 s; see $LOGS/daemon.log" >&2
    return 1
}

stop() {
    alive || { rm -f "$PIDF"; echo "daemon not running"; return 0; }
    pid=$(cat "$PIDF")
    kill "$pid"
    for i in $(seq 30); do
        kill -0 "$pid" 2>/dev/null || break
        [ "$i" = 20 ] && kill "$pid" 2>/dev/null
        sleep 1
    done
    # with the motors unpowered it may never finish its move to the sleep pose (nothing to protect then)
    kill -0 "$pid" 2>/dev/null && { kill -9 "$pid"; sleep 1; echo "daemon $pid killed" >&2; }
    kill -0 "$pid" 2>/dev/null && { echo "daemon $pid did not stop" >&2; return 1; }
    rm -f "$PIDF"
    echo "daemon stopped"
}

status() {
    alive || { echo "daemon down"; return 0; }
    # summary only: the full status includes the robot's hardware id
    curl -s 127.0.0.1:8000/api/daemon/status | python3 -c "import json,sys; d=json.load(sys.stdin); b=d.get('backend_status') or {}; print('daemon', d.get('state'), 'motors', b.get('motor_control_mode'), 'error', d.get('error') or b.get('error'))"
}

case "${1:-}" in
    start) start ;;
    stop) stop ;;
    status) status ;;
    *) echo "usage: $0 start|stop|status [LOG_DIR]" >&2; exit 2 ;;
esac
