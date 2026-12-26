"""Parser selection. Only formats verified against real logs are registered."""

from __future__ import annotations

from collections.abc import Iterable

from .spanish import SpanishParser

PARSERS: tuple[type[SpanishParser], ...] = (SpanishParser,)


def detect(lines: Iterable[str]) -> SpanishParser | None:
    for line in lines:
        for parser in PARSERS:
            if parser.recognizes(line):
                return parser()
    return None
