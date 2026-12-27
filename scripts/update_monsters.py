"""Refresh the bundled monster resistances from the Wakfu Wiki (CC BY-SA 4.0).

Usage: uv run python scripts/update_monsters.py

Run by a developer, never by the application, which makes no network requests.
"""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://wakfu.wiki.gg/api.php"
OUTPUT = Path(__file__).parents[1] / "src" / "wakfu_insights" / "data" / "monsters.json"
FIELDS = {"fire": "fr", "water": "wr", "earth": "er", "air": "ar"}
_FIELD = re.compile(r"^\|\s*(\w+)\s*=[ \t]*(.*)$", re.M)
_NUMBER = re.compile(r"^(-?\d+)(?:\s*to\s*(-?\d+))?$")


def query(**parameters: str) -> dict[str, Any]:
    url = f"{API}?{urlencode({**parameters, 'format': 'json', 'maxlag': '5'})}"
    request = Request(url, headers={"User-Agent": "wakfu-combat-insights-updater"})
    with urlopen(request, timeout=30) as response:
        result: dict[str, Any] = json.load(response)
    return result


def pages() -> dict[str, str]:
    found: dict[str, str] = {}
    more: dict[str, str] = {}
    while True:
        answer = query(
            action="query", generator="embeddedin", geititle="Template:Infobox monster",
            geilimit="50", geinamespace="0", prop="revisions", rvprop="content",
            rvslots="main", **more,
        )  # fmt: skip
        for page in answer["query"]["pages"].values():
            if "revisions" in page:
                found[page["title"]] = page["revisions"][0]["slots"]["main"]["*"]
        if "continue" not in answer:
            return found
        more = answer["continue"]
        time.sleep(1)


def middle(text: str) -> float | None:
    """Ranges come from level variation; the log does not tell the level, so use the middle."""
    match = _NUMBER.match(text.strip())
    if not match:
        return None
    low = int(match[1])
    return (low + int(match[2] or low)) / 2


def monster(wikitext: str) -> dict[str, Any] | None:
    box = {k: v.strip() for k, v in _FIELD.findall(wikitext.split("==")[0])}
    resistance = {element: middle(box.get(key, "")) for element, key in FIELDS.items()}
    if None in resistance.values():
        return None
    entry: dict[str, Any] = {"resistance": resistance}
    if box.get("name_es"):
        entry["es"] = box["name_es"]
    if box.get("fam"):
        entry["family"] = box["fam"]
    if box.get("minlevel", "").isdigit():
        entry["level"] = int(box["minlevel"])
    return entry


def main() -> None:
    source = pages()
    monsters = {title: entry for title in sorted(source) if (entry := monster(source[title]))}
    if len(monsters) < 1000:
        raise SystemExit(f"Only {len(monsters)} monsters found; the wiki may have changed.")
    head = {
        "source": "https://wakfu.wiki.gg/wiki/Category:Monsters",
        "license": "CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/",
        "changes": "Only names, family, level and resistances; ranges replaced by their middle.",
        "retrieved": datetime.now(UTC).date().isoformat(),
    }
    # One monster per line keeps the differences between updates readable.
    lines = [f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}," for k, v in head.items()]
    rows = [
        f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}"
        for k, v in monsters.items()
    ]
    text = "{\n" + "\n".join(lines) + '\n"monsters": {\n' + ",\n".join(rows) + "\n}}\n"
    json.loads(text)
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(monsters)} of {len(source)} monsters written to {OUTPUT.name}")


if __name__ == "__main__":
    main()
