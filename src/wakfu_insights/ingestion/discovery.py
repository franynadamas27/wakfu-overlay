"""Locate the client's log directory. Only checks a short list of well-known places."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

# wakfu.log also holds the fight roster (classes, teams, summons); the chat log does not.
LOG_NAMES = ("wakfu.log", "wakfu_chat.log")
_GAME_LOGS = Path("preferences") / "logs"


def _steam_roots() -> list[Path]:
    roots = [
        Path(base) / "Steam"
        for variable in ("ProgramFiles(x86)", "ProgramFiles")
        if (base := os.environ.get(variable))
    ]
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                roots.insert(0, Path(winreg.QueryValueEx(key, "SteamPath")[0]))
        except OSError:
            pass
    return roots


def steam_libraries(root: Path) -> list[Path]:
    index = root / "steamapps" / "libraryfolders.vdf"
    if not index.is_file():
        return []
    text = index.read_text(encoding="utf-8", errors="replace")
    return [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]


def candidate_directories() -> list[Path]:
    candidates: list[Path] = []
    if appdata := os.environ.get("APPDATA"):
        candidates.append(Path(appdata) / "zaap" / "gamesLogs" / "wakfu" / "logs")
    for root in _steam_roots():
        for library in [root, *steam_libraries(root)]:
            candidates.append(library / "steamapps" / "common" / "Wakfu" / _GAME_LOGS)
    if local := os.environ.get("LOCALAPPDATA"):
        candidates.append(Path(local) / "Ankama" / "Wakfu" / _GAME_LOGS)
    return list(dict.fromkeys(candidates))


def resolve(path: Path) -> Path | None:
    """Accept a log file, a log directory or a game directory."""
    if path.is_file():
        return path
    for directory in (path, path / "logs", path / _GAME_LOGS):
        for name in LOG_NAMES:
            if (directory / name).is_file():
                return directory / name
    return None


def discover() -> list[Path]:
    found = [log for c in candidate_directories() if (log := resolve(c))]
    unique: dict[str, Path] = {}
    for log in found:
        unique.setdefault(os.path.normcase(log.resolve()), log)
    return sorted(unique.values(), key=lambda p: p.stat().st_mtime, reverse=True)
