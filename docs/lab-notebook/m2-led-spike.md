# M2 spike: LED state from host to MCU (2026-10-28 ~20:01 CET)

Labels: RPC path **hardware-tested** (board MCU); glyph rendering and "H?" stale display **not yet observed** (owner check pending).

## Facts read from source (arduino-app-cli v0.13.0 1df36867, app-bricks-py release/0.12.0 7b1504fa; clones in pumpkin/upstream/)
- App Python container: compose project network (not host network), extra_hosts `msgpack-rpc-router:host-gateway`,
  bind mounts: app dir -> /app, /dev, /run/udev (ro), /run/user/1000/pipewire-0, /var/run/arduino-router.sock, board LEDs.
  Runs as the arduino user with groups video/audio/render/dialout/fastrpc/dmaheap/gpiod.
- arduino-router (systemd) listens only on the unix socket /var/run/arduino-router.sock (mode 666) and the MCU serial
  /dev/ttySTM0. Host services bound to 127.0.0.1 are NOT reachable from the App container.

## Decision
Host supervisor -> router unix socket -> sketch `pumpkin_led(state, arg, seq)` (msgpack-rpc call). No container in the
path, no ports opened. The sketch shows "H?" itself when seq has not advanced for 3 s (host frozen, supervisor dead,
router dead). If the sketch is not loaded (other App running) the router answers `[2, "method pumpkin_led not available"]`,
which the supervisor reports. The App's Python only keeps the App alive.

## Run
- `arduino-app-cli app start arduino-app/reachy-led` (no other App was running): rc 0, 49.5 s (compile+flash+container).
- `led_client.py IDLE --seconds 6` (500 ms heartbeat): ok 12, fail 0, call median 4.8 ms, max 6.3 ms (client.jsonl).
- Unknown method probe: `[1, 1, [2, 'method no_such_method not available'], None]`.

## Pending
- Owner visual check of each glyph and of "H?" after the heartbeat stops.
- Router restart (sudo) and App stop/start while the host heartbeat runs.
