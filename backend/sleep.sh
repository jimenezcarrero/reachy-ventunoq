#!/bin/bash
# Put Calabacita to sleep without dropping her head, or wake her up. Same switch as the Pause key
# (tools/sleep_button.py): the flag file run/sleep, read by supervisor.sh and live_talk.py. Asleep: silent, head down
# and limp, matrix on the sleep face, models still loaded, so the robot's power button is safe and waking is quick.
# A restart of the service wakes her (the flag is cleared on start).
# usage: sleep.sh sleep|wake|status
set -u
P=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
FLAG=$P/run/sleep
case "${1:-}" in
    sleep) touch "$FLAG" ;;
    wake) rm -f "$FLAG" ;;
    status) [ -f "$FLAG" ] && echo asleep || echo awake ;;
    *) echo "usage: $0 sleep|wake|status" >&2; exit 2 ;;
esac
