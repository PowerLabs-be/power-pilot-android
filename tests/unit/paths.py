"""Make the scripts importable. Every test imports this first."""

from pathlib import Path
import sys

ROOT = Path(__file__).parent.parent.parent
sys.path[:0] = [str(ROOT / folder) for folder in ("", "transform", "images")]
