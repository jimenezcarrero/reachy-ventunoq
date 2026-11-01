#!/bin/bash
# Start/stop the speech-to-speech realtime server (ws://127.0.0.1:8765/v1/realtime) by PID file only.
# usage: s2s_ctl.sh start|stop|restart [CONFIG] [LOG]
set -u
P=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
PIDF=$P/run/s2s.pid
CFG=${2:-$P/backend/s2s.yaml}
LOG=${3:-$P/logs/stack/s2s.log}

stop() {
    [ -f "$PIDF" ] || return 0
    pid=$(cat "$PIDF")
    if kill -0 "$pid" 2>/dev/null; then
        kill "$pid"
        for i in $(seq 150); do  # a second SIGTERM after 20 s, as in stack_ctl.sh stop_one
            kill -0 "$pid" 2>/dev/null || break
            [ "$i" = 100 ] && kill "$pid" 2>/dev/null
            sleep 0.2
        done
        kill -0 "$pid" 2>/dev/null && { echo "s2s $pid did not stop" >&2; return 1; }
    fi
    rm -f "$PIDF"
    echo "s2s stopped"
}

start() {
    [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null && { echo "s2s already running: $(cat "$PIDF")" >&2; return 1; }
    cd "$P" || return 1
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 nohup taskset -c 4-7 "$P/.venv-s2s/bin/python" -c \
        "import sys; sys.argv=['speech-to-speech','serve','-f','$CFG']; from speech_to_speech.cli import main; main()" \
        > "$LOG" 2>&1 &
    echo $! > "$PIDF"
    for i in $(seq 90); do
        ss -ltn | grep -q ":8765 " && { echo "s2s $(cat "$PIDF") listening after $((i * 2)) s"; return 0; }
        kill -0 "$(cat "$PIDF")" 2>/dev/null || { echo "s2s exited; see $LOG" >&2; rm -f "$PIDF"; return 1; }
        sleep 2
    done
    echo "s2s not listening after 180 s" >&2; return 1
}

case "${1:-}" in
    start) start ;;
    stop) stop ;;
    restart) stop && start ;;
    *) echo "usage: $0 start|stop|restart [CONFIG] [LOG]" >&2; exit 2 ;;
esac
