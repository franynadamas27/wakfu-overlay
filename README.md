# Wakfu Combat Insights

[Español](README.es.md)

A desktop overlay and dashboard that shows who did what in a [Wakfu](https://www.wakfu.com) fight:
damage, healing, armor, spells, resistance reductions and buffs. It shows the ranking while you
fight and keeps every fight so you can study and compare them later.

![Dashboard with a simulated fight](docs/images/summary.png)
![Overlay with a simulated fight](docs/images/overlay.png)

> **Unofficial community project.** Not affiliated with Ankama.

## What it does

- Reads the text log that the game itself writes. It never touches the game process, its memory,
  its files or its network traffic, and it never sends keys or clicks.
- Floating panels with a metric of your choice, click-through mode and global shortcuts.
- Dashboard with summary, live fight, history, comparison, players, long-term statistics,
  settings and data diagnostics.
- Exports to PDF, PNG, SVG, CSV and JSON, with an option to hide player names.
- Works offline. Nothing leaves your computer and chat messages are discarded unread.
- Interface in Spanish, English and French.

## Requirements

- Windows 10 or 11, 64-bit.
- Wakfu in **Spanish**. The log is written in the language of the client, and only the Spanish
  format has been verified. [Samples of other languages are welcome](CONTRIBUTING.md#a-new-log-language).
- The game in windowed or borderless mode. The overlay is a normal window, so exclusive
  fullscreen hides it.

## Install

Download the file ending in `windows-x64.exe` from the
[latest release](https://github.com/franynadamas27/wakfu-overlay/releases/latest) and open it. There
is nothing to install. The program is not signed, so Windows SmartScreen shows a warning: click
"More info" and then "Run anyway". To check the download, compare it with `SHA256SUMS.txt`.

To run it from source:

```powershell
git clone https://github.com/franynadamas27/wakfu-overlay
cd wakfu-overlay
uv sync
uv run wakfu-insights
```

This needs [uv](https://docs.astral.sh/uv/). To build the executable and the portable ZIP in
`dist/`, run `uv run python scripts/build.py`.

## Use

1. Start the application, then fight. The log of a Steam or Ankama Launcher installation is found
   automatically; otherwise choose it in Settings.
2. Try `uv run wakfu-insights --demo` to see a simulated fight without the game.
3. `Ctrl+Alt+W` shows or hides the overlay. `Ctrl+Alt+E` lets clicks pass through it.
4. Closing the dashboard keeps the overlay and the tray icon running. Quit from the tray icon.

Start the application **before** the fight. The participant list is written only when a fight
begins, and without it the teams have to be inferred.

`--tray` starts without the dashboard. Data is stored in `%LOCALAPPDATA%\WakfuCombatInsights`.

## How reliable are the numbers?

Amounts, targets and elements come straight from the log. **Who caused each hit does not**: the
log never says it, so it is inferred from the last spell cast. Rounds are inferred too. Every value
is labelled as observed, inferred, estimated or unknown. See
[what the log contains](docs/DATA_SOURCE_ANALYSIS.md) and [how each metric is computed](docs/METRICS.md).

Known limits:

- Enemy health, base resistances, difficulty, Stasis level and dungeon are not in the log.
- "Damage from support" is an estimate. It needs the % damage inflicted of each character, which you
  enter yourself, and assumes that effects last one turn.
- Two fighters with the same name cannot be told apart and are added together.
- Armor that was absorbed and healing beyond full health are not in the log.

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Data source](docs/DATA_SOURCE_ANALYSIS.md) ·
[Metrics](docs/METRICS.md) · [Performance](docs/PERFORMANCE.md) · [Roadmap](docs/ROADMAP.md) ·
[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Licence

[Apache-2.0](LICENSE). Components of other projects are listed in
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md). Wakfu is a trademark of Ankama.
