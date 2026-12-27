"""Rebuild full timestamps: log lines carry a time of day but no date."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta

_HALF_DAY = timedelta(hours=12)


class LogClock:
    def __init__(self, start: date) -> None:
        self._day = start
        self._last: datetime | None = None

    def stamp(self, at: time) -> datetime:
        moment = datetime.combine(self._day, at)
        if self._last and self._last - moment > _HALF_DAY:
            self._day += timedelta(days=1)
            moment = datetime.combine(self._day, at)
        self._last = moment
        return moment


def count_midnights(times: Iterable[time]) -> int:
    rollovers = 0
    previous: time | None = None
    for current in times:
        if previous and previous.hour - current.hour > 12:
            rollovers += 1
        previous = current
    return rollovers
