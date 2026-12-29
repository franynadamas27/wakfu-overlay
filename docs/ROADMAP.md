# Roadmap

State in version 0.1.1. "Verified" says how.

| Phase | Task | State |
|---|---|---|
| 0 | Source analysis, terms of use, design | Done |
| 1 | Log reading, rotation, Spanish parser | Done. Tests and real logs of one client |
| 1 | Fight detection, statistics engine | Done. Tests and 7 real fights reviewed by hand |
| 1 | Simulator and replay | Done. Tests |
| 2 | Overlay: panels, click-through, shortcuts, tray | Done. Tests and `scripts/native_check.py` on Windows 11 |
| 2 | Overlay on top of the running game | **Not verified** |
| 2 | Overlay with display scaling above 100 % | **Not verified** |
| 3 | Spells, states, buffs and reductions | Done. Tests and real logs |
| 4 | History, dashboard, charts, exports | Done. Tests and visual review |
| 5 | Support estimate | Done with simulated data. **Not validated** against real fights |
| 6 | Performance | Measured, see [PERFORMANCE.md](PERFORMANCE.md) |
| 6 | Windows executable and portable ZIP | Built and started on Windows 11, and built in CI |
| 6 | Continuous integration and release workflows | CI passes. The release workflow has **not been run** |

## Next

- Play several live fights with the overlay and correct the attribution rules.
- Confirm the Spanish name of class 20.
- Parsers for English, French and Portuguese clients, once there are samples.
- Reduce the memory used by the dashboard.
- Signed builds. Automatic updates only after that.

## Not planned

Anything that needs injection, memory reading, packet capture or automation, including an overlay
for exclusive fullscreen.
