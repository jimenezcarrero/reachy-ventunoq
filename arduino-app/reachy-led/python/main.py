# The host supervisor drives the LED matrix directly through the router socket
# (led/led_client.py); this container only keeps the App alive.
import time

from arduino.app_utils import App

print("reachy-led: sketch shows host state; stale detection runs on the MCU")


def loop():
    time.sleep(60)


App.run(user_loop=loop)
