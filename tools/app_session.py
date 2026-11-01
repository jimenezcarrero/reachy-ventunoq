"""Print the realtime session the official app would send for a profile: instructions, tools, greeting prompt.

Uses the app's own functions (prompts.get_session_instructions, core_tools.initialize_tools/get_tool_specs,
huggingface_realtime.to_realtime_tools_config) with the same environment the service will use, so tests feed the
backend exactly what the app sends. Prints one JSON object; with --stats also the character counts.

usage: app_session.py [--profile NAME] [--profiles-dir DIR] [--tools-dir DIR] [--stats]
"""

import argparse
import json
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import character  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--profile", default=character.NAME)
    p.add_argument("--profiles-dir", default=str(character.ROOT / "characters"))
    p.add_argument("--tools-dir", default=str(character.DIR / "tools"))
    p.add_argument("--stats", action="store_true")
    a = p.parse_args()
    os.environ.update({
        "REACHY_MINI_EXTERNAL_PROFILES_DIRECTORY": a.profiles_dir,
        "REACHY_MINI_EXTERNAL_TOOLS_DIRECTORY": a.tools_dir,
        "REACHY_MINI_CUSTOM_PROFILE": a.profile,
        "REACHY_MINI_MEMORY_ENABLED": "false",
        "HF_HUB_OFFLINE": "1",
    })
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)

    from reachy_mini_conversation_app.huggingface_realtime import to_realtime_tools_config
    from reachy_mini_conversation_app.prompts import get_session_greeting_prompt, get_session_instructions
    from reachy_mini_conversation_app.tools import core_tools

    core_tools.initialize_tools(None, force=True)
    specs = core_tools.get_tool_specs()
    session = {"profile": a.profile, "instructions": get_session_instructions(None),
               "tools": to_realtime_tools_config(specs), "greeting": get_session_greeting_prompt()}
    if a.stats:
        session["stats"] = {"instructions_chars": len(session["instructions"]),
                            "tools_chars": len(json.dumps(session["tools"], ensure_ascii=False)),
                            "tool_names": [s["name"] for s in specs]}
    print(json.dumps(session, ensure_ascii=False, default=dict))


if __name__ == "__main__":
    main()
