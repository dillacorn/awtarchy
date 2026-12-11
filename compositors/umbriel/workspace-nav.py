#!/usr/bin/env python3
"""Navigate global 1..10 and reachable native local Umbriel workspaces.

Local labels are presentation only. Resolve their stable native IDs against
fresh IPC before dispatching a position qualified by the actual output.
Never create, rename, transfer, or move windows/workspaces here.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys


def inventory() -> list[dict]:
    path = Path(__file__).with_name("workspace-state.py")
    spec = importlib.util.spec_from_file_location("awtarchy_umbriel_nav_state", path)
    if spec is None or spec.loader is None or path.is_symlink() or not path.is_file():
        raise ValueError("Workspace state adapter unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    workspaces = module.query("workspaces")
    if not all(isinstance(row, dict) and type(row.get("named")) is bool
               for row in workspaces):
        raise ValueError("Native workspace identity metadata unavailable")
    return module.collect(workspaces, module.query("windows"))


def ordered(entries: list[dict]) -> list[dict]:
    # Preserve numeric order, then include reachable local workspaces.
    return sorted(entries, key=lambda row: (row["local"],
                  row["monitor"] if row["local"] else "",
                  row["index"] if row["local"] else row["id"]))


def target(entries: list[dict], selector: str, output: str | None = None) -> dict:
    if selector in ("next", "previous"):
        rows = ordered(entries)
        active = [row for row in rows if
                  (row["monitor"] == output and row["active"]
                   if output is not None else row["focused"])]
        if len(active) != 1:
            raise ValueError("No unique active workspace for navigation")
        step = 1 if selector == "next" else -1
        return rows[(rows.index(active[0]) + step) % len(rows)]
    matches = [row for row in entries if str(row["id"]) == selector
               and (output is None or row["monitor"] == output)]
    if len(matches) != 1:
        raise ValueError("Workspace is missing, transferred or ambiguous")
    return matches[0]


def command(row: dict) -> list[str]:
    if row["local"]:
        # A local position can have the same displayed number as a different
        # named workspace. Always scope the native positional selector.
        return ["umbriel", "msg", "workspace-switch", "--index", str(row["index"]),
                "--output", row["monitor"]]
    return ["umbriel", "msg", "workspace-switch", str(row["id"])]


def activate(selector: str, output: str | None = None):
    initial = target(inventory(), selector, output)
    # Re-resolve after the initial selection. In particular a queued bar
    # click must not select the old positional index after a reorder.
    current = target(inventory(), str(initial["id"]), initial["monitor"])
    if current["native_id"] != initial["native_id"]:
        raise ValueError("Workspace identity changed before activation")
    result = subprocess.run(command(current), capture_output=True, text=True,
                            check=True, timeout=6)
    if '"err"' in result.stdout:
        raise ValueError(result.stdout.strip())


def main():
    if (os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel"
            or not os.environ.get("WAYLAND_DISPLAY")):
        raise ValueError("An active Umbriel session is required")
    args = sys.argv[1:]
    if args == ["status"]:
        print(json.dumps([
            {"name": row["name"], "id": row["native_id"], "output": row["monitor"],
             "index": row["index"], "active": row["active"], "focused": row["focused"],
             "named": row["named"], "label": row["label"]}
            for row in ordered(inventory())], separators=(",", ":")))
    elif len(args) in (1, 2) and args[0] in ("next", "previous"):
        activate(args[0], args[1] if len(args) == 2 else None)
    elif len(args) == 3 and args[0] == "activate":
        activate(args[1], args[2])
    else:
        raise ValueError("Usage: workspace-nav.py next|previous [output], activate ID OUTPUT, or status")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError,
            subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
        print("Umbriel workspace navigation: " + str(error), file=sys.stderr)
        sys.exit(1)
