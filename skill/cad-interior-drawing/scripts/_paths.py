"""Path helpers shared by the cad-interior-drawing scripts (no machine-specific paths).

Work folder resolution (in order):
  1. explicit --workdir argument of each script
  2. CAD_WORK environment variable
  3. <skill>/work  (the folder next to SKILL.md)
"""
import os
from pathlib import Path


def skill_root() -> Path:
    return Path(__file__).resolve().parent.parent


def default_workdir() -> Path:
    env = os.environ.get("CAD_WORK", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return (skill_root() / "work").resolve()
