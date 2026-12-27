# Performance

Measured with `scripts/benchmark.py` on 26 December 2026: Core i5-12400F, 16 GB, Windows 11,
Python 3.12, running from source, with simulated fights and without the game running.

| Target | Result | Met |
|---|---|---|
| Idle CPU below 1 % | 0.26 % of one core (0.02 % of the processor) | Yes |
| Memory below 200 MB | 197 MB with only the overlay (`--tray`) | Barely |
| | 165 MB in the built executable with `--tray` |  Yes |
| | 277 MB after opening the dashboard | **No** |
| Overlay latency below 250 ms | median 199 ms, 95th percentile 205 ms, maximum 235 ms | Yes |

Latency runs from the moment the line is in the file until the overlay is told to repaint. It does
not include the time the game takes to write the line, which cannot be measured from outside.
Lowering "Refresh interval" in Settings reduces it and uses more CPU.

| Other measurements | Result |
|---|---|
| CPU with lines arriving constantly | 8.7 % of one core |
| Idle CPU with the dashboard open | 1.6 % of one core |
| Analyse and draw a fight of 5,469 events | 0.25 s |
| Import an 11 MB log with 230 fights | 2.6 s |
| Database size | 10.6 kB per fight |
| Query 1,000 saved fights | 0.1 s |
| Open the history page with 1,000 fights | 0.85 s |

Memory is the working set. After the whole benchmark, which imports and saves more than 1,000
fights in one go, it reached 589 MB. Most of the dashboard cost is Qt widgets, NumPy and PyQtGraph.
Closing the dashboard does not free it; restarting with `--tray` does.
