# Contributing

## Rules that do not change

The application only observes. Changes that inject code, read the game's memory, capture packets,
modify game files, automate actions, simulate input or avoid protections are not accepted. Neither
are game assets.

Never commit real logs. They contain other people's names and conversations.

## Set up

```powershell
uv sync
uv run wakfu-insights --demo
```

Before a pull request, all of these must pass. CI runs the same ones.

```powershell
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --cov
```

Analytics must keep at least 85 % coverage. `scripts/native_check.py` checks the overlay on a real
desktop and `scripts/screenshots.py OUT` renders every page.

Code, comments and commits are in English, with [Conventional Commits](https://www.conventionalcommits.org).
Texts for the user are written in Spanish inside `tr("…")`; add them to `i18n/en.json` and
`i18n/fr.json`. `scripts/check_translations.py` lists what is missing.

## Unrecognised lines

Data diagnostics → Copy diagnostics gives a text without names or paths that is safe to paste in an
issue.

## A new log language

1. Play a short fight and find `wakfu.log` (see [the source analysis](docs/DATA_SOURCE_ANALYSIS.md)).
2. Anonymise it with `uv run python scripts/anonymize_log.py`, then **read the result yourself**
   before sharing it.
3. Open an issue with it, or write the parser as described in
   [the architecture](docs/ARCHITECTURE.md#add-a-log-language).
