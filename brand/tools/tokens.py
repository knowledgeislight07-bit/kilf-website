#!/usr/bin/env python3
"""Write src/assets/css/tokens.css from brand/tokens.json (standard library only).

    python3 brand/tools/tokens.py

build.py calls write() at the start of every build, so editing tokens.json
and running build.py is enough.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOKENS = ROOT / "brand" / "tokens.json"
OUT = ROOT / "src" / "assets" / "css" / "tokens.css"


def load():
    return json.loads(TOKENS.read_text())


def css(data):
    lines = [
        "/* GENERATED FILE. Do not edit.",
        "   Source: brand/tokens.json. Regenerate with `python3 build.py`",
        "   (or `python3 brand/tools/tokens.py`). */",
        "",
        ":root {",
    ]
    first = True
    for gid, gname in data["groups"].items():
        items = [(k, v) for k, v in data["tokens"].items() if v["group"] == gid]
        if not items:
            continue
        if not first:
            lines.append("")
        first = False
        lines.append(f"  /* {gname.lower()} */")
        for k, v in items:
            lines.append(f"  --{k}: {v['value']};")
    lines += ["}", ""]
    return "\n".join(lines)


def write():
    OUT.write_text(css(load()))
    return OUT


if __name__ == "__main__":
    print("wrote", write().relative_to(ROOT))
