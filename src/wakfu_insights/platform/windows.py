"""Windows integration. Observes and configures only this application's own windows."""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "WakfuCombatInsights"
_GWL_EXSTYLE = -20
_WS_EX_TRANSPARENT = 0x20
_WS_EX_LAYERED = 0x80000

_MODIFIERS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
_NO_REPEAT = 0x4000
WM_HOTKEY = 0x0312


def set_click_through(window_id: int, enabled: bool) -> None:
    """Let mouse clicks fall through to whatever is below the overlay."""
    if sys.platform != "win32":
        return
    import ctypes

    user32 = ctypes.windll.user32
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    style = user32.GetWindowLongPtrW(window_id, _GWL_EXSTYLE) | _WS_EX_LAYERED
    style = style | _WS_EX_TRANSPARENT if enabled else style & ~_WS_EX_TRANSPARENT
    user32.SetWindowLongPtrW(window_id, _GWL_EXSTYLE, style)


def is_click_through(window_id: int) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    user32 = ctypes.windll.user32
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    return bool(user32.GetWindowLongPtrW(window_id, _GWL_EXSTYLE) & _WS_EX_TRANSPARENT)


def parse_hotkey(text: str) -> tuple[int, int] | None:
    """``"Ctrl+Alt+W"`` to Win32 modifiers and virtual key. Needs at least one modifier."""
    *names, key = [part.strip() for part in text.split("+")]
    modifiers = 0
    for name in names:
        if name.lower() not in _MODIFIERS:
            return None
        modifiers |= _MODIFIERS[name.lower()]
    if len(key) == 1 and key.isascii() and key.isalnum():
        code = ord(key.upper())
    elif key[:1].upper() == "F" and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
        code = 0x6F + int(key[1:])
    else:
        return None
    return (modifiers, code) if modifiers else None


def register_hotkey(identifier: int, text: str) -> bool:
    """Ask Windows to notify this application. Keys are never simulated or logged."""
    parsed = parse_hotkey(text)
    if parsed is None or sys.platform != "win32":
        return False
    import ctypes

    modifiers, code = parsed
    return bool(ctypes.windll.user32.RegisterHotKey(None, identifier, modifiers | _NO_REPEAT, code))


def unregister_hotkey(identifier: int) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.UnregisterHotKey(None, identifier)


def set_autostart(enabled: bool) -> None:
    """Only meaningful for the packaged executable."""
    if sys.platform != "win32":
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, f'"{Path(sys.executable)}" --tray')
        else:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteValue(key, RUN_NAME)
