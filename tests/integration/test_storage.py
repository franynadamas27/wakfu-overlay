from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.application.settings import Settings, SettingsStore
from wakfu_insights.domain.models import Combat
from wakfu_insights.ingestion.source import import_log
from wakfu_insights.simulation.generator import BOSS, XELOR, YOPUKA, demo_combat
from wakfu_insights.storage.repository import CombatRepository, HistoryFilter


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[CombatRepository]:
    repository = CombatRepository(tmp_path / "history.db")
    yield repository
    repository.close()


def test_round_trip_survives_restart(tmp_path: Path, demo: Combat) -> None:
    path = tmp_path / "history.db"
    first = CombatRepository(path)
    assert first.save(demo)
    assert not first.save(demo)
    first.close()
    second = CombatRepository(path)
    loaded = second.load(demo.id)
    second.close()
    assert loaded.model_dump(exclude={"entities"}) == demo.model_dump(exclude={"entities"})
    assert loaded.entities == demo.entities


def test_statistics_are_rebuilt_identically(repo: CombatRepository, real_log: Path) -> None:
    (combat,) = import_log(real_log)
    repo.save(combat)
    before = StatsEngine.replay(combat)
    after = StatsEngine.replay(repo.load(combat.id))
    for metric in Metric:
        assert before.ranking(metric) == after.ranking(metric)


def test_reimport_does_not_duplicate(repo: CombatRepository, real_log: Path) -> None:
    for _ in range(2):
        for combat in import_log(real_log):
            repo.save(combat)
    assert len(repo.list()) == 1


def test_filters(repo: CombatRepository, demo: Combat, real_log: Path) -> None:
    repo.save(demo, tags=["nivel 125"])
    repo.save(import_log(real_log)[0])

    def ids(**kwargs: object) -> list[str]:
        return [s.id for s in repo.list(HistoryFilter(**kwargs))]  # type: ignore[arg-type]

    assert len(ids()) == 2
    assert ids(text="coloso") == [demo.id]
    assert ids(character=XELOR) == [demo.id]
    assert ids(tag="nivel 125") == [demo.id]
    assert demo.id not in ids(include_simulated=False)
    assert ids(since=datetime(2027, 1, 1)) == []
    assert ids(max_duration=1) == []
    assert ids(favorites=True) == []


def test_annotations_and_delete(repo: CombatRepository, demo: Combat) -> None:
    repo.save(demo)
    repo.annotate(demo.id, favorite=True, tags=["b", "a", " a "], notes="hola")
    (summary,) = repo.list()
    assert (summary.favorite, summary.tags, summary.notes) == (True, ("a", "b"), "hola")
    assert summary.enemies[0] == BOSS
    repo.delete(demo.id)
    assert repo.list() == [] and repo.characters() == []


def test_retention_spares_favorites(repo: CombatRepository) -> None:
    old, kept, recent = (demo_combat(s, datetime(2026, 1, s)) for s in (1, 2, 28))
    for combat in (old, kept, recent):
        repo.save(combat)
    repo.annotate(kept.id, favorite=True)
    assert repo.apply_retention(0) == 0
    assert repo.apply_retention(10, now=datetime(2026, 1, 30)) == 1
    assert {s.id for s in repo.list()} == {kept.id, recent.id}


def test_history_of_character(repo: CombatRepository) -> None:
    for day in (2, 1):
        repo.save(demo_combat(day, datetime(2026, 1, day)))
    assert repo.history_of(YOPUKA) == []
    points = repo.history_of(YOPUKA, include_simulated=True)
    assert [p.started_at.day for p in points] == [1, 2]
    assert points[1].started_at - points[0].started_at >= timedelta(hours=23)
    assert points[0].damage_per_turn > 0
    assert sum(d for _, d in points[0].spells.values()) == pytest.approx(points[0].damage)


def test_settings_survive_and_recover_from_corruption(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert store.load() == Settings()
    store.save(Settings(language="en", overlay_opacity=0.5))
    assert store.load().overlay_opacity == 0.5
    store.path.write_text("{broken")
    assert store.load() == Settings()
    assert (tmp_path / "settings.invalid.json").exists()


def test_head_constant_matches_the_migrations() -> None:
    from alembic.script import ScriptDirectory

    from wakfu_insights.application.settings import resource_dir
    from wakfu_insights.storage.repository import HEAD

    scripts = ScriptDirectory(str(resource_dir() / "storage" / "migrations"))
    assert scripts.get_current_head() == HEAD


def test_example_settings_are_valid() -> None:
    path = Path(__file__).parents[2] / "settings.example.json"
    known = set(Settings.model_fields)
    assert set(json.loads(path.read_text(encoding="utf-8"))) <= known
    assert len(Settings.model_validate_json(path.read_text(encoding="utf-8")).panels) == 2
