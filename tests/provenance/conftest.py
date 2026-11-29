"""pytest only adds tests/provenance to sys.path, so add the project root for `contracts`/`provenance`."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest

from helpers import write_trust


@pytest.fixture
def trust_path(tmp_path: Path) -> Path:
    return write_trust(tmp_path / "trust.yaml")
