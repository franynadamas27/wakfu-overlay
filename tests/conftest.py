from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wakfu_insights.domain.models import Combat
from wakfu_insights.simulation.generator import demo_combat

FIXTURES = Path(__file__).parent / "fixtures"
REAL_FIGHT = FIXTURES / "real_anonymized" / "es_fight.log"


@pytest.fixture
def demo() -> Combat:
    return demo_combat(start=datetime(2026, 1, 1, 20, 0, 0))


@pytest.fixture
def real_log() -> Path:
    return REAL_FIGHT
