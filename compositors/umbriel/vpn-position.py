#!/usr/bin/env python3
"""Place Umbriel capture-protected Quickshell XDG flyouts before revealing them.

The compositor hides Pending toplevels using a title-matched opacity rule.
This helper never grants capture access. Only the per-window eye chooses
whether the mapped flyout's final title is Public or Protected.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

APP_ID = "awtarchy-umbriel-quickshell"
TITLE = "Awtarchy WireGuard VPN"
ROLES = frozenset((
    "launcher", "clipboard", "notifications", "quick-settings",
    "network", "bluetooth", "battery", "ai", "vpn",
))
CORNER_ROLES = frozenset(("network", "bluetooth", "battery", "ai", "vpn"))

# Backward-compatible VPN corner anchors from the first XDG VPN trial.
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


def find_window(rows: object, output: str, title: str) -> str | None:
    if isinstance(rows, dict):
        rows = rows.get("ok")
    if not isinstance(rows, list):
        raise ValueError("unrecognized Umbriel window inventory")
    matches = [
        row for row in rows
        if isinstance(row, dict)
        and row.get("app_id") == APP_ID
        and row.get("title") == title
        and row.get("output") == output
        and row.get("floating") is True
        and row.get("visible") is True
        and isinstance(row.get("id"), (str, int))
        and str(row["id"])
    ]
    if len(matches) > 1:
        raise ValueError("ambiguous flyout toplevel")
    return str(matches[0]["id"]) if matches else None


def find_vpn_window(rows: object, output: str) -> str | None:
    """Keep the exact old VPN identity check available to diagnostics."""
    return find_window(rows, output, TITLE)


def anchors_for(role: str, placement: str, edge_anchor: int,
                output_extent: int) -> tuple[str, int, int]:
    if role not in ROLES or placement not in POSITIONS:
        raise ValueError("invalid flyout role or placement")
    if placement == "center" or placement.endswith("-center"):
        return POSITIONS[placement]
    if role in CORNER_ROLES:
        return POSITIONS[placement]
    if role == "launcher":
        return {
            "top": ("top_left", 0, 0),
            "bottom": ("bottom_left", 0, 0),
            "left": ("top_left", 0, 0),
            "right": ("top_right", 0, 0),
        }[placement]
    if role == "notifications":
        if placement in ("top", "bottom"):
            # The bell's along-edge coordinate is relative to the output.
            # Right/bottom anchors measure from the usable area's far edge.
            inset = 8 if edge_anchor < 0 else max(6, output_extent - edge_anchor)
            return ("top_right" if placement == "top" else "bottom_right",
                    inset, 0)
        if placement in ("left", "right"):
            inset = 8 if edge_anchor < 0 else max(6, output_extent - edge_anchor)
            return ("bottom_left" if placement == "left" else "bottom_right",
                    0, inset)
    return {
        "top": ("top", 0, 0),
        "bottom": ("bottom", 0, 0),
        "left": ("left", 0, 0),
        "right": ("right", 0, 0),
    }[placement]


def require_session(output: str, placement: str) -> None:
    if os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel":
        raise ValueError("Umbriel session required")
    if not os.environ.get("WAYLAND_DISPLAY"):
        raise ValueError("Wayland session required")
    if not output or len(output) > 128 or any(c.isspace() for c in output):
        raise ValueError("invalid output")
    if placement not in POSITIONS:
        raise ValueError("invalid flyout placement")


def place_title(output: str, title: str | tuple[str, ...],
                anchor: str, x: int, y: int) -> None:
    # A mapped flyout changes Pending -> Protected/Public without remapping.
    # During a live resize, match only these explicit identities, never the
    # active/focused window, and reject ambiguity across all title states.
    candidates = (title,) if isinstance(title, str) else title
    if not candidates or any(not isinstance(value, str) for value in candidates):
        raise ValueError("invalid protected flyout identity")
    for _ in range(15):
        reply = subprocess.run(
            ["umbriel", "windows", "--json"], capture_output=True,
            text=True, check=True, timeout=2)
        rows = json.loads(reply.stdout)
        matches = [match for candidate in candidates
                   if (match := find_window(rows, output, candidate)) is not None]
        if len(matches) > 1:
            raise ValueError("ambiguous flyout states on target output")
        if matches:
            subprocess.run(
                ["umbriel", "msg", "window-move-to", anchor, str(x), str(y),
                 "--window", matches[0]],
                capture_output=True, text=True, check=True, timeout=2)
            return
        time.sleep(0.08)
    raise ValueError("protected flyout did not map on the target output")


def place(output: str, placement: str) -> None:
    """Legacy protected VPN placement entrypoint."""
    require_session(output, placement)
    anchor, x, y = POSITIONS[placement]
    place_title(output, TITLE, anchor, x, y)


def place_flyout(output: str, placement: str, role: str,
                 edge_anchor: int, output_extent: int) -> None:
    require_session(output, placement)
    if role not in ROLES or not (-1 <= edge_anchor <= 100000):
        raise ValueError("invalid flyout identity or anchor")
    if not (1 <= output_extent <= 100000):
        raise ValueError("invalid output extent")
    anchor, x, y = anchors_for(role, placement, edge_anchor, output_extent)
    title_prefix = "Awtarchy Flyout " + role + " " + placement + " "
    titles = tuple(title_prefix + state for state in ("Pending", "Protected", "Public"))
    place_title(output, titles, anchor, x, y)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3:
            place(sys.argv[1], sys.argv[2])
        elif len(sys.argv) == 6:
            place_flyout(sys.argv[1], sys.argv[2], sys.argv[3],
                         int(sys.argv[4]), int(sys.argv[5]))
        else:
            raise ValueError(
                "Usage: vpn-position.py OUTPUT PLACEMENT [ROLE ANCHOR OUTPUT_EXTENT]")
    except (OSError, ValueError, json.JSONDecodeError,
            subprocess.SubprocessError) as error:
        print("Umbriel flyout placement: " + str(error), file=sys.stderr)
        sys.exit(1)
