#!/bin/bash
# Everything except the system packages, as the normal user, idempotent. About 2 GB of Python and 5.6 GB of models.
# usage: install/setup.sh           CHARACTER=pumpkin by default
# WHEELHOUSE=DIR installs from local wheels (no hashes, no network); ASSET_CACHE=DIR see install/fetch_assets.py
set -eu
P=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
cd "$P"
export CHARACTER=${CHARACTER:-pumpkin}
PY=python3.12
step() { printf '\n== %s\n' "$*"; }

step "Pinned upstream sources (run from source, unmodified)"
clone() {  # folder url revision
    local src=$2
    [ -n "${UPSTREAM_BASE:-}" ] && src=$UPSTREAM_BASE/$1
    [ -d "upstream/$1/.git" ] || git clone -q "$src" "upstream/$1"
    git -C "upstream/$1" -c advice.detachedHead=false checkout -q "$3"
    echo "$1 $(git -C "upstream/$1" rev-parse --short HEAD)"
}
mkdir -p upstream run logs
clone conversation_app https://github.com/pollen-robotics/reachy_mini_conversation_app.git b731ea1fd6ce53232f1b13609331271358e10bd9
clone speech_to_speech https://github.com/huggingface/speech-to-speech.git bf39b6c38231f2961406d8c2e91c40e174dc5cbd

venv() {  # folder lock source-to-link
    [ -x "$1/bin/python" ] || $PY -m venv "$1"
    if [ -n "${WHEELHOUSE:-}" ]; then
        sed -E 's/ --hash=[^ ]+//; /^#/d' "$2" > "run/$(basename "$2").plain"
        "$1/bin/pip" install -q --no-index --no-deps --find-links "$WHEELHOUSE" --find-links "$WHEELHOUSE/built" \
            --find-links "$WHEELHOUSE/s2s" -r "run/$(basename "$2").plain"
    else
        "$1/bin/pip" install -q --require-hashes --no-deps --extra-index-url https://download.pytorch.org/whl/cpu -r "$2"
    fi
    echo "$P/$3" > "$1/lib/python3.12/site-packages/reachy-ventunoq-upstream.pth"
}
step "Robot and app environment (.venv)"
venv .venv install/requirements-app.lock upstream/conversation_app/src
step "Speech environment (.venv-s2s), torch included: a few minutes"
venv .venv-s2s install/requirements-speech.lock upstream/speech_to_speech/src

step "Models, voices, NPU llama.cpp"
python3 install/fetch_assets.py

step "Small offline caches: Silero VAD, NLTK, Pollen's recorded moves"
SILERO=7e30209a3e901f9842f81b225f3e93d8199902b1
HUB=${TORCH_HOME:-$HOME/.cache/torch}/hub
if [ ! -f "$HUB/snakers4_silero-vad_master/hubconf.py" ]; then
    mkdir -p "$HUB" && touch "$HUB/trusted_list"
    curl -fsSL "https://github.com/snakers4/silero-vad/archive/$SILERO.tar.gz" | tar xz -C "$HUB"
    mv "$HUB/silero-vad-$SILERO" "$HUB/snakers4_silero-vad_master"
fi
[ "$(sha256sum "$HUB/snakers4_silero-vad_master/src/silero_vad/data/silero_vad.jit" | cut -d' ' -f1)" = \
  e1122837f4154c511485fe0b9c64455f7b929c96fbb8d79fbdb336383ebd3720 ] || { echo "silero model hash differs"; exit 1; }
.venv-s2s/bin/python -m nltk.downloader -q punkt_tab averaged_perceptron_tagger_eng
.venv/bin/python - <<'PY'
import logging
from pathlib import Path
from huggingface_hub import constants, snapshot_download
from reachy_mini_conversation_app.audio.local_vad import SileroVAD
SileroVAD()  # fetches its model once, checked against the app's own sha256
for name, rev in (("pollen-robotics/reachy-mini-emotions-library", "873ae49f0b89114b7e535eff0c1f7560d21d9357"),
                  ("pollen-robotics/reachy-mini-dances-library", "3564295e72d41c1271f46bf5540a3fcad9d5f669")):
    snapshot_download(name, repo_type="dataset", revision=rev)
    # the SDK asks for "main" offline: point that ref at the pinned commit
    refs = Path(constants.HF_HUB_CACHE) / f"datasets--{name.replace('/', '--')}" / "refs"
    refs.mkdir(exist_ok=True)
    (refs / "main").write_text(rev)
print("recorded moves pinned")
PY

step "Songs: the recordings, then her clips"
.venv/bin/python tools/get_songs.py

step "Daemon settings and the service"
CONF=$HOME/.config/reachy_mini/daemon_config.json
[ -f "$CONF" ] || { mkdir -p "$(dirname "$CONF")"; echo '{"telemetry_enabled": false, "turn_enabled": false}' > "$CONF"; }
UNITS=${UNIT_DIR:-$HOME/.config/systemd/user}
mkdir -p "$UNITS"
sed "s#@ROOT@#$P#; s#@CHARACTER@#$CHARACTER#" install/reachy-character.service > "$UNITS/reachy-character.service"
[ -n "${UNIT_DIR:-}" ] || systemctl --user daemon-reload
python3 "characters/$CHARACTER/glyphs.py"

cat <<DONE

All set. Three steps are yours, because they change what the board runs:

  cp -r arduino-app/reachy-led ~/ArduinoApps/
  arduino-app-cli app start ~/ArduinoApps/reachy-led                # flash the LED sketch
  arduino-app-cli properties set default ~/ArduinoApps/reachy-led   # and keep it at boot
  systemctl --user enable --now reachy-character                    # she starts now and at every boot

Follow her with:  tail -f logs/service/supervisor.log
DONE
