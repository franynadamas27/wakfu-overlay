"""Open a file for reading without getting in the way of its writer."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import BinaryIO


def open_shared(path: Path) -> BinaryIO:
    """Allow the game to rename or delete the log while it is being read.

    ``open()`` on Windows omits FILE_SHARE_DELETE, which would make the client's own log
    rotation fail.
    """
    if sys.platform != "win32":
        return path.open("rb")
    import ctypes
    import msvcrt
    from ctypes import wintypes

    create_file = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create_file.restype = wintypes.HANDLE
    create_file.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]  # fmt: skip
    generic_read, share_all, open_existing = 0x80000000, 0x7, 3
    handle = create_file(str(path), generic_read, share_all, None, open_existing, 0x80, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb")
