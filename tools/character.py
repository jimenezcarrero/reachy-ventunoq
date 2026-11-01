"""Which character this board plays: CHARACTER, default pumpkin, names a folder of characters/.
Everything she says, sings and shows is in that folder; the engine around it is the same for all of them.
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = os.environ.get("CHARACTER", "pumpkin")
DIR = ROOT / "characters" / NAME
