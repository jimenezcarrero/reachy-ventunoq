"""Sleep button: a key press toggles the sleep flag run/sleep (backend/supervisor.sh, tools/live_talk.py).

Reachy's own power button cuts the motors at once and the head falls (owner 2026-10-30), and nothing can react before
the power is gone, so the head has to go down first. Two buttons, no sudo (groups gpiod and input):
  the board's user button (the lateral one, next to the Grove port): GPIO_79 of the MPU in the VENTUNO Q user manual,
  line 79 of the main GPIO chip, no input device, read with gpiomon. It idles high, so a press is a falling edge; the
  pull is left as it is. (Not the device tree's "Sleep Button", line 69: pressing the user button did nothing there.)
  Pause on a USB keyboard (hot-plug is fine). Every keyboard key reaches this process; only Pause is looked at, and
  nothing about the others is kept or logged.
The board's shutdown button is left alone: it never reaches Linux as a key (no pmic_pwrkey event when pressed).
Logs the device name of each press (metadata), to stdout.

usage: sleep_button.py FLAG_FILE
"""

import ctypes
import os
import select
import signal
import struct
import subprocess
import sys
import time
from pathlib import Path

EVENT = struct.Struct("qqHHi")  # struct input_event on aarch64: time, type, code, value
EV_KEY = 1
KEY_A, KEY_PAUSE = 30, 119
GPIO_CHIP, GPIO_LINE = "f100000.pinctrl", "79"
RESCAN_S = 5.0
DEBOUNCE_S = 2.0
PR_SET_PDEATHSIG = 1


def log(text):
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {text}", flush=True)


def is_keyboard(sysfs):
    bits = 0
    for word in (sysfs / "device/capabilities/key").read_text().split():
        bits = (bits << 64) | int(word, 16)
    return bool(bits >> KEY_PAUSE & 1 and bits >> KEY_A & 1)  # a real keyboard, not the robot's audio HID


def rescan(keyboards):
    """Opens keyboards that appeared since the last scan. keyboards: event name -> fd."""
    for sysfs in Path("/sys/class/input").glob("event*"):
        try:
            if sysfs.name not in keyboards and is_keyboard(sysfs):
                keyboards[sysfs.name] = os.open(f"/dev/input/{sysfs.name}", os.O_RDONLY | os.O_NONBLOCK)
                log("sleep button: listening on the keyboard's Pause key")
        except OSError as e:
            log(f"sleep button: cannot open {sysfs.name}: {type(e).__name__}")


def die_with_parent():  # a gpiomon left behind would keep the line busy for the next start
    ctypes.CDLL(None).prctl(PR_SET_PDEATHSIG, signal.SIGTERM)


def start_gpio():
    """gpiomon on the lateral button: one line of output per press."""
    chips = subprocess.run(["gpiodetect"], capture_output=True, text=True).stdout.splitlines()
    chip = next((c.split()[0] for c in chips if f"[{GPIO_CHIP}]" in c), None)
    if chip is None:
        log("sleep button: GPIO chip not found")
        return None
    log("sleep button: listening on the lateral button")
    # stdbuf: gpiomon block-buffers a pipe, so presses stayed inside it (only its exit flushed them)
    return subprocess.Popen(["stdbuf", "-oL", "gpiomon", "--falling-edge", "--format=%o", chip, GPIO_LINE],
                            stdout=subprocess.PIPE, preexec_fn=die_with_parent)


def main():
    flag = Path(sys.argv[1])
    keyboards, gpio = {}, None
    last_press = 0.0

    def press(device):
        nonlocal last_press
        now = time.monotonic()
        if now - last_press <= DEBOUNCE_S:
            return
        last_press = now
        if flag.exists():
            flag.unlink(missing_ok=True)
            log(f"sleep button: {device} pressed, waking up")
        else:
            flag.touch()
            log(f"sleep button: {device} pressed, going to sleep")

    while True:
        rescan(keyboards)
        if gpio is None:
            gpio = start_gpio()
        fds = list(keyboards.values()) + ([gpio.stdout.fileno()] if gpio else [])
        ready = select.select(fds, [], [], RESCAN_S)[0]
        if gpio and gpio.stdout.fileno() in ready:
            if os.read(gpio.stdout.fileno(), 256):
                press("lateral button")
            else:
                log("sleep button: gpiomon ended")
                gpio.wait()
                gpio = None
        for name, fd in list(keyboards.items()):
            if fd not in ready:
                continue
            try:
                data = os.read(fd, EVENT.size * 64)
            except OSError:  # unplugged
                os.close(fd)
                del keyboards[name]
                log("sleep button: keyboard gone")
                continue
            for _, _, kind, code, value in EVENT.iter_unpack(data):
                if kind == EV_KEY and code == KEY_PAUSE and value == 1:
                    press("Pause key")


if __name__ == "__main__":
    main()
