"""Read-only dump of the Reachy Mini audio board (XMOS, 38fb:1001) control parameters, as JSON.

Uses the pinned SDK's ReSpeaker.read_values. Never writes. Skips build-host strings and the multi-step
SPECIAL_CMD_* / filter tables (they need an offset write first).

usage: xmos_read.py [NAME ...]
"""

import json
import sys

from reachy_mini.media.audio_control_utils import PARAMETERS, init_respeaker_usb

SKIP_PREFIX = ("SPECIAL_CMD_", "BLD_HOST", "TEST_")


def main():
    names = sys.argv[1:] or [n for n, p in PARAMETERS.items() if p[3] in ("ro", "rw") and not n.startswith(SKIP_PREFIX)]
    dev = init_respeaker_usb()
    if dev is None:
        print(json.dumps({"error": "audio board not found"}))
        return 1
    out = {}
    try:
        for n in names:
            try:
                v = dev.read_values(n) if PARAMETERS[n][4] != "char" else dev.read(n)
                if isinstance(v, (bytes, bytearray, list, tuple)) and PARAMETERS[n][4] == "char":
                    v = bytes(int(b) for b in v).split(b"\0")[0].decode(errors="replace")
                elif isinstance(v, tuple):
                    v = [round(x, 4) if isinstance(x, float) else x for x in v]
                out[n] = v
            except Exception as e:  # noqa: BLE001 - report and keep going
                out[n] = f"ERR {type(e).__name__}: {e}"
    finally:
        dev.close()
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
