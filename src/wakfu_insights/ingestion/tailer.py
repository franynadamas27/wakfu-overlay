"""Incremental reader for one log file, aware of rotation, truncation and partial lines."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from wakfu_insights.platform.shared_open import open_shared

_CHUNK = 256 * 1024


@dataclass(frozen=True, slots=True)
class Position:
    """Where reading stopped, tied to the identity of the file."""

    file_id: int
    offset: int


def decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def iter_lines(path: Path) -> Iterator[str]:
    """Stream a finished file without loading it whole."""
    with open_shared(path) as handle:
        for raw in handle:
            yield decode(raw).lstrip("\ufeff").rstrip("\r\n")


class LogTailer:
    def __init__(self, path: Path, position: Position | None = None, from_end: bool = True) -> None:
        self.path = path
        self._partial = b""
        self._file_id: int | None = None
        self._offset = 0
        if not path.exists():
            return  # everything written once it appears is new
        stat = path.stat()
        self._file_id = stat.st_ino
        if position and position.file_id == stat.st_ino and position.offset <= stat.st_size:
            self._offset = position.offset
        elif position and self._rotated_file(position.file_id):
            self._file_id, self._offset = position.file_id, position.offset
        elif from_end:
            self._offset = self._last_line_start(stat.st_size)

    @property
    def position(self) -> Position | None:
        """Safe resume point: the start of the first line not delivered yet."""
        if self._file_id is None:
            return None
        return Position(self._file_id, self._offset - len(self._partial))

    def poll(self) -> list[str]:
        """Complete lines written since the last call. Raises OSError if unreadable."""
        stat = self.path.stat()
        lines: list[str] = []
        if self._file_id is None:
            self._file_id = stat.st_ino
        elif stat.st_ino != self._file_id:
            # Rotated: finish the renamed file(s) before moving to the new one.
            while self._file_id != stat.st_ino:
                old = self._rotated_file(self._file_id)
                if old is None:
                    break
                lines += self._read(old)
                newer = self._newer(old)
                self._reset(newer.stat().st_ino)
            if self._file_id != stat.st_ino:
                self._reset(stat.st_ino)
        elif stat.st_size < self._offset:
            self._reset(stat.st_ino)  # truncated in place
        lines += self._read(self.path)
        return lines

    def _reset(self, file_id: int) -> None:
        self._file_id, self._offset, self._partial = file_id, 0, b""

    def _read(self, path: Path) -> list[str]:
        lines: list[str] = []
        with open_shared(path) as handle:
            handle.seek(self._offset)
            while chunk := handle.read(_CHUNK):
                self._offset += len(chunk)
                *complete, self._partial = (self._partial + chunk).split(b"\n")
                lines += [decode(raw).lstrip("\ufeff").rstrip("\r") for raw in complete]
        return lines

    def _backup(self, index: int) -> Path:
        return self.path.with_name(f"{self.path.name}.{index}")

    def _rotated_file(self, file_id: int) -> Path | None:
        """log4j renames ``x.log`` to ``x.log.1`` and so on; the file id survives."""
        for index in range(1, 10):
            backup = self._backup(index)
            if not backup.exists():
                return None
            if backup.stat().st_ino == file_id:
                return backup
        return None

    def _newer(self, backup: Path) -> Path:
        index = int(backup.suffix[1:])
        return self._backup(index - 1) if index > 1 else self.path

    def _last_line_start(self, size: int) -> int:
        """Skip existing content but keep a line that is still being written."""
        with open_shared(self.path) as handle:
            start = max(0, size - 64 * 1024)
            handle.seek(start)
            tail = handle.read(size - start)
        newline = tail.rfind(b"\n")
        return start + newline + 1 if newline >= 0 else size
