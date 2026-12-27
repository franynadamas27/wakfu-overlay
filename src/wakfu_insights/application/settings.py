"""User settings, stored as JSON in the user's data directory."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from platformdirs import user_data_path
from pydantic import BaseModel, Field, ValidationError

from wakfu_insights.analytics.support import SupportProfile


def data_dir() -> Path:
    override = os.environ.get("WCI_DATA_DIR")
    path = Path(override) if override else user_data_path("WakfuCombatInsights", appauthor=False)
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_dir() -> Path:
    """Package data, both from source and from a PyInstaller bundle."""
    bundle = getattr(sys, "_MEIPASS", None)
    return Path(bundle) / "wakfu_insights" if bundle else Path(__file__).resolve().parents[1]


class PanelSettings(BaseModel):
    metric: str = "damage"
    x: int = 60
    y: int = 120
    width: int = 300
    height: int = 250
    compact: bool = False


class Settings(BaseModel):
    language: str = "es"
    theme: str = "dark"
    colorblind: bool = False
    font_size: int = Field(14, ge=11, le=20)
    animations: bool = True
    refresh_ms: int = Field(200, ge=50, le=2000)

    overlay_visible: bool = True
    overlay_opacity: float = Field(0.88, ge=0.2, le=1.0)
    overlay_locked: bool = False
    overlay_max_rows: int = Field(8, ge=1, le=20)
    panels: list[PanelSettings] = Field(default_factory=lambda: [PanelSettings()])
    hotkey_toggle: str = "Ctrl+Alt+W"
    hotkey_click_through: str = "Ctrl+Alt+E"

    merge_summons: bool = True
    show_enemies: bool = False
    player_colors: dict[str, str] = Field(default_factory=dict)

    log_path: str | None = None
    follow_from_end: bool = True
    export_dir: str | None = None
    autosave: bool = True
    keep_days: int = Field(0, ge=0)  # 0 keeps everything
    start_with_windows: bool = False
    support_profile: SupportProfile = Field(default_factory=SupportProfile)
    # path -> [file id, offset]
    positions: dict[str, tuple[int, int]] = Field(default_factory=dict)


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or data_dir() / "settings.json"

    def load(self) -> Settings:
        try:
            return Settings.model_validate_json(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Settings()
        except (ValidationError, OSError, ValueError):
            # Keep the unreadable file for the user and start from defaults.
            if self.path.exists():
                self.path.replace(self.path.with_suffix(".invalid.json"))
            return Settings()

    def save(self, settings: Settings) -> None:
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(self.path)
