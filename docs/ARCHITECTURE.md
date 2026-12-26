# Architecture

```
log file → ingestion → parsers → application.tracker → analytics.engine → presentation
           (tail)      (records)  (CombatEvent)          (statistics)        │
                                        └──→ storage (SQLite) ←──────────────┘
```

| Package | Responsibility |
|---|---|
| `domain` | `CombatEvent`, `Combat`, `Entity`. Immutable events with a quality label |
| `ingestion` | Finds the log, follows it through rotations, imports old files |
| `parsers` | One line of text to a neutral record. One class per client language |
| `application` | `CombatTracker` turns records into fights; settings; comparison rules |
| `analytics` | `StatsEngine`, effect ledger, support estimate, chart data |
| `storage` | SQLAlchemy tables, Alembic migrations, `CombatRepository` |
| `simulation` | Fight generator that writes log lines, and replay |
| `export` | CSV, JSON, session files, images, PDF |
| `platform` | Windows calls: shared file opening, click-through, shortcuts, autostart |
| `presentation` | PySide6 overlay and dashboard, themes, widgets |

`domain`, `parsers`, `ingestion`, `application`, `analytics` and `storage` never import Qt.

## Decisions

**Events are the source of truth.** Live view, replay, history and exports all feed the same
`StatsEngine`, so they cannot disagree. A better inference rule can be applied to old fights.

**The simulator writes log lines, not events.** The demo therefore exercises the real parser and
tracker. Simulated fights are marked and are left out of global statistics by default.

**One worker thread.** `LogWorker` reads and parses every 100 ms and hands over batches. The GUI
thread repaints at most every 200 ms, however many events arrive.

**Dashboard on demand.** Pages and PyQtGraph load when first opened, and hidden pages do no work.

**Storage differs from the first proposal.** The plan had one row per event and per effect. Events
are only ever read together, so they are stored as one compressed JSON document per fight
(about 10 kB). Totals per participant and spell are separate tables, because history and global
statistics query them. A schema change needs a migration and an update of `HEAD` in
`storage/repository.py`.

**Matplotlib for exported files, PyQtGraph on screen.** Both draw the same `Chart` objects.

## Add a log language

Implement the parser interface next to `parsers/spanish.py`, register it in `parsers/registry.py`
and add an anonymised fight to `tests/fixtures`. Nothing else depends on the language.
