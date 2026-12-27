# PyInstaller recipe. Run through scripts/build.py, which sets WCI_ICON.
import os
from pathlib import Path

root = Path(SPECPATH).parent
package = root / "src" / "wakfu_insights"
icon = os.environ.get("WCI_ICON")

analysis = Analysis(
    [str(root / "packaging" / "launcher.py")],
    pathex=[str(root / "src")],
    datas=[
        (str(package / "i18n" / "*.json"), "wakfu_insights/i18n"),
        (str(package / "data" / "*.json"), "wakfu_insights/data"),
        (str(package / "storage" / "migrations"), "wakfu_insights/storage/migrations"),
        (str(root / "LICENSE"), "."),
        (str(root / "THIRD_PARTY_LICENSES.md"), "."),
    ],
    # The migrations import these from plain files that PyInstaller cannot follow.
    hiddenimports=["alembic.op", "logging.config", "sqlalchemy.dialects.sqlite"],
    excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick", "IPython", "scipy", "OpenGL"],
)
# Unused by a widgets application and large.
skip = ("opengl32sw", "Qt6Quick", "Qt6Qml", "Qt6Pdf", "Qt6VirtualKeyboard", "translations")
analysis.binaries = [b for b in analysis.binaries if not any(s in b[0] for s in skip)]
analysis.datas = [d for d in analysis.datas if "translations" not in d[0]]
archive = PYZ(analysis.pure)

portable = EXE(
    archive, analysis.scripts, exclude_binaries=True, name="WakfuCombatInsights",
    console=False, icon=icon, upx=False,
)
COLLECT(portable, analysis.binaries, analysis.datas, name="WakfuCombatInsights", upx=False)
EXE(
    archive, analysis.scripts, analysis.binaries, analysis.datas,
    name="WakfuCombatInsights-single", console=False, icon=icon, upx=False,
)
