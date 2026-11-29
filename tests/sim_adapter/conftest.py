"""pytest only adds tests/sim_adapter to sys.path, so add the project root."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
