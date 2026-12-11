"""Host -> MCU LED state over the Arduino router socket (msgpack-rpc), no container in the path.

The sketch of arduino-app/reachy-led provides pumpkin_led(state, arg, seq) and shows "H?" by
itself when seq stops advancing, so the heartbeat must keep calling even when the state is unchanged.

CLI (spike/manual use):  python3 led_client.py IDLE [--arg N] [--seconds S] [--period 0.5]
"""

import argparse
import json
import select
import socket
import sys
import time
from pathlib import Path

import msgpack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import character  # noqa: E402

sys.path.insert(0, str(character.DIR))
from glyphs import STATES  # noqa: E402

ROUTER_SOCK = "/var/run/arduino-router.sock"
STATE_BY_NAME = {name: num for num, name in STATES.items()}


class RouterError(Exception):
    pass


class LedClient:
    def __init__(self, path=ROUTER_SOCK, timeout=1.0):
        self.path = path
        self.timeout = timeout
        self.sock = None
        self.unpacker = None
        self.msgid = 0
        self.seq = 0

    def _connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self.path)
        self.sock = s
        self.unpacker = msgpack.Unpacker(raw=False)

    def close(self):
        if self.sock is not None:
            self.sock.close()
        self.sock = None

    def call(self, method, *params):
        if self.sock is None:
            self._connect()
        self.msgid = (self.msgid + 1) & 0x7FFFFFFF
        msgid = self.msgid
        try:
            self.sock.sendall(msgpack.packb([0, msgid, method, list(params)]))
            deadline = time.monotonic() + self.timeout
            while True:
                for msg in self.unpacker:
                    if isinstance(msg, list) and len(msg) == 4 and msg[0] == 1 and msg[1] == msgid:
                        if msg[2] is not None:
                            raise RouterError(str(msg[2]))
                        return msg[3]
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError(method)
                self.sock.settimeout(left)
                data = self.sock.recv(4096)
                if not data:
                    raise ConnectionError("router closed the connection")
                self.unpacker.feed(data)
        except (OSError, TimeoutError):
            self.close()
            raise

    def send_state(self, state, arg=0):
        self.seq = (self.seq + 1) & 0x7FFFFFFF
        return self.call("pumpkin_led", int(state), int(arg), self.seq)


def follow_stdin(period):
    """Show the state named on each stdin line ("STATE [ARG]") at once, repeat it every `period` s as the
    heartbeat, stop at EOF. Lets programs without msgpack (the app venvs) drive the matrix through this one."""
    client = LedClient()
    state, arg, fails = STATE_BY_NAME["IDLE"], 0, 0
    while True:
        ready, _, _ = select.select([sys.stdin], [], [], period)
        if ready:
            line = sys.stdin.readline()
            if not line:
                return 0
            parts = line.split()
            if parts and parts[0] in STATE_BY_NAME and parts[0] != "HOST_STALE":
                state, arg = STATE_BY_NAME[parts[0]], int(parts[1]) if len(parts) > 1 else 0
        try:
            if client.send_state(state, arg) == -1:  # a sketch older than this state: a rejected call is no heartbeat
                fallback = "THINKING" if state == STATE_BY_NAME.get("LOOKING") else "GREETING"
                client.send_state(STATE_BY_NAME.get(fallback, STATE_BY_NAME["IDLE"]), 0)
        except Exception as e:  # noqa: BLE001 - keep following; the sketch shows HOST_STALE meanwhile
            fails += 1
            if fails in (1, 10, 100):
                print(json.dumps({"led_error": type(e).__name__, "fails": fails}), file=sys.stderr, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("state", nargs="?", choices=[n for n in STATE_BY_NAME if n != "HOST_STALE"])
    ap.add_argument("--arg", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--period", type=float, default=0.5)
    ap.add_argument("--stdin", action="store_true", help="follow states written to stdin (see follow_stdin)")
    a = ap.parse_args()
    if a.stdin:
        return follow_stdin(a.period)
    if a.state is None:
        ap.error("state is required unless --stdin")

    client = LedClient()
    t_end = time.monotonic() + a.seconds
    ok = fail = 0
    lat = []
    last_err = None
    while time.monotonic() < t_end:
        t0 = time.monotonic()
        try:
            r = client.send_state(STATE_BY_NAME[a.state], a.arg)
            if r != client.seq:
                raise RouterError(f"unexpected reply {r!r}")
            ok += 1
            lat.append(time.monotonic() - t0)
        except Exception as e:  # noqa: BLE001 - report and keep the heartbeat going
            fail += 1
            last_err = f"{type(e).__name__}: {e}"
        time.sleep(max(0.0, a.period - (time.monotonic() - t0)))
    lat.sort()
    print(json.dumps({
        "wall": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "state": a.state, "arg": a.arg, "ok": ok, "fail": fail,
        "last_error": last_err,
        "call_ms_median": round(1000 * lat[len(lat) // 2], 1) if lat else None,
        "call_ms_max": round(1000 * lat[-1], 1) if lat else None,
    }))
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
