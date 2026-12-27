"""Build the Windows executable, the portable ZIP and their SHA-256 checksums.

Usage: uv run python scripts/build.py
Everything is written to dist/.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def make_icon(path: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication

    from wakfu_insights.presentation.themes.theme import DARK
    from wakfu_insights.presentation.widgets.icons import pixmap

    application = QGuiApplication.instance() or QGuiApplication([])
    assert application
    pixmap("app", DARK["accent"], 128).save(str(path))


def smoke_test(executable: Path) -> None:
    """Every page opens and the migrations run in a brand-new data folder."""
    with tempfile.TemporaryDirectory(prefix="wci-build-") as folder:
        environment = {**os.environ, "WCI_DATA_DIR": folder, "QT_QPA_PLATFORM": "windows"}
        subprocess.run([executable, "--smoke-test"], env=environment, check=True, timeout=120)
        if not (Path(folder) / "history.db").exists():
            sys.exit(f"{executable.name} did not create its database")
        log = (Path(folder) / "app.log").read_text(encoding="utf-8")
        if "CRITICAL" in log or "ERROR" in log:
            sys.exit(log)


def main() -> None:
    sys.path.insert(0, str(ROOT / "src"))
    from wakfu_insights import __version__

    icon = ROOT / "build" / "icon.png"
    icon.parent.mkdir(exist_ok=True)
    make_icon(icon)
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level=WARN",
         "--distpath", str(DIST), "--workpath", str(ROOT / "build"),
         str(ROOT / "packaging" / "wakfu_insights.spec")],
        env={**os.environ, "WCI_ICON": str(icon)}, check=True, cwd=ROOT,
    )  # fmt: skip
    folder = DIST / "WakfuCombatInsights"
    single = DIST / f"WakfuCombatInsights-{__version__}-windows-x64.exe"
    (DIST / "WakfuCombatInsights-single.exe").replace(single)
    for executable in (folder / "WakfuCombatInsights.exe", single):
        smoke_test(executable)
    archive = shutil.make_archive(
        str(DIST / f"WakfuCombatInsights-{__version__}-windows-x64-portable"),
        "zip", DIST, folder.name,
    )  # fmt: skip
    sums = [
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in (single, Path(archive))
    ]
    (DIST / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print("\n".join(sums))


if __name__ == "__main__":
    main()
