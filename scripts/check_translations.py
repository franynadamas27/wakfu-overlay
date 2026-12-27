"""List every ``tr("...")`` text and report what each catalog lacks or no longer needs.

Usage: uv run python scripts/check_translations.py [--dump]
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

PACKAGE = Path(__file__).parents[1] / "src" / "wakfu_insights"


def texts() -> set[str]:
    found: set[str] = set()
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args:
                found.add(ast.literal_eval(node.args[0]))
    return found


def problems() -> list[str]:
    used, result = texts(), []
    for path in sorted((PACKAGE / "i18n").glob("*.json")):
        catalog = json.loads(path.read_text(encoding="utf-8"))
        result += [f"{path.stem}: missing {t!r}" for t in sorted(used - set(catalog))]
        result += [f"{path.stem}: unused {t!r}" for t in sorted(set(catalog) - used)]
        for source, translated in catalog.items():
            if source.count("{") != translated.count("{"):
                result.append(f"{path.stem}: placeholders differ in {source!r}")
    return result


if __name__ == "__main__":
    if "--dump" in sys.argv:
        print("\n".join(sorted(texts())))
        sys.exit()
    found = problems()
    print("\n".join(found) or "catalogs are complete")
    sys.exit(bool(found))
