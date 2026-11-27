#!/usr/bin/env python3
"""Flag Tailwind colour utilities that reference theme tokens which do not exist.

Usage: python3 scripts/check_color_tokens.py [files...]   (defaults to all client/src .tsx files)
Exit code 1 when an unknown token is used. Tailwind silently drops unknown colours,
so this catches invisible-text / missing-background mistakes before review.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "client" / "src" / "index.css"
PALETTES = ("ink", "signal", "warn", "fault", "info")
UTIL = re.compile(r"(?<![\w-])(?:[a-z-]+:)*(?:text|bg|border|ring|from|to|via|stroke|fill|outline|decoration|divide|shadow|accent|caret)(?:-[trblxy])?-((?:%s)-\d+)" % "|".join(PALETTES))


def main(argv: list[str]) -> int:
    tokens = set(re.findall(r"--color-((?:%s)-\d+)" % "|".join(PALETTES), CSS.read_text()))
    files = [Path(a) for a in argv] or sorted((ROOT / "client" / "src").rglob("*.tsx"))
    bad = 0
    for path in files:
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            for token in UTIL.findall(line):
                if token not in tokens:
                    bad += 1
                    print(f"{path.relative_to(ROOT) if path.is_absolute() else path}:{lineno}: unknown colour token '{token}'")
    print(f"checked {len(files)} file(s); {bad} unknown token use(s); theme has {len(tokens)} tokens")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
