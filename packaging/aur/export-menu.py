#!/usr/bin/env python3
"""Export only explicitly shared UI functions, never the maintenance entrypoint."""
from pathlib import Path
import sys


def export(source):
    lines = source.splitlines(keepends=True)
    sections = []
    for name in ("RENDERER", "CATALOG", "SHORTCUT"):
        begin = f"# BEGIN STANDALONE MENU {name}\n"
        end = f"# END STANDALONE MENU {name}\n"
        if lines.count(begin) != 1 or lines.count(end) != 1:
            raise ValueError(f"missing or duplicate shared menu markers: {name}")
        first, last = lines.index(begin), lines.index(end)
        if first >= last:
            raise ValueError(f"invalid shared menu marker order: {name}")
        sections.append("".join(lines[first + 1:last]))
    return "# Generated from local/bin/awtarchy; UI functions only.\n" + "\n".join(sections)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: export-menu.py SOURCE OUTPUT")
    Path(sys.argv[2]).write_text(export(Path(sys.argv[1]).read_text(encoding="utf-8")), encoding="utf-8")
