from __future__ import annotations

import runpy
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "scripts" / "check_translations.py"


def test_catalogs_are_complete() -> None:
    assert runpy.run_path(str(SCRIPT))["problems"]() == []
