#!/usr/bin/env python3
"""Regression coverage for issue #102: the notification popup-limit control
lives inside the per-monitor display settings panel but reads and writes a
single global BarState value.

popupLimitForMonitor(name) ignored its argument and returned the global
BarState.notificationPopupLimit(), so the UI implied a per-monitor limit
while silently applying one global value to every monitor. The intended
design is a global limit (BarState stores one scalar
`notification_popup_limit`, unlike the per-monitor
`notification_popup_positions` map); the shipped fix labels the control
"(all monitors)" and documents the delegation. This test pins that honest
scope representation so a future per-monitor migration cannot silently
inherit the misleading label.
"""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
NOTIFICATIONS = ROOT / "config/quickshell/awtarchy/Notifications.qml"
BAR_STATE = ROOT / "config/quickshell/awtarchy/BarState.qml"
notifications = NOTIFICATIONS.read_text(encoding="utf-8")
bar_state = BAR_STATE.read_text(encoding="utf-8")

# The settings control must state its global scope explicitly.
assert 'text: "Maximum popups (all monitors)"' in notifications, \
    "popup-limit control no longer states its all-monitors scope"
assert 'text: "Maximum popups"' not in notifications.replace(
    "Maximum popups (all monitors)", ""), \
    "an unlabeled Maximum popups control returned"

# The delegating helper must document the intentional global scope.
helper = re.search(r"function popupLimitForMonitor\(name\) \{.*?\n    \}",
                   notifications, re.DOTALL)
assert helper, "popupLimitForMonitor was removed"
assert "BarState.notificationPopupLimit()" in helper.group(0), \
    "popupLimitForMonitor no longer delegates to the global limit"
assert "Issue #102" in notifications and "single global setting" in notifications

# BarState owns exactly one global scalar limit; a per-monitor map would be
# `notification_popup_limits` (plural) or keyed by monitor name, as the
# popup positions are. Pin the current global storage shape.
assert "function notificationPopupLimit() {" in bar_state
assert "notification_popup_limit" in bar_state
assert not re.search(r"notification_popup_limit[sA-Z_]*\[", bar_state), \
    "popup limit storage became keyed/indexed; update the label contract"
assert "notification_popup_positions" in bar_state, \
    "per-monitor position map baseline changed; re-audit #102 scope"

# The effective limit stays clamped to the documented 1-20 range.
effective = re.search(r"readonly property int effectivePopupLimit:.*?\n",
                      notifications)
assert effective and "Math.max(1, Math.min(20," in effective.group(0), \
    "effectivePopupLimit lost its 1-20 clamp"

qmlformat = Path("/usr/lib/qt6/bin/qmlformat")
if qmlformat.is_file():
    for qml in (NOTIFICATIONS, BAR_STATE):
        subprocess.run([str(qmlformat), str(qml)],
                       capture_output=True, check=True, timeout=30)

print("PASS: the notification popup-limit control honestly represents its "
      "global scope and BarState keeps a single global limit")