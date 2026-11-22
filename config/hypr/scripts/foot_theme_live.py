#!/usr/bin/env python3
"""Compatibility entrypoint for the shared Awtarchy Foot recoloring helper.

The implementation lives only at ~/.config/awtarchy/scripts/foot_theme_live.py.
Older direct Python callers remain supported without an extra compositor copy.
"""
from pathlib import Path
import os
import runpy
import sys


def main() -> None:
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    shared = config / "awtarchy/scripts/foot_theme_live.py"
    for parent in (config, config / "awtarchy", shared.parent):
        if parent.is_symlink() or not parent.is_dir():
            raise SystemExit("Unsafe Awtarchy shared script directory: " + str(parent))
    if shared.is_symlink() or not shared.is_file() or shared.stat().st_uid != os.getuid():
        raise SystemExit("Missing or unsafe shared Foot theme helper: " + str(shared))
    sys.argv[0] = str(shared)
    runpy.run_path(str(shared), run_name="__main__")


if __name__ == "__main__":
    main()
