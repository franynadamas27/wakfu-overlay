"""Measure idle CPU, memory, latency and long inputs. Results go to docs/PERFORMANCE.md by hand.

Usage: uv run python scripts/benchmark.py [idle_seconds]
"""

from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import time
from ctypes import wintypes
from datetime import datetime, timedelta
from pathlib import Path


class _Memory(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
        (n, ctypes.c_size_t)
        for n in ("peak", "working", "qpp", "qp", "qpnp", "qnp", "pagefile", "peakpf", "private")
    ]  # fmt: skip


def memory() -> tuple[float, float]:
    """(working set, private bytes) in MB."""
    info = _Memory()
    info.cb = ctypes.sizeof(info)
    kernel, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(info), info.cb)
    return info.working / 1e6, info.private / 1e6


def main() -> None:
    idle = float(sys.argv[1]) if len(sys.argv) > 1 else 20
    work = Path(tempfile.mkdtemp(prefix="wci-bench-"))
    os.environ["WCI_DATA_DIR"] = str(work)
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    from wakfu_insights.__main__ import Application
    from wakfu_insights.application.settings import Settings, SettingsStore
    from wakfu_insights.ingestion.source import import_log
    from wakfu_insights.simulation.generator import DemoFight, demo_combat

    log = work / "wakfu.log"
    log.write_text("", encoding="utf-8")
    SettingsStore().save(Settings(log_path=str(log)))
    started = time.perf_counter()
    qt = QApplication([])
    app = Application(qt)
    controller = app.controller
    controller.start_source()
    qt.processEvents()
    print(f"startup after imports: {time.perf_counter() - started:.2f} s")

    def wait(seconds: float) -> None:
        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    def cpu(seconds: float) -> float:
        before, wall = time.process_time(), time.perf_counter()
        wait(seconds)
        return (time.process_time() - before) / (time.perf_counter() - wall) * 100

    wait(3)
    percent = cpu(idle)
    print(f"idle CPU: {percent:.2f} % of one core, {percent / (os.cpu_count() or 1):.3f} % total")
    print("overlay only (working set / private MB): {:.0f} / {:.0f}".format(*memory()))

    app.open_dashboard()
    wait(1)
    print("with the dashboard open: {:.0f} / {:.0f}".format(*memory()))
    percent = cpu(5)
    print(f"idle CPU with the dashboard open: {percent:.2f} % of one core")

    # Latency: a line reaches the file -> the overlay refreshes.
    lines = DemoFight(seed=3, start=datetime.now().replace(microsecond=0)).lines()
    seen: list[float] = []
    controller.stats_changed.connect(lambda: seen.append(time.perf_counter()))
    delays = []
    busy = time.process_time()
    wall = time.perf_counter()
    for start in range(0, min(len(lines), 160), 4):
        with log.open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines[start : start + 4]) + "\n")
        written = time.perf_counter()
        count = len(seen)
        while len(seen) == count and time.perf_counter() - written < 0.6:
            wait(0.005)
        if len(seen) > count:
            delays.append((seen[-1] - written) * 1000)
    load = (time.process_time() - busy) / (time.perf_counter() - wall) * 100
    delays.sort()
    print(
        f"latency ms: median {delays[len(delays) // 2]:.0f}, "
        f"p95 {delays[int(len(delays) * 0.95)]:.0f}, max {delays[-1]:.0f} (n={len(delays)})"
    )
    print(f"CPU while events arrive constantly: {load:.1f} % of one core")

    # Dashboard hidden or visible during a long fight.
    long_fight = demo_combat(1, datetime.now(), 100)
    begin = time.perf_counter()
    controller.select(long_fight)
    events = len(long_fight.events)
    print(f"analyse and draw a {events}-event fight: {time.perf_counter() - begin:.2f} s")

    big = work / "big.log"
    base = datetime(2026, 1, 1, 0, 0, 1)
    with big.open("w", encoding="utf-8") as handle:
        for index in range(230):
            fight = DemoFight(seed=index, start=base + timedelta(minutes=index * 6))
            handle.write("\n".join(fight.lines()) + "\n")
    begin = time.perf_counter()
    combats = import_log(big)
    print(
        f"import {big.stat().st_size / 1e6:.1f} MB log with {len(combats)} fights: "
        f"{time.perf_counter() - begin:.2f} s"
    )

    begin = time.perf_counter()
    template = demo_combat(1, base, 6)
    for index in range(1000):
        controller.repository.save(
            template.model_copy(
                update={"id": f"b{index}", "started_at": base + timedelta(hours=index)}
            )
        )
    print(f"save 1000 fights: {time.perf_counter() - begin:.1f} s")
    size = (work / "history.db").stat().st_size
    print(f"database: {size / 1000 / 1000:.1f} kB per fight")
    begin = time.perf_counter()
    controller.repository.list()
    print(f"query 1000 fights: {(time.perf_counter() - begin) * 1000:.0f} ms")
    from wakfu_insights.presentation.dashboard.history import HistoryPage

    begin = time.perf_counter()
    app.dashboard.show_page(HistoryPage)
    print(f"open the history page: {(time.perf_counter() - begin) * 1000:.0f} ms")
    print("final memory (working set / private MB): {:.0f} / {:.0f}".format(*memory()))
    app.shutdown()


if __name__ == "__main__":
    main()
