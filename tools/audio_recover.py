"""Check the robot audio board (XMOS, 38fb:1001, fw 2.1.2) and recover it without unplugging the robot.

Failures seen on this board (docs/lab-notebook/m1-audio.md, docs/lab-notebook/m5-robot.md): after USB events the DSP stops answering (silent mic),
or the speaker cannot be opened ("cannot get freq ... err -71", PipeWire "set_hw_params: No such device or
address"); a USB unplug fixed both. A re-enumeration also resets the board master volume PCM,1 to 67 % (-20 dB).

check:   usb present, DSP answers (VERSION, AEC_NUM_MICS), speaker opens (0.3 s of silence through PipeWire, with
         a timeout: a stalled board makes the player hang), master volume at 100 %.
recover: check; set the volume if only it is wrong; otherwise reboot the XMOS (REBOOT control command: the chip
         restarts from flash and re-enumerates, like a replug for the chip; 5.4 s end to end, 2026-10-29). If the
         board ignores it (a stalled control path), reset its USB port instead (USBDEVFS_RESET; the robot udev rule
         gives group dialout access). Then wait for the card and the PipeWire node, set the volume, check again.
         Still unhealthy -> the caller shows "E4 MIC SILENT - UNPLUG ROBOT USB 10 S" on the LED matrix.
Prints one JSON line. Never prints device names or serials (the PipeWire node name contains the serial).

usage: audio_recover.py check|recover [--force-reboot]
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import usb.core

from reachy_mini.media.audio_control_utils import init_respeaker_usb

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("AUDIO_MATCH", "Reachy_Mini_Audio")
from audio_levels import node  # noqa: E402

VID, PID = 0x38FB, 0x1001
CARD = "Audio"


def usb_present():
    return usb.core.find(idVendor=VID, idProduct=PID) is not None


def card_present():
    return f"[{CARD:<15}]" in Path("/proc/asound/cards").read_text()


def dsp_ok():
    dev = init_respeaker_usb()
    if dev is None:
        return False, None
    try:
        version = dev.read_values("VERSION")
        dev.read_values("AEC_NUM_MICS")
        return True, list(version.values) if hasattr(version, "values") else str(version)
    except Exception as e:  # noqa: BLE001 - a stalled DSP fails reads ("Read attempt exceeds 100 times")
        return False, type(e).__name__
    finally:
        dev.close()


def speaker_ok(timeout=4.0):
    try:
        sink = node("alsa_output")
    except SystemExit:
        return False
    p = subprocess.Popen(["gst-launch-1.0", "-q", "audiotestsrc", "wave=silence", "num-buffers=15", "!",
                          "audio/x-raw,rate=48000,channels=2", "!", "pulsesink", f"device={sink}"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        return p.wait(timeout=timeout) == 0
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        return False


def volume():
    out = subprocess.run(["amixer", "-c", CARD, "sget", "PCM,1"], capture_output=True, text=True).stdout
    for tok in out.split():
        if tok.startswith("[") and tok.endswith("%]"):
            return int(tok[1:-2])
    return None


def set_volume():
    subprocess.run(["amixer", "-c", CARD, "sset", "PCM,1", "100%"], capture_output=True, check=False)


def check():
    present = usb_present()
    dsp, version = dsp_ok() if present else (False, None)
    return {"usb": present, "card": card_present(), "dsp": dsp, "fw": version,
            "speaker": speaker_ok() if present else False, "volume_pct": volume() if present else None}


def healthy(state):
    return state["usb"] and state["card"] and state["dsp"] and state["speaker"] and state["volume_pct"] == 100


def reboot_xmos():
    dev = init_respeaker_usb()
    if dev is None:
        return "not found"
    try:
        dev.write("REBOOT", [1])
    except Exception as e:  # noqa: BLE001 - the device may drop off the bus before acknowledging
        return type(e).__name__
    finally:
        try:
            dev.close()
        except Exception:  # noqa: BLE001
            pass
    return "sent"


def reset_port():
    dev = usb.core.find(idVendor=VID, idProduct=PID)
    if dev is None:
        return "not found"
    try:
        dev.reset()
    except usb.core.USBError as e:
        return f"USBError {e.errno}"
    return "done"


def wait_for(predicate, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.5)
    return False


def recover(force):
    t0 = time.monotonic()
    before = check()
    result = {"before": before, "actions": []}
    if not force and healthy(before):
        result["actions"].append("none")
    elif not force and before["usb"] and before["dsp"] and before["speaker"]:
        set_volume()
        result["actions"].append("volume")
    else:
        result["actions"].append(f"reboot:{reboot_xmos()}")
        gone = wait_for(lambda: not usb_present(), 10)
        if not gone:
            result["actions"].append(f"port_reset:{reset_port()}")
        back = wait_for(lambda: usb_present() and card_present(), 20)
        result["actions"].append(f"reenumerated:{back}")

        def node_ready():
            try:
                node("alsa_output")
                return True
            except SystemExit:
                return False

        result["actions"].append(f"pipewire_node:{wait_for(node_ready, 15)}")
        time.sleep(1.0)
        set_volume()
        result["actions"].append("volume")
    result["after"] = check()
    result["healthy"] = healthy(result["after"])
    result["seconds"] = round(time.monotonic() - t0, 1)
    return result


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    out = {"wall": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "cmd": cmd}
    if cmd == "check":
        state = check()
        out.update(state, healthy=healthy(state))
    elif cmd == "recover":
        out.update(recover("--force-reboot" in sys.argv))
    else:
        raise SystemExit(__doc__)
    print(json.dumps(out))
    return 0 if out.get("healthy") else 1


if __name__ == "__main__":
    sys.exit(main())
