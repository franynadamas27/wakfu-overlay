# Third-party components

The Windows builds include these components. The versions are the ones in `uv.lock`.

| Component | Licence |
|---|---|
| Python | PSF License |
| Qt 6 and PySide6 (Essentials) | LGPL-3.0 (dynamically linked, unmodified) |
| PyQtGraph | MIT |
| NumPy | BSD-3-Clause and others (0BSD, MIT, Zlib, CC0); its wheels bundle OpenBLAS (BSD-3-Clause) |
| Matplotlib (includes the DejaVu fonts) | Matplotlib licence (PSF-based), Bitstream Vera licence |
| contourpy, kiwisolver, cycler | BSD-3-Clause |
| fontTools, pyparsing | MIT |
| Pillow | MIT-CMU |
| python-dateutil | BSD-3-Clause |
| packaging | Apache-2.0 / BSD-2-Clause |
| SQLAlchemy, Alembic, Mako | MIT |
| MarkupSafe | BSD-3-Clause |
| pydantic, pydantic-core, annotated-types, typing-inspection | MIT |
| typing-extensions | PSF-2.0 |
| platformdirs | MIT |
| PyInstaller bootloader | GPL-2.0 with an exception that allows distributing the built program |

Qt is used under the LGPL. In the portable ZIP its libraries are separate files, so they can be
replaced with another compatible build. Sources: <https://download.qt.io> and
<https://code.qt.io/cgit/pyside/pyside-setup.git>.

`data/monsters.json` is adapted from the [Wakfu Wiki](https://wakfu.wiki.gg/wiki/Category:Monsters)
and its contributors, under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Only
names, family, level and resistances were kept, and ranges were replaced by their middle. That file
stays under CC BY-SA 4.0; the licence of the program does not apply to it.

Icons are original and drawn in `presentation/widgets/icons.py`. Inter and JetBrains Mono are only
used when they are installed on the computer; they are not bundled.

The damage formula in `analytics/support.py` follows the public description in the
[Wakfu wiki](https://wakfu.wiki.gg/wiki/Damage) (CC BY-SA 4.0). No text from it is reproduced.

No images, sounds, data files or other assets from Wakfu are included. Wakfu and its names belong
to Ankama. This project is not affiliated with Ankama.
