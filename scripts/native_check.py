"""Check on a real Windows desktop what the offscreen tests cannot.

Usage: uv run python scripts/native_check.py
Shows the overlay for a few seconds. No keyboard or mouse input is simulated: the hotkey test
posts the notification Windows would send to this same process.
"""

from __future__ import annotations

import ctypes
import os
import sys
import tempfile
from ctypes import wintypes
from pathlib import Path


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="wci-native-"))
    os.environ["WCI_DATA_DIR"] = str(work)
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    from wakfu_insights.__main__ import Application
    from wakfu_insights.application.settings import Settings, SettingsStore
    from wakfu_insights.platform import windows

    log = work / "wakfu.log"
    log.write_text("", encoding="utf-8")
    SettingsStore().save(Settings(log_path=str(log)))
    qt = QApplication([])
    app = Application(qt)
    user32 = ctypes.windll.user32
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    failures = 0

    def wait(ms: int = 300) -> None:
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def check(name: str, passed: bool) -> None:
        nonlocal failures
        failures += not passed
        print(f"{'ok  ' if passed else 'FAIL'} {name}")

    foreground = user32.GetForegroundWindow()
    app.controller.start_demo()
    panel = app.overlay.panels[0]
    wait(800)
    window = int(panel.winId())
    rect = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(window), ctypes.byref(rect))
    centre = wintypes.POINT((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)

    def hit() -> bool:
        return user32.GetAncestor(user32.WindowFromPoint(centre), 2) == window

    check("overlay is topmost", bool(user32.GetWindowLongW(window, -20) & 0x8))
    check("overlay does not take the focus", user32.GetForegroundWindow() != window)
    check("foreground window unchanged", user32.GetForegroundWindow() == foreground)
    check("overlay receives clicks", hit())
    thread = ctypes.windll.kernel32.GetCurrentThreadId()
    check("hotkeys registered", not app.controller.failed_hotkeys)
    user32.PostThreadMessageW(thread, windows.WM_HOTKEY, 2, 0)
    wait()
    check("hotkey turns click-through on", windows.is_click_through(window))
    check("clicks reach what is below", not hit())
    app.overlay.set_visible(False)
    app.overlay.set_visible(True)
    wait()
    check("click-through survives hiding", windows.is_click_through(int(panel.winId())))
    user32.PostThreadMessageW(thread, windows.WM_HOTKEY, 2, 0)
    wait()
    check("hotkey turns click-through off", hit())
    user32.PostThreadMessageW(thread, windows.WM_HOTKEY, 1, 0)
    wait()
    check("hotkey hides the overlay", not panel.isVisible())
    for screen in qt.screens():
        size = screen.size()
        print(f"     screen {size.width()}x{size.height()} at {screen.devicePixelRatio()}x")
        app.overlay.set_visible(True)
        spot = screen.availableGeometry().topLeft()
        panel.move(spot.x() + 50, spot.y() + 50)
        wait(150)
        check("panel moves to the screen", panel.screen() is screen)
    app.shutdown()
    return failures


if __name__ == "__main__":
    sys.exit(main())
