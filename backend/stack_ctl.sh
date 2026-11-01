#!/bin/bash
# Start/stop the offline conversation stack by PID files only (run/<name>.pid):
#   gemma  Gemma 4 E4B on the NPU, two HTP sessions, image and audio projector   :8096
#          It hears the visitor's audio itself (backend/s2s.yaml, no STT): 2.55 s from the end of a question to the first
#          audio (docs/lab-notebook/m6-models.md).
#   shim   her voice (Piper) and the chat relay that adds the visitor's language  :8092  (backend/tts_shim.py)
#   s2s    speech-to-speech realtime server                                       :8765  (backend/s2s_ctl.sh)
# usage: stack_ctl.sh start|stop|status|restart-gemma [LOG_DIR] [gemma|shim|s2s]
#        (stop one component; start skips running ones)
set -u
P=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
LOGS=${2:-$P/logs/stack}
PKG=$P/vendor/llama-b11941
G=$P/models/gemma-4-E4B
# Cores 0-3 are the A78C, 4-7 the A55. Piper wants the A78C; the NPU server only drives the HTP, so its threads are on the
# A55 (NPU_MASK=0xF0, same chat speed).
NPU_CPU=(-t "${NPU_THREADS:-4}" --cpu-mask "${NPU_MASK:-0xF0}")
# Reply cap: the persona asks for at most six short sentences, but one story ran 230 tokens, 15 sentences, 63 s of speech.
NPU_LIMIT=(-n "${NPU_N_PREDICT:-180}")
# Against reply loops (one reply 15x in a row, docs/lab-notebook/m5-repeat.md): temperature 0.6 + DRY over the last 400
# tokens, so the recent turns count and the persona at the start of the prompt does not. NPU_REPEAT_OFF=1 disables.
# The GGUF defaults are greedy (temp 0, top_k 1) and speech-to-speech sends no sampler settings: every greeting was identical.
NPU_REPEAT=(--temp 0.6 --dry-multiplier 0.8 --dry-base 1.75 --dry-allowed-length 3 --dry-penalty-last-n 400)
[ -n "${NPU_REPEAT_OFF:-}" ] && NPU_REPEAT=()
# 4.6 GB: over one NPU session's ~3.5 GB window, so two sessions; --swa-full lets the prompt cache reuse the persona across
# turns (3.3 s -> 0.23 s, docs/lab-notebook/m6-models.md)
GEMMA=(-m "$G/gemma-4-E4B-it-Q4_0.gguf" -mm "$G/mmproj-gemma-4-E4B-it-Q8_0.gguf" -np 1 -c 8192 --reasoning off
       --ctx-checkpoints 0 --swa-full --device HTP0:0,HTP0:1 -ngl 999 --cpu-strict 1 --host 127.0.0.1 --port 8096)

alive() { [ -f "$P/run/$1.pid" ] && kill -0 "$(cat "$P/run/$1.pid")" 2>/dev/null; }

wait_port() {  # name port seconds
    for _ in $(seq "$3"); do
        ss -ltn | grep -q ":$2 " && return 0
        alive "$1" || { echo "$1 exited; see $LOGS/$1.log" >&2; return 1; }
        sleep 1
    done
    echo "$1 not listening on $2 after $3 s" >&2; return 1
}

wait_health() {  # name port seconds
    for _ in $(seq "$3"); do
        curl -sf "127.0.0.1:$2/health" >/dev/null && return 0
        alive "$1" || { echo "$1 exited; see $LOGS/$1.log" >&2; return 1; }
        sleep 1
    done
    echo "$1 not healthy on $2 after $3 s" >&2; return 1
}

launch() {  # name command...
    local name=$1; shift
    alive "$name" && { echo "$name already running: $(cat "$P/run/$name.pid")"; return 0; }
    # the log of a frozen Gemma is the only evidence of why
    [ "$name" = gemma ] && [ -s "$LOGS/gemma.log" ] && mv "$LOGS/gemma.log" "$LOGS/gemma.$(date +%m%d-%H%M%S).log"
    nohup "$@" > "$LOGS/$name.log" 2>&1 &
    echo $! > "$P/run/$name.pid"
}

stop_one() {
    alive "$1" || { rm -f "$P/run/$1.pid"; return 0; }
    local pid; pid=$(cat "$P/run/$1.pid")
    kill "$pid"
    # llama-server waits for its open request on the first SIGTERM and exits on the second ("Received second
    # interrupt"); uvicorn waits for open connections. A half-stopped server must not be reused by the next start.
    for i in $(seq 150); do
        kill -0 "$pid" 2>/dev/null || break
        [ "$i" = 100 ] && kill "$pid" 2>/dev/null
        sleep 0.2
    done
    # a frozen server can hold its clients' requests open forever
    if kill -0 "$pid" 2>/dev/null; then
        kill -9 "$pid"; echo "$1 ($pid) killed" >&2
        for _ in $(seq 100); do kill -0 "$pid" 2>/dev/null || break; sleep 0.2; done  # NPU teardown takes seconds
    fi
    kill -0 "$pid" 2>/dev/null && { echo "$1 ($pid) did not stop" >&2; return 1; }
    rm -f "$P/run/$1.pid"; echo "$1 stopped"
}

launch_gemma() {
    launch gemma env LD_LIBRARY_PATH="$PKG/lib:$P/vendor/rpclib" ADSP_LIBRARY_PATH="$PKG/lib" GGML_HEXAGON_DEVICES=HTP0:0,HTP0:1 \
        "$PKG/bin/llama-server" "${GEMMA[@]}" "${NPU_CPU[@]}" "${NPU_LIMIT[@]}" --top-k "${NPU_TOP_K:-20}" "${NPU_REPEAT[@]}"
    wait_health gemma 8096 300
}

restart_gemma() {  # a frozen Gemma alone: the shim (her voice) and speech-to-speech stay up, so she can keep performing
    if alive gemma; then
        local pid; pid=$(cat "$P/run/gemma.pid")
        kill -9 "$pid"
        for _ in $(seq 150); do kill -0 "$pid" 2>/dev/null || break; sleep 0.2; done  # the NPU teardown
        kill -0 "$pid" 2>/dev/null && { echo "gemma ($pid) did not stop" >&2; return 1; }
        rm -f "$P/run/gemma.pid"
    fi
    launch_gemma
}

start() {
    mkdir -p "$LOGS" "$P/run"
    launch_gemma || return 1
    # the shim relays chat to Gemma and adds the visitor's language (Whisper-base; Gemma hears Catalan as Spanish)
    launch shim env HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 "$P/.venv-s2s/bin/python" "$P/backend/tts_shim.py" \
        --engine piper --chat-upstream http://127.0.0.1:8096
    wait_port shim 8092 120 || return 1
    alive s2s || "$P/backend/s2s_ctl.sh" start "$P/backend/s2s.yaml" "$LOGS/s2s.log"
}

case "${1:-}" in
    start) start ;;
    restart-gemma) restart_gemma ;;
    stop)
        case "${3:-all}" in
            all) "$P/backend/s2s_ctl.sh" stop; for n in gemma shim; do stop_one $n; done ;;
            s2s) "$P/backend/s2s_ctl.sh" stop ;;
            *) stop_one "$3" ;;
        esac ;;
    status) for n in gemma shim s2s; do alive $n && echo "$n up $(cat "$P/run/$n.pid")" || echo "$n down"; done ;;
    *) echo "usage: $0 start|stop|status|restart-gemma [LOG_DIR] [gemma|shim|s2s]" >&2; exit 2 ;;
esac
