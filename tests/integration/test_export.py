from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from wakfu_insights.analytics import charts
from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.domain.models import Combat
from wakfu_insights.export import data, static_charts
from wakfu_insights.presentation.themes.theme import Theme
from wakfu_insights.storage.repository import CombatRepository


def test_session_round_trip(tmp_path: Path, demo: Combat) -> None:
    path = tmp_path / "fight.wci.json"
    data.write_session(demo, path, ("tag",), "note")
    session = data.read_session(path)
    assert session.combat == demo
    assert list(session.tags) == ["tag"]
    repo = CombatRepository(tmp_path / "h.db")
    assert repo.save(session.combat)
    assert not repo.save(session.combat)
    repo.close()


@pytest.mark.parametrize("text", ["", "[]", '{"a": 1}', "not json"])
def test_foreign_files_are_rejected(tmp_path: Path, text: str) -> None:
    path = tmp_path / "x.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(data.UnsupportedSession):
        data.read_session(path)


def test_newer_session_version_is_rejected(tmp_path: Path, demo: Combat) -> None:
    path = tmp_path / "x.json"
    data.write_session(demo, path)
    content = json.loads(path.read_text(encoding="utf-8"))
    key = next(k for k in content if "version" in k and isinstance(content[k], int))
    content[key] = 999
    path.write_text(json.dumps(content), encoding="utf-8")
    with pytest.raises(data.UnsupportedSession):
        data.read_session(path)


def test_anonymised_exports_leave_no_names(tmp_path: Path, demo: Combat) -> None:
    names = [e.name for e in demo.entities.values() if e.is_player]
    hidden = data.anonymize(demo)
    data.write_session(hidden, tmp_path / "s.json")
    data.write_events(hidden, tmp_path / "e.json")
    data.write_csv(StatsEngine.replay(hidden), tmp_path / "c.csv")
    for file in ("s.json", "e.json", "c.csv"):
        content = (tmp_path / file).read_text(encoding="utf-8-sig")
        assert not [n for n in names if n in content]
    before, after = StatsEngine.replay(demo), StatsEngine.replay(hidden)
    assert before.total(Metric.DAMAGE) == after.total(Metric.DAMAGE)
    assert names == [e.name for e in demo.entities.values() if e.is_player]


def test_csv_has_one_row_per_character(tmp_path: Path, demo: Combat) -> None:
    engine = StatsEngine.replay(demo)
    data.write_csv(engine, tmp_path / "c.csv")
    text = (tmp_path / "c.csv").read_text(encoding="utf-8-sig")
    rows = list(csv.reader(text.splitlines(), csv.Sniffer().sniff(text.splitlines()[0])))
    assert {m.name for m in engine.members()} <= {row[0] for row in rows}


def test_spreadsheet_formulas_are_neutralised() -> None:
    assert not data._safe("=1+1").startswith("=")


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_images_and_report(tmp_path: Path, demo: Combat, theme: str) -> None:
    engine = StatsEngine.replay(demo)
    look = Theme(theme)
    colors = look.player_colors(demo, {})
    found = charts.combat_charts(engine)
    static_charts.save_chart(found[0], tmp_path / "a.png", look, colors, 100)
    static_charts.save_chart(found[1], tmp_path / "a.svg", look, colors, 100)
    static_charts.write_report(engine, tmp_path / "a.pdf", look, colors, [c.id for c in found])
    assert (tmp_path / "a.png").read_bytes().startswith(b"\x89PNG")
    assert "<svg" in (tmp_path / "a.svg").read_text(encoding="utf-8")
    assert (tmp_path / "a.pdf").read_bytes().startswith(b"%PDF")
