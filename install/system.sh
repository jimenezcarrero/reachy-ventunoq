#!/bin/bash
# The system part, once, as root: sudo install/system.sh
# What each line is for is in the README. Nothing else in this repo needs sudo. To undo: remove the rule file and the packages.
set -eu
TARGET_USER=${SUDO_USER:-$USER}
apt-get update
# GStreamer bindings for the daemon, headers to build PyGObject, gpiomon for the sleep button, msgpack for the LED client
apt-get install -y --no-install-recommends gir1.2-gst-plugins-base-1.0 libgirepository1.0-dev libcairo2-dev pkg-config \
    gstreamer1.0-tools gpiod python3-msgpack python3-venv dfu-util git curl
# the robot's motor bus and audio board for group dialout
install -m 644 "$(dirname "$(readlink -f "$0")")/99-reachy-mini.rules" /etc/udev/rules.d/99-reachy-mini.rules
udevadm control --reload-rules && udevadm trigger
usermod -aG dialout,gpiod,input,audio,video,fastrpc "$TARGET_USER"
# so the service starts at boot with nobody logged in
loginctl enable-linger "$TARGET_USER"
echo "Done. Log out and back in for the groups to apply, then run install/setup.sh without sudo."
