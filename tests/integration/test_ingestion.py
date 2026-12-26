from __future__ import annotations

import os
from pathlib import Path

from tests.helpers import chat, end, roster
from wakfu_insights.analytics.engine import Metric, StatsEngine
from wakfu_insights.domain.models import Combat, Outcome
from wakfu_insights.ingestion.discovery import resolve, steam_libraries
from wakfu_insights.ingestion.source import LogSource, SourceState, import_log
from wakfu_insights.ingestion.tailer import LogTailer
from wakfu_insights.platform.shared_open import open_shared


def append(path: Path, data: str | bytes) -> None:
    with path.open("ab") as handle:
        handle.write(data.encode() if isinstance(data, str) else data)


def test_only_new_complete_lines(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    append(log, "old\n")
    tailer = LogTailer(log)
    assert tailer.poll() == []
    append(log, "uno\ndo")
    assert tailer.poll() == ["uno"]
    append(log, "s\r\n")
    assert tailer.poll() == ["dos"]
    assert tailer.poll() == []


def test_multibyte_character_split_between_polls(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    log.touch()
    tailer = LogTailer(log)
    data = "año\n".encode()
    append(log, data[:2])
    assert tailer.poll() == []
    append(log, data[2:])
    assert tailer.poll() == ["año"]


def test_legacy_encoding(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    log.touch()
    tailer = LogTailer(log)
    append(log, "Información\n".encode("cp1252"))
    assert tailer.poll() == ["Información"]


def test_rotation_loses_nothing(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    append(log, "a\n")
    tailer = LogTailer(log, from_end=False)
    assert tailer.poll() == ["a"]
    append(log, "b\n")
    log.rename(tmp_path / "x.log.1")
    append(log, "c\n")
    (tmp_path / "x.log.1").rename(tmp_path / "x.log.2")
    log.rename(tmp_path / "x.log.1")
    append(log, "d\n")
    assert tailer.poll() == ["b", "c", "d"]


def test_truncation_restarts(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    append(log, "a long first line\n")
    tailer = LogTailer(log)
    log.write_bytes(b"new\n")
    assert tailer.poll() == ["new"]


def test_resume_from_saved_position(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    append(log, "a\nb")
    first = LogTailer(log, from_end=False)
    assert first.poll() == ["a"]
    append(log, "b\nc\n")
    assert LogTailer(log, first.position).poll() == ["bb", "c"]


def test_reader_does_not_block_rotation(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    append(log, "a\n")
    with open_shared(log) as handle:
        os.rename(log, tmp_path / "x.log.1")
        assert handle.read() == b"a\n"


def test_live_source_states(tmp_path: Path) -> None:
    log = tmp_path / "wakfu.log"
    done: list[Combat] = []
    source = LogSource(log, on_finished=done.append)
    source.poll()
    assert source.state is SourceState.NOT_FOUND
    append(log, "\n".join(roster()) + "\n")
    source.poll()
    append(log, chat("20:00:05", "Yop lanza el hechizo Espada.") + "\n")
    source.poll()
    assert source.state is SourceState.RECEIVING
    append(log, chat("20:00:06", "Boss: -10 PdV (fuego)") + "\n")
    append(log, end("20:00:07") + "\n")
    source.poll()
    assert source.state is SourceState.WAITING
    assert len(done) == 1
    assert done[0].warnings == []  # the roster read before the first chat line is not lost


def test_unknown_format_is_reported(tmp_path: Path) -> None:
    log = tmp_path / "wakfu.log"
    append(log, "[Combat] Ana casts Needle\n" * 500)
    source = LogSource(log, from_end=False)
    source.poll()
    assert source.state is SourceState.UNKNOWN_FORMAT


def test_real_anonymized_fight(real_log: Path) -> None:
    (combat,) = import_log(real_log)
    engine = StatsEngine.replay(combat)
    assert combat.outcome is Outcome.VICTORY
    assert combat.warnings == []
    assert combat.rounds == 3
    classes = {e.name: e.class_name for e in engine.members()}
    assert classes == {
        "Jugador A": "Xelor",
        "Jugador B": "Belíade",
        "Jugador C": "Yopuka",
        "Jugador D": "Anutrof",
        "Jugador E": "Aniripsa",
    }
    assert engine.ranking(Metric.DAMAGE)[0].name == "Jugador C"
    assert engine.ranking(Metric.RESISTANCE)[0].name == "Jugador D"


def test_real_fight_damage_adds_up(real_log: Path) -> None:
    """Sum the raw lines independently of the parser and compare."""
    (combat,) = import_log(real_log)
    engine = StatsEngine.replay(combat)
    raw = 0
    for line in real_log.read_text(encoding="utf-8").splitlines():
        if " PdV" in line and ": -" in line:
            raw += int(line.split(": -", 1)[1].split(" PdV")[0].replace(".", ""))
    assert sum(actor.taken for actor in engine.actors.values()) == raw


def test_resolve_and_steam_libraries(tmp_path: Path) -> None:
    logs = tmp_path / "steamapps" / "common" / "Wakfu" / "preferences" / "logs"
    logs.mkdir(parents=True)
    (logs / "wakfu.log").touch()
    assert resolve(logs.parents[1]) == logs / "wakfu.log"
    assert resolve(tmp_path / "nothing") is None
    (tmp_path / "steamapps" / "libraryfolders.vdf").write_text('"path"  "D:\\\\Games"')
    assert steam_libraries(tmp_path) == [Path("D:\\Games")]
