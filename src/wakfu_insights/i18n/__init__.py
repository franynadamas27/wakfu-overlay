"""Minimal translations: Spanish strings are the keys, other languages are JSON catalogs."""

from __future__ import annotations

import json

from wakfu_insights.application.settings import resource_dir

LANGUAGES = {"es": "Español", "en": "English", "fr": "Français"}
_catalog: dict[str, str] = {}


def set_language(code: str) -> None:
    global _catalog
    path = resource_dir() / "i18n" / f"{code}.json"
    _catalog = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def tr(text: str, **values: object) -> str:
    translated = _catalog.get(text, text)
    return translated.format(**values) if values else translated
