"""One compact, costume-safe move tool for the pumpkin profile.

Replaces play_emotion + dance + move_head in the session (their specs add ~1000 prompt tokens per turn, and this
model re-reads the whole prompt on every request). Each move delegates to the upstream tool, so playback,
queueing and head-tracking handoff stay upstream behaviour. Dances are limited to small head moves that should
clear the front mask; confirm each on the robot before Halloween.
Moves are silent (owner, 2026-10-29: moves only with the sound off). Upstream plays emotions as pose-only
EmotionQueueMove items in its own move queue and never calls ReachyMini.play_move(), the only SDK path that plays
a recording's sidecar sound, so the emotions library's Opus files are not played. Keep it that way.
"""

import random
import logging
from typing import Any

from reachy_mini_conversation_app.tools.core_tools import Tool, ToolDependencies
from reachy_mini_conversation_app.tools.dance import Dance
from reachy_mini_conversation_app.tools.play_emotion import PlayEmotion


logger = logging.getLogger(__name__)

EMOTIONS = {
    "happy": "happy",
    "scared": "scared",
    "surprised": "surprised",
    "thinking": "thinking",
    "yes": "yes",
    "no": "no",
    "welcome": "welcoming",
    "goodbye": "goodbye",
}
DANCES = {
    "dance": ("side_to_side_sway", "groovy_sway_and_roll", "head_tilt_roll"),
    "boo": ("neck_recoil",),
}


class PumpkinMove(Tool):
    """Express the reply with a short body move."""

    name = "pumpkin_move"
    description = "Move to show a feeling or dance. Speak first, then move."
    needs_response = False
    parameters_schema = {
        "type": "object",
        "properties": {"move": {"type": "string", "enum": [*EMOTIONS, *DANCES]}},
        "required": ["move"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Play the emotion or dance mapped to ``move``."""
        move = kwargs.get("move")
        logger.info("Tool call: pumpkin_move move=%s", move)
        if move in EMOTIONS:
            return await PlayEmotion()(deps, emotion=EMOTIONS[move])
        if move in DANCES:
            return await Dance()(deps, move=random.choice(DANCES[move]))
        return {"error": f"unknown move {move!r}; use one of {[*EMOTIONS, *DANCES]}"}
