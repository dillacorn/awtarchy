#!/usr/bin/env python3
"""Position only the capture-protected Umbriel VPN XDG toplevel.

This is a visual placement helper, never a capture authorization gate.
The compositor's block_capture rule and sensitive-capture.sh must grant
privacy independently before Quickshell maps VPN data.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

APP_ID = "awtarchy-umbriel-quickshell"
TITLE = "Awtarchy WireGuard VPN"

# Match SwayFlyoutWindow's corner-role positions, using Umbriel's
# usable-area anchors (the bar's reserved edge is already excluded).
POSITIONS = {
    "center": ("center", 0, 0),
    "top": ("top_right", 8, 0),
    "bottom": ("bottom_right", 8, 0),
    "left": ("bottom_left", 0, 8),
    "right": ("bottom_right", 0, 8),
    "top-center": ("top", 0, 0),
    "bottom-center": ("bottom", 0, 0),
    "left-center": ("left", 0, 0),
    "right-center": ("right", 0, 0),
}


def find_vpn_window(rows: object, output: str) -> str | None:
    if isinstance(rows, dict):
        rows = rows.get("ok")
    if not isinstance(rows, list):
        raise ValueError("unrecognized Umbriel window inventory")
    matches = [
        row for row in rows
        if isinstance(row, dict)
        and row.get("app_id") == APP_ID
        and row.get("title") == TITLE
        and row.get("output") == output
        and row.get("floating") is True
        and row.get("visible") is True
        and isinstance(row.get("id"), (str, int))
        and str(row["id"])
    ]
    if len(matches) > 1:
        raise ValueError("ambiguous VPN toplevel")
    return str(matches[0]["id"]) if matches else None


def place(output: str, placement: str) -> None:
    if os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel":
        raise ValueError("Umbriel session required")
    if not os.environ.get("WAYLAND_DISPLAY"):
        raise ValueError("Wayland session required")
    if not output or len(output) > 128 or any(c.isspace() for c in output):
        raise ValueError("invalid output")
    if placement not in POSITIONS:
        raise ValueError("invalid flyout placement")
    anchor, x, y = POSITIONS[placement]
    # The mapped XDG toplevel may appear just after Quickshell's visibleChanged.
    # Never fall back to the focused window or an unverified app-id/title.
    for _ in range(15):
        reply = subprocess.run(
            ["umbriel", "windows", "--json"], capture_output=True,
            text=True, check=True, timeout=2)
        window_id = find_vpn_window(json.loads(reply.stdout), output)
        if window_id is not None:
            subprocess.run(
                ["umbriel", "msg", "window-move-to", anchor, str(x), str(y),
                 "--window", window_id],
                capture_output=True, text=True, check=True, timeout=2)
            return
        time.sleep(0.08)
    raise ValueError("protected VPN window did not appear on the target output")


if __name__ == "__main__":
    try:
        if len(sys.argv) != 3:
            raise ValueError("Usage: vpn-position.py OUTPUT PLACEMENT")
        place(sys.argv[1], sys.argv[2])
    except (OSError, ValueError, json.JSONDecodeError,
            subprocess.SubprocessError) as error:
        print("Umbriel VPN placement: " + str(error), file=sys.stderr)
        sys.exit(1)
