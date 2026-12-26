"""Extract one fight from a real log and remove everything that identifies players.

Only combat lines, the reward line and the roster are copied; chat never is. Player names,
ids, positions and the hour are replaced.

    uv run python scripts/anonymize_log.py <wakfu.log> <fight number> <output>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

KEEP = re.compile(
    r"\) - (\[_FL_\] |\[FIGHT\] End|\[Información \(combate\)\] |"
    r"\[Información \(juego\)\] Has ganado [\d.]+ kamas)"
)


def anonymize(lines: list[str]) -> list[str]:
    kept = [line for line in lines if KEEP.search(line) and "puntos de XP" not in line]
    text = "\n".join(kept)
    players = dict.fromkeys(re.findall(r"fightId=\d+ (.+?) breed : .*isControlledByAI=false", text))
    aliases = {name: f"Jugador {chr(65 + i)}" for i, name in enumerate(players)}
    for name in sorted(aliases, key=len, reverse=True):
        text = text.replace(name, aliases[name])
    ids: dict[str, str] = {}
    text = re.sub(
        r"(fightId=|breed : \d+ \[|with id )(-?)(\d+)",
        lambda m: m[1] + m[2] + ids.setdefault(m[3], str(1000 + len(ids))),
        text,
    )
    text = re.sub(r"\{Point3 : [^}]*\}", "{Point3 : (0, 0, 0)}", text)
    text = re.sub(r"^(\s*[A-Z]+ )\d\d:", r"\g<1>12:", text, flags=re.M)
    text = re.sub(r"\([\w$]+:\d+\) - ", "(x:0) - ", text)
    return text.splitlines()


def main() -> None:
    source, number, output = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
    files = [source.with_name(f"{source.name}.{i}") for i in range(9, 0, -1)] + [source]
    lines = [
        line
        for file in files
        if file.exists()
        for line in file.read_text(encoding="utf-8", errors="replace").splitlines()
    ]
    ends = [i for i, line in enumerate(lines) if "[FIGHT] End fight" in line]
    start = ends[number - 1] + 1 if number else 0
    # The chat's own closing line may follow the structural one.
    fight = [x for x in lines[start : ends[number] + 1] if "Combate terminado" not in x]
    output.write_text("\n".join(anonymize(fight)) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
